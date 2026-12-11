import json
from pathlib import Path
import tempfile
import unittest
from datetime import datetime,timezone
from unittest.mock import patch
from buffer_api import AmbiguousWrite,BufferError,Buffer
from puzzles import make,validate,fingerprint
from engine import connect,generate,eligible,slots,reconcile,replenish,lock

CHANNEL={'id':'t1','service':'tiktok','name':'casecipher','type':'profile','allowedActions':['scheduleUpdates'],'isDisconnected':False,'isLocked':False,'isQueuePaused':False,'metadata':{}}
CONFIG={'enabled':True,'organization_id':'org','channel_ids':['t1']}
class FakeBuffer:
    def __init__(self):self.saved=[];self.creates=0;self.fail=False
    def organizations(self):return [{'id':'org','limits':{'channels':3,'scheduledPosts':10}}]
    def channels(self,org):return [CHANNEL]
    def posts(self,*args,**kwargs):return self.saved.copy()
    def upload(self,*args):return 'asset'
    def create(self,ch,text,asset,due,title):
        self.creates+=1
        p={'id':str(self.creates),'text':text,'channelId':ch['id'],'status':'scheduled','dueAt':due};self.saved.append(p)
        if self.fail:raise AmbiguousWrite('test timeout')
        return p

class Tests(unittest.TestCase):
    def test_malformed_credential_is_rejected_without_network(self):
        for key in ('','\x16','Bearer not-a-key','a'*20+'\n'+ 'b'):
            with self.assertRaises(BufferError):Buffer(key)
    def test_many_puzzles_and_unique_content(self):
        seen=set()
        for w in ['2026-12-07','2026-12-14','2026-12-21','2026-12-28']:
            for i in range(14):
                p=make(w,i);self.assertTrue(validate(p));self.assertNotIn(fingerprint(p),seen);seen.add(fingerprint(p))
    def test_corrupted_answers_fail(self):
        for i in range(3):
            p=make('2026-12-07',i);p['answer']='wrong'
            with self.assertRaises(AssertionError):validate(p)
    def test_ambiguous_grid_fails(self):
        p=make('2026-12-07',0);p['word']='AAA';p['grid']=['A'*9]*9
        with self.assertRaises(AssertionError):validate(p)
    def test_pinterest_and_unapproved_channels_excluded(self):
        for change in [{'service':'pinterest'},{'id':'other'},{'isQueuePaused':True},{'isDisconnected':True},{'isLocked':True},{'metadata':{'defaultToReminders':True}},{'service':'instagram','type':'profile'},{'allowedActions':[]}]:
            self.assertFalse(eligible({**CHANNEL,**change},CONFIG))
        self.assertTrue(eligible(CHANNEL,CONFIG))
    def test_slots_respect_existing_posts_and_dst(self):
        now=datetime(2027,3,13,13,tzinfo=timezone.utc)
        posts=[{'status':'scheduled','dueAt':'2027-03-13T17:00:00Z'},{'status':'scheduled','dueAt':'2027-03-13T23:00:00Z'}]
        result=list(slots(now,posts))
        self.assertFalse(any(x.startswith('2027-03-13') for x in result))
        self.assertIn('2027-03-14T16:00:00+00:00',result)
    def setup_db(self,root):
        db=connect(root)
        with patch('engine.render') as render:
            def fake(p,folder,video=True):
                folder.mkdir(parents=True,exist_ok=True);(folder/'video.mp4').write_bytes(b'validated-test-fixture');(folder/'validation.json').write_text('{}')
            render.side_effect=fake;generate(db,'2026-12-07',root=root)
        return db
    def test_repeated_worker_does_not_duplicate(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);db=self.setup_db(root);api=FakeBuffer();now=datetime(2026,12,10,13,tzinfo=timezone.utc)
            replenish(db,api,CONFIG,now,root);count=api.creates
            replenish(db,api,CONFIG,now,root)
            self.assertEqual(count,10);self.assertEqual(api.creates,count);db.close()
    def test_lost_write_response_reconciles_without_duplicate(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);db=self.setup_db(root);api=FakeBuffer();api.fail=True;now=datetime(2026,12,10,13,tzinfo=timezone.utc)
            with self.assertRaises(AmbiguousWrite):replenish(db,api,CONFIG,now,root)
            self.assertEqual(db.execute('SELECT status FROM deliveries').fetchone()[0],'unknown')
            api.fail=False;replenish(db,api,CONFIG,now,root)
            self.assertEqual(api.creates,10);db.close()
    def test_unresolved_intent_blocks_channel(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);db=self.setup_db(root);api=FakeBuffer()
            db.execute("INSERT INTO deliveries VALUES ('unknown','t1','submitting',NULL,NULL,NULL,0)");db.commit()
            replenish(db,api,CONFIG,datetime(2026,12,10,13,tzinfo=timezone.utc),root)
            self.assertEqual(api.creates,0);db.close()
    def test_lock_prevents_overlap(self):
        with tempfile.TemporaryDirectory() as td:
            db=connect(Path(td));other=connect(Path(td))
            with lock(db):
                with self.assertRaises(RuntimeError):
                    with lock(other):pass
            db.close();other.close()
    def test_status_refresh_preserves_collected_metrics(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);db=self.setup_db(root)
            post={'id':'p1','channelId':'t1','text':'#CC2026120701','status':'sent','metrics':[{'type':'views','value':12}]}
            reconcile(db,[post]);del post['metrics'];reconcile(db,[post])
            self.assertEqual(json.loads(db.execute('SELECT metrics FROM snapshots').fetchone()[0])[0]['value'],12);db.close()
    def test_full_queue_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);db=self.setup_db(root);api=FakeBuffer()
            api.saved=[{'id':str(i),'channelId':'t1','text':'Existing campaign','status':'scheduled','dueAt':'2026-12-11T17:00:00Z'} for i in range(10)]
            replenish(db,api,CONFIG,datetime(2026,12,10,13,tzinfo=timezone.utc),root)
            self.assertEqual(api.creates,0);self.assertEqual(len(api.saved),10);db.close()
    def test_live_test_creates_only_one_and_respects_daily_cap(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);db=self.setup_db(root);api=FakeBuffer();now=datetime(2026,12,10,13,tzinfo=timezone.utc)
            replenish(db,api,CONFIG,now,root,smoke=True)
            self.assertEqual(api.creates,1)
            api.saved.append({'id':'external','channelId':'t1','text':'Existing campaign','status':'scheduled','dueAt':'2026-12-10T19:00:00Z'})
            with self.assertRaises(BufferError):replenish(db,api,CONFIG,now,root,smoke=True)
            self.assertEqual(api.creates,1);db.close()

if __name__=='__main__':unittest.main()
