import sys, json, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import ht
ck=ht.login()[1]; A={"Cookie":ck}
for run in (1,2,3):
 for q,expect in [('0 at 18%', 'zero'), ('12,000 at 0%', '$12,000 sell price'), ('-500 at 20%', 'negative'), ('100 at -20%', 'negative'), ('100 at 12.5%', '$112'), ('1,000.50 at 20%', '$1,201'), ('9'*310+' at 20%', 'range')]:
  s,msg=ht.chat(ck,'est',q); t=' '.join(m['text'] for m in msg) if s==200 else str(msg)
  ok=s==200 and ('zero' in t.lower() or '0.0%' in t) if expect=='zero' else s==200 and not ('-$' in t or '$600' in t) and ('negative' in t.lower() or 'non-negative' in t.lower() or 'positive' in t.lower() or 'try ' in t.lower()) if expect=='negative' else s in (200,400) and ('range' in t.lower() or 'large' in t.lower() or 'try ' in t.lower()) if expect=='range' else s==200 and expect in t
  ht.rec('edges',f'math {q[:35]} r{run}',ok,f'{s} {t[:150]}')
 # all post routes empty, invalid, unicode, emoji, script, too long bodies
 for route in ['/api/chat','/api/feedback','/api/skill','/api/review','/api/reset']:
  for name,payload in [('empty',{}),('malformed','{badjson'),('unicode',{'id':'日本語é','bot':'日本語','text':'Ωmega','vote':'日本語','approve':False}),('emoji',{'id':'🔥','bot':'🔥','text':'🔥','vote':'🔥','approve':True}),('html',{'id':'<script>','bot':'<script>','text':'<script>alert(1)</script>','vote':'<script>','approve':False}),('long',{'id':'z'*7900,'vote':'up','bot':'nope','text':'x'}),('null','null'),('array','[]')]:
   s,h,b=ht.req('POST',route,payload,A)
   exp= [200] if route in ['/api/review','/api/reset'] else [400,404]
   ht.rec('edges',f'{route} {name} handled r{run}',s in exp and ht.noleak(b),f'{s} {b[:90]}')
 # GET endpoints ignore query bodies safely
 for route in ['/api/state','/healthz']:
  for val in ['','%E6%97%A5%E6%9C%AC','%F0%9F%94%A5','%3Cscript%3Ealert(1)%3C/script%3E','x'*10000]:
   s,h,b=ht.req('GET',route+'?test='+val,headers=A)
   ht.rec('edges',f'GET {route} query length {len(val)} r{run}',s==200 and ht.noleak(b),s)
 # /api/reset should reset chats but retain registry and lessons
 st=json.loads(ht.req('GET','/api/state',headers=A)[2]); skills=json.dumps(st['chief']['skills'],sort_keys=True)
 s,h,b=ht.req('POST','/api/reset',{},A); aft=json.loads(ht.req('GET','/api/state',headers=A)[2]);
 ht.rec('edges',f'reset chats preserves learning r{run}',s==200 and all(len(v)==1 for v in aft['chats'].values()) and json.dumps(aft['chief']['skills'],sort_keys=True)==skills,'')
 # Approve a new (not routing) skill; must version and save diff too.
 name=['fooblet','spindlet','whazzlet'][run-1]+__import__('os').environ.get('SFX','')
 for _ in range(2): ht.chat(ck,'swe',name)
 ht.req('POST','/api/review',{},A)
 p=next((s for s in ht.skills(ck) if s.get('key')=='new:'+name),None)
 ht.rec('edges',f'new skill proposal for {name} r{run}',p is not None,'')
 if p:
  changes=Path('data/skills/changes.jsonl').read_text().splitlines();n=len(changes)
  s,h,b=ht.req('POST','/api/skill',{'id':p['id'],'approve':True},A)
  p2=next(s for s in ht.skills(ck) if s['id']==p['id'])
  lines=Path('data/skills/changes.jsonl').read_text().splitlines()
  ht.rec('edges',f'approve new skill gets version + diff history r{run}',s==200 and p2['status']=='active' and p2['mode']=='simulated' and p2['version']==p['version']+1 and len(lines)==n+1 and len(p2['history'])==1,f'version {p["version"]}->{p2["version"]} changes {n}->{len(lines)} hist={len(p2["history"])}')
  s,msg=ht.chat(ck,'swe',name); t=' '.join(m['text'] for m in msg) if s==200 else str(msg)
  ht.rec('edges',f'approved new skill can answer simulated r{run}',s==200 and 'SIMULATED' in t,t[:100])
ht.state_checks(ck,1)
p=Path('hardtest')/f'results-edges-{time.strftime("%H%M%S")}.json';p.write_text(json.dumps(ht.RES,indent=1))
print(f'{sum(r["ok"] for r in ht.RES)}/{len(ht.RES)} passed -> {p}')
for r in ht.RES:
 if not r['ok']:print('FAIL',r['name'],r['detail'])
