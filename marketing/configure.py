"""Validate credential and only enroll the explicitly named Case Cipher profiles."""
import json
import os
from buffer_api import Buffer
from engine import RUNTIME, connect, eligible, event

def main():
    db=connect(); api=Buffer(os.environ['BUFFER_API_KEY'],db);matches=[]
    for org in api.organizations():
        channels=api.channels(org['id'])
        ours=[c for c in channels if c['name'].lower().lstrip('@').replace(' ','').replace('_','').replace('-','') in ('casecipher','casecipherstudio')]
        if ours:matches.append((org,ours))
    if len(matches)!=1:raise SystemExit('Could not uniquely identify Case Cipher organization. Manual channel selection required.')
    org,channels=matches[0]
    if org['limits']['channels']>3 or not 0<org['limits']['scheduledPosts']<=10:
        raise SystemExit('The returned limits do not match the Free plan. No publishing enabled.')
    config={'enabled':False,'organization_id':org['id'],'channel_ids':[c['id'] for c in channels],'auto_enroll_casecipher':True}
    good=[c for c in channels if eligible(c,config)]
    if not any(c['service']=='tiktok' for c in good):raise SystemExit('Case Cipher TikTok must be connected, unpaused, and eligible for automatic publication.')
    config.update(enabled=True,channel_ids=[c['id'] for c in good])
    (RUNTIME/'config.json').write_text(json.dumps(config,indent=2),encoding='utf-8')
    event(db,'authenticated','Verified Free limits and Case Cipher profiles: '+', '.join(c['service'] for c in good))
    print('Connected and configured: '+', '.join(c['service']+' '+c['name'] for c in good))
    print('The worker can now upload and schedule validated videos. No posts were created by this setup step.')

if __name__=='__main__':main()
