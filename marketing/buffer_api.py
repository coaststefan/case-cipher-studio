"""Official Buffer GraphQL + upload APIs. No browser automation or private APIs."""
import base64
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

class BufferError(RuntimeError): pass
class AmbiguousWrite(BufferError): pass

class Buffer:
    def __init__(self, key, db=None):
        self.key=key.strip(); self.db=db; self.calls=0; self.monthly_budget=800
        if len(self.key)<16 or any(ord(c)<33 or ord(c)>126 for c in self.key):
            raise BufferError('Saved API key has an invalid format; repeat secure credential setup')

    def request(self, url, body, headers, mutation=False):
        if self.calls>=30: raise BufferError('Per-run request budget exhausted')
        if self.db:
            count=self.db.execute("SELECT count(*) FROM requests WHERE at > ?",(time.time()-30*86400,)).fetchone()[0]
            if count>=self.monthly_budget: raise BufferError('Conservative rolling monthly request budget exhausted')
            self.db.execute('INSERT INTO requests(at) VALUES (?)',(time.time(),));self.db.commit()
        self.calls+=1
        req=urllib.request.Request(url,data=body,headers={**headers,'Authorization':'Bearer '+self.key},method='POST')
        try:
            with urllib.request.urlopen(req,timeout=90) as response: return json.load(response)
        except urllib.error.HTTPError as e:
            # Never include raw server responses or headers in logs.
            if mutation and e.code>=500: raise AmbiguousWrite('Buffer write outcome unknown; reconcile before retry') from None
            detail=''
            if e.code==400:
                raw=e.read(2000).decode('utf-8',errors='replace').replace(self.key,'[redacted]')
                try:
                    errors=json.loads(raw).get('errors',[])
                    detail='; '+('; '.join(str(x.get('message','')) for x in errors)[:500] if errors else raw[:500])
                    detail=detail.replace(self.key,'[redacted]')
                except (ValueError,AttributeError):detail='; '+raw[:500]
            raise BufferError(f'Buffer HTTP {e.code}'+detail+'; defer to next scheduled run') from None
        except (OSError,TimeoutError,ValueError):
            if mutation: raise AmbiguousWrite('Buffer write outcome unknown; reconcile before retry') from None
            raise BufferError('Buffer connection or response failed; defer to next scheduled run') from None

    def gql(self, query, variables=None, mutation=False):
        result=self.request('https://api.buffer.com',json.dumps({'query':query,'variables':variables or {}}).encode(),{'Content-Type':'application/json'},mutation)
        if result.get('errors'):
            if mutation: raise AmbiguousWrite('GraphQL mutation returned errors; reconcile before retry')
            raise BufferError('Buffer GraphQL query rejected; check API compatibility or permissions')
        return result['data']

    def organizations(self):
        return self.gql('query { account { organizations { id name limits { channels scheduledPosts } } } }')['account']['organizations']

    def channels(self, org):
        return self.gql('''query($org: OrganizationId!) { channels(input:{organizationId:$org}) {
          id name displayName service type isDisconnected isLocked isQueuePaused allowedActions externalLink
          metadata { ... on InstagramMetadata { defaultToReminders } ... on TiktokMetadata { defaultToReminders } ... on YoutubeMetadata { defaultToReminders } }
        } }''',{'org':org})['channels']

    def posts(self, org, channels, statuses=None, metrics=False):
        result=[]; cursor=None; seen=set()
        for _ in range(15):
            inputs={'organizationId':org,'filter':{'channelIds':channels}}
            if statuses: inputs['filter']['status']=statuses
            fields='metrics { type value unit } metricsUpdatedAt' if metrics else ''
            data=self.gql('''query($input:PostsInput!,$after:String) { posts(first:100,after:$after,input:$input) {
              edges { node { id text status dueAt channelId externalLink sentAt schedulingType error { message supportUrl } '''+fields+''' } }
              pageInfo { hasNextPage endCursor }
            } }''',{'input':inputs,'after':cursor})['posts']
            result.extend(x['node'] for x in data['edges'])
            if not data['pageInfo']['hasNextPage']: return result
            cursor=data['pageInfo']['endCursor']
            if not cursor or cursor in seen: raise BufferError('Invalid pagination; refuse partial queue snapshot')
            seen.add(cursor)
        raise BufferError('Pagination limit; refuse partial queue snapshot')

    def upload(self, org, path):
        path=Path(path)
        if path.stat().st_size>=100*1024*1024: raise BufferError('Media exceeds single-upload limit')
        encode=lambda s:base64.b64encode(s.encode()).decode()
        data=self.request('https://uploads.buffer.com/uploads',path.read_bytes(),{
            'Tus-Resumable':'1.0.0','Content-Type':'application/offset+octet-stream',
            'Upload-Length':str(path.stat().st_size),'Upload-Metadata':f'filename {encode(path.name)},organizationId {encode(org)}'},mutation=True)
        if data.get('status')!='ready' or data.get('type')!='video': raise BufferError('Uploaded video is not ready')
        return data['id']

    def create(self, channel, text, asset_id, due, title, draft=False):
        service=channel['service']
        metadata={'tiktok':{'isAiGenerated':True,'isBrandOrganic':True,'isBrandedContent':False},
          'instagram':{'type':'reel','shouldShareToFeed':True,'isAiGenerated':True},
          'youtube':{'type':'short','title':title[:100],'categoryId':'24','privacy':'public','madeForKids':False,'isAiGenerated':True}}[service]
        data=self.gql('''mutation($input:CreatePostInput!) { createPost(input:$input) {
          __typename ... on PostActionSuccess { post { id status dueAt text channelId } }
          ... on MutationError { message }
        } }''',{'input':{'channelId':channel['id'],'text':text,'schedulingType':'automatic','mode':'customScheduled',
          'dueAt':due,'saveToDraft':draft,'aiAssisted':True,'assets':[{'video':{'id':asset_id}}],'metadata':{service:metadata}}},mutation=True)['createPost']
        if not data.get('post'): raise BufferError('Buffer rejected post ('+data.get('__typename','unknown')+'); inspect channel requirements')
        return data['post']
