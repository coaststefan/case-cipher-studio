"""Durable zero-cost worker. All external publishing is opt-in via configuration."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from zoneinfo import ZoneInfo
from buffer_api import Buffer, BufferError, AmbiguousWrite
from puzzles import make, validate, fingerprint, caption, week_start
from render import render

ROOT=Path(__file__).resolve().parent
RUNTIME=Path(os.environ.get('CASE_CIPHER_RUNTIME',str(ROOT/'runtime')))
TZ=ZoneInfo('America/New_York')
ALLOWED={'tiktok','instagram','youtube'}

def connect(root=RUNTIME):
    root.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(root/'state.sqlite',timeout=15); db.row_factory=sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL');db.execute('PRAGMA synchronous=FULL')
    db.executescript('''
      CREATE TABLE IF NOT EXISTS content(id TEXT PRIMARY KEY, week TEXT NOT NULL, fingerprint TEXT UNIQUE NOT NULL, puzzle TEXT NOT NULL, folder TEXT, video_hash TEXT);
      CREATE TABLE IF NOT EXISTS deliveries(content_id TEXT, channel_id TEXT, status TEXT, post_id TEXT, due TEXT, asset_id TEXT, updated REAL, PRIMARY KEY(content_id,channel_id));
      CREATE TABLE IF NOT EXISTS events(at REAL, kind TEXT, detail TEXT);
      CREATE TABLE IF NOT EXISTS requests(at REAL);
      CREATE TABLE IF NOT EXISTS snapshots(post_id TEXT PRIMARY KEY, channel_id TEXT, content_id TEXT, status TEXT, metrics TEXT, observed REAL);
      CREATE TABLE IF NOT EXISTS remote_posts(post_id TEXT PRIMARY KEY, body TEXT, observed REAL);
      CREATE TABLE IF NOT EXISTS leases(name TEXT PRIMARY KEY, owner TEXT, expires REAL);
    ''');db.commit();return db

def event(db,kind,detail):
    db.execute('INSERT INTO events VALUES (?,?,?)',(time.time(),kind,detail));db.commit()

@contextmanager
def lock(db):
    owner=str(os.getpid())+'-'+str(time.time());now=time.time()
    db.execute('BEGIN IMMEDIATE')
    row=db.execute("SELECT * FROM leases WHERE name='worker'").fetchone()
    if row and row['expires']>now:
        db.rollback();raise RuntimeError('Another worker is active')
    db.execute("INSERT OR REPLACE INTO leases VALUES ('worker',?,?)",(owner,now+7200));db.commit()
    try: yield
    finally:
        db.execute("DELETE FROM leases WHERE name='worker' AND owner=?",(owner,));db.commit()

def generate(db, week, root=RUNTIME, videos=True):
    for i in range(14):
        expected=f'CC-{week.replace("-","")}-{i+1:02d}'
        row=db.execute('SELECT * FROM content WHERE id=?',(expected,)).fetchone()
        if row:
            p=json.loads(row['puzzle']);validate(p)
            db.execute('UPDATE content SET fingerprint=? WHERE id=?',(fingerprint(p),p['id']));db.commit()
        else:
            for attempt in range(100):
                p=make(week,i,attempt)
                if not db.execute('SELECT 1 FROM content WHERE fingerprint=?',(fingerprint(p),)).fetchone(): break
            else: raise RuntimeError('Unique puzzle pool exhausted')
            db.execute('INSERT INTO content(id,week,fingerprint,puzzle) VALUES (?,?,?,?)',(p['id'],week,fingerprint(p),json.dumps(p)));db.commit()
        folder=root/'media'/p['id']
        if videos and (not (folder/'video.mp4').exists() or not (folder/'validation.json').exists()):
            render(p,folder)
        elif not videos: render(p,folder,video=False)
        video_hash=hashlib.sha256((folder/'video.mp4').read_bytes()).hexdigest() if (folder/'video.mp4').exists() else None
        db.execute('UPDATE content SET folder=?,video_hash=? WHERE id=?',(str(folder),video_hash,p['id']));db.commit()
    event(db,'generation',f'{week}: 14 validated original puzzles'+(' with videos' if videos else ' with graphics'))

def eligible(channel, config):
    return (channel['id'] in config.get('channel_ids',[]) and channel['service'] in ALLOWED
        and not any(channel.get(k) for k in ('isDisconnected','isLocked','isQueuePaused'))
        and 'scheduleUpdates' in channel.get('allowedActions',[])
        and not (channel['service']=='instagram' and channel['type']=='profile')
        and not (channel.get('metadata') or {}).get('defaultToReminders',False))

def marker(p): return '#'+p['id'].replace('-','')
def content_id(text, db):
    tags=set(re.findall(r'#CC\d{10}\b',text or ''))
    if not tags:return None
    for row in db.execute('SELECT id FROM content'):
        if '#'+row['id'].replace('-','') in tags:return row['id']
    return None

def reconcile(db, posts):
    for post in posts:
        cid=content_id(post.get('text',''),db)
        if not cid:continue
        old=db.execute('SELECT * FROM deliveries WHERE content_id=? AND channel_id=?',(cid,post['channelId'])).fetchone()
        if old and old['post_id'] and old['post_id']!=post['id']:
            event(db,'duplicate_detected',cid+' / '+post['channelId']);raise RuntimeError('Remote duplicate detected; stop publishing')
        db.execute('''INSERT INTO deliveries(content_id,channel_id,status,post_id,due,updated) VALUES (?,?,?,?,?,?)
          ON CONFLICT(content_id,channel_id) DO UPDATE SET status=excluded.status,post_id=excluded.post_id,due=excluded.due,updated=excluded.updated''',
          (cid,post['channelId'],post['status'],post['id'],post.get('dueAt'),time.time()))
        previous=db.execute('SELECT metrics,observed FROM snapshots WHERE post_id=?',(post['id'],)).fetchone()
        metrics=json.dumps(post.get('metrics')) if 'metrics' in post or not previous else previous['metrics']
        observed=time.time() if 'metrics' in post or not previous else previous['observed']
        db.execute('INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?,?,?)',(post['id'],post['channelId'],cid,post['status'],metrics,observed))
        db.execute('INSERT OR REPLACE INTO remote_posts VALUES (?,?,?)',(post['id'],json.dumps(post),time.time()))
    db.commit()

def slots(now, posts, hours=(12,19), horizon=6):
    occupied={datetime.fromisoformat(p['dueAt'].replace('Z','+00:00')).astimezone(TZ).isoformat() for p in posts if p.get('dueAt') and p['status'] in ('scheduled','sending')}
    daily=Counter(datetime.fromisoformat(p['dueAt'].replace('Z','+00:00')).astimezone(TZ).date() for p in posts if p.get('dueAt') and p['status'] in ('scheduled','sending','sent'))
    for offset in range(horizon):
        day=now.astimezone(TZ).date()+timedelta(days=offset)
        for hour in hours:
            at=datetime(day.year,day.month,day.day,hour,tzinfo=TZ)
            if at>now+timedelta(hours=1) and at.isoformat() not in occupied and daily[day]<2:
                daily[day]+=1;yield at.astimezone(timezone.utc).isoformat()

def replenish(db,api,config,now=None,root=RUNTIME,smoke=False):
    now=now or datetime.now(timezone.utc)
    api.monthly_budget=800*max(1,min(len(config.get('channel_ids',[])),3))
    org=config.get('organization_id')
    if not org: raise BufferError('No authorized Buffer organization configured')
    orgs=api.organizations();orgdata=next((x for x in orgs if x['id']==org),None)
    if not orgdata:raise BufferError('Configured organization is not accessible')
    channels=api.channels(org)
    if config.get('auto_enroll_casecipher'):
        # User authorized expansion to these brand profiles when connected.
        for c in channels:
            handle=c['name'].lower().lstrip('@').replace(' ','').replace('_','').replace('-','')
            if handle in ('casecipher','casecipherstudio') and c['service'] in ALLOWED and c['id'] not in config['channel_ids']:
                config['channel_ids'].append(c['id']);event(db,'channel_discovered',c['service']+' / '+c['name'])
        (root/'config.json').write_text(json.dumps(config,indent=2),encoding='utf-8')
    # Require a confirmed free-sized account; never upgrade or buy API credits.
    if orgdata['limits']['channels']>3:raise BufferError('Free-plan verification required: organization allows more than three channels')
    active=[c for c in channels if eligible(c,config)]
    if not active: raise BufferError('No authorized, connected automatic-publishing channels')
    api.monthly_budget=800*min(len(active),3)
    posts=api.posts(org,[c['id'] for c in active]);reconcile(db,posts)
    for channel in active:
        cp=[p for p in posts if p['channelId']==channel['id']]
        if db.execute("SELECT 1 FROM deliveries WHERE channel_id=? AND status IN ('submitting','unknown')",(channel['id'],)).fetchone():
            event(db,'blocked',channel['id']+': unresolved write; manual reconciliation required');continue
        room=max(0,min(10,orgdata['limits']['scheduledPosts'])-sum(p['status'] in ('scheduled','sending') for p in cp))
        planned=list(slots(now,cp))[:room]
        if smoke:
            due=now+timedelta(minutes=3)
            count=sum(bool(p.get('dueAt')) and p['status'] in ('scheduled','sending','sent') and datetime.fromisoformat(p['dueAt'].replace('Z','+00:00')).astimezone(TZ).date()==due.astimezone(TZ).date() for p in cp)
            if count>=2 or room==0:raise BufferError('Live smoke test would exceed queue or daily limit')
            planned=[due.isoformat()]
        for due in planned:
            row=db.execute('''SELECT c.* FROM content c WHERE c.week>=? AND NOT EXISTS
              (SELECT 1 FROM deliveries d WHERE d.content_id=c.id AND d.channel_id=?) ORDER BY c.week,c.id LIMIT 1''',
              ((now.astimezone(TZ).date()-timedelta(days=7)).isoformat(),channel['id'])).fetchone()
            if not row:break
            p=json.loads(row['puzzle']);validate(p);folder=Path(row['folder']);video=folder/'video.mp4'
            if not video.exists() or hashlib.sha256(video.read_bytes()).hexdigest()!=row['video_hash']:raise RuntimeError('Media integrity failed')
            # Uploads can safely leave orphan assets; publishing cannot be retried blindly.
            asset=api.upload(org,video)
            db.execute('INSERT INTO deliveries VALUES (?,?,?,?,?,?,?)',(p['id'],channel['id'],'submitting',None,due,asset,time.time()));db.commit()
            try:
                post=api.create(channel,caption(p,channel['service']),asset,due,'Case Cipher: '+p['kind'])
            except AmbiguousWrite:
                db.execute("UPDATE deliveries SET status='unknown',updated=? WHERE content_id=? AND channel_id=?",(time.time(),p['id'],channel['id']));db.commit();raise
            except BufferError:
                db.execute("UPDATE deliveries SET status='rejected',updated=? WHERE content_id=? AND channel_id=?",(time.time(),p['id'],channel['id']));db.commit();raise
            db.execute('UPDATE deliveries SET status=?,post_id=?,updated=? WHERE content_id=? AND channel_id=?',(post['status'],post['id'],time.time(),p['id'],channel['id']));db.commit()
            event(db,'scheduled',p['id']+' / '+channel['service']+' / '+due)
            # Read back each accepted mutation, including its media-bearing post ID.
            confirmed=api.posts(org,[channel['id']],statuses=['scheduled','sending','sent'])
            if not any(x['id']==post['id'] for x in confirmed):raise BufferError('Created post could not be read back')
    # Metrics are optional and never block the successful queue refill.
    try: reconcile(db,api.posts(org,[c['id'] for c in active],statuses=['sent'],metrics=True))
    except BufferError: event(db,'metrics_unavailable','Buffer experimental metrics unavailable; no fabricated zeros')

def report(db,root=RUNTIME):
    now=datetime.now(TZ);counts=dict(db.execute('SELECT status,count(*) FROM deliveries GROUP BY status').fetchall())
    generated=db.execute('SELECT count(*) FROM content WHERE week=?',(week_start(now.date()),)).fetchone()[0]
    parts=[f'# Case Cipher daily report — {now.date()}',f'Updated: {now.isoformat()}',f'Validated cases this week: {generated}/14',f'Publishing ledger: {json.dumps(counts)}',
      'Website visits: unavailable — existing site intentionally has no analytics.',
      'Amazon outbound clicks: unavailable — no authorized click analytics source.',
      'Pinterest: managed exclusively by existing Metricool campaign; this worker never modifies it.',
      'Buffer sent status is API evidence of delivery; confirm public URLs separately for end-to-end verification.',
      '\n## Observed engagement (experimental Buffer data)']
    rows=db.execute("SELECT * FROM snapshots WHERE status='sent'").fetchall()
    if not rows:parts.append('No sent-post metrics observed yet.')
    bykind=defaultdict(list)
    for row in rows:
        parts.append(f"- {row['content_id']}: {row['metrics'] or 'unavailable'} (observed {datetime.fromtimestamp(row['observed'],TZ).isoformat()})")
        metrics=json.loads(row['metrics'] or 'null')
        if not metrics:continue
        vals={m['type']:m['value'] for m in metrics if isinstance(m.get('value'),(int,float))}
        views=vals.get('views',vals.get('impressions'))
        if views and views>=100:
            content=db.execute('SELECT puzzle FROM content WHERE id=?',(row['content_id'],)).fetchone()
            if content:bykind[(row['channel_id'],json.loads(content['puzzle'])['kind'])].append(sum(vals.get(k,0) for k in ('reactions','comments','shares'))/views)
    parts.append('\n## Learning')
    evidence={k:sum(v)/len(v) for k,v in bykind.items() if len(v)>=5}
    comparisons=[]
    for channel in {key[0] for key in evidence}:
        within={key[1]:value for key,value in evidence.items() if key[0]==channel}
        if len(within)>=2:comparisons.append(channel+': review '+max(within,key=within.get)+' (observational, not causal)')
    parts.append('; '.join(comparisons) if comparisons else 'Keep a balanced format mix until at least five posts per format on the same channel have 100 observed views. No unsupported performance claims.')
    parts.append('\n## Recent worker events')
    for row in db.execute('SELECT * FROM events ORDER BY at DESC LIMIT 12'):parts.append(f"- {row['kind']}: {row['detail']}")
    parts.append('\n## Publication evidence')
    for row in db.execute('SELECT body FROM remote_posts ORDER BY observed DESC LIMIT 30'):
        post=json.loads(row['body'])
        if post.get('externalLink'):parts.append(f"- {post['id']}: {post['status']} at {post.get('sentAt')} — {post['externalLink']}")
        if post.get('error'):parts.append(f"- {post['id']}: {post['error'].get('message')} ({post['error'].get('supportUrl') or 'no support link'})")
    # Keep a consistent backup, including WAL changes, after every completed run.
    backup=sqlite3.connect(root/'state-backup.sqlite');db.backup(backup);backup.close()
    directory=root/'reports';directory.mkdir(exist_ok=True,parents=True)
    output='\n\n'.join(parts)+'\n';(directory/f'{now.date()}.md').write_text(output,encoding='utf-8');(directory/'latest.md').write_text(output,encoding='utf-8')
    return output

def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['run','generate','report','inspect','smoke','status']);parser.add_argument('--graphics-only',action='store_true');args=parser.parse_args()
    db=connect();config_path=RUNTIME/'config.json';config=json.loads(config_path.read_text()) if config_path.exists() else {}
    try:
        with lock(db):
            if args.command in ('run','generate'):generate(db,week_start(datetime.now(TZ).date()),videos=not args.graphics_only)
            if args.command=='inspect':
                key=os.environ.get('BUFFER_API_KEY')
                if not key:raise BufferError('Buffer credential is missing')
                api=Buffer(key,db);orgs=api.organizations();print(json.dumps([{'organization':o,'channels':api.channels(o['id'])} for o in orgs],indent=2))
            if args.command=='status':
                api=Buffer(os.environ.get('BUFFER_API_KEY',''),db)
                posts=api.posts(config['organization_id'],config['channel_ids']);reconcile(db,posts)
                print(json.dumps(posts,indent=2))
            if args.command in ('run','smoke'):
                if not config.get('enabled'):event(db,'blocked','Publishing not enabled; authentication and account validation required')
                elif not os.environ.get('BUFFER_API_KEY'):raise BufferError('Buffer credential is missing')
                else:replenish(db,Buffer(os.environ['BUFFER_API_KEY'],db),config,smoke=args.command=='smoke')
    except Exception as e:
        # Error types are logged, but secrets, HTTP bodies, and arbitrary exception strings are not.
        event(db,'failure',str(e) if isinstance(e,BufferError) else type(e).__name__)
        report(db);raise SystemExit(1)
    report(db)

if __name__=='__main__':main()
