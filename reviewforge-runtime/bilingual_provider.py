"""Free-only translation adapter with append-only physical-send accounting."""
import json,os,time,hashlib
from pathlib import Path
from reviewforge import CompatibleAPI,atomic_json
from account_cycles import is_tokenharbor_free
from freeai_provider import allowed_freeai,is_freeai
from request_accounting import RequestJournal,TransportTracker

def allowed(client):
 override=getattr(client,'request_model',None)
 models=(client.model,client.reviewer_model,client.fallback_model)+((override,) if override else ())
 return all(is_tokenharbor_free(client.base,m) for m in models) or (allowed_freeai(client) and (not override or override=='qwen7b'))

def prepare_free_client(api):
 if not allowed(api):raise ValueError('Bounded bilingual route requires an authorized free primary')
 api.providers=[p for p in getattr(api,'providers',[]) if allowed(p)];skipped=[]
 for client in [api]+api.providers:
  valid=[]
  for index,key in enumerate(client.keys):
   try:key.encode('ascii');assert '\n' not in key and '\r' not in key;valid.append(index)
   except (UnicodeEncodeError,AssertionError):skipped.append({'provider':getattr(client,'provider_name','primary'),'original_slot':index+1,'reason':'invalid_header_encoding'})
  client.keys=[client.keys[i] for i in valid]
  if not client.keys:raise ValueError('No usable authorized account header')
  client.key=client.keys[0];client.key_index=0
  for name in ['key_cooldowns','key_statuses']:
   old=getattr(client,name,{})
   if isinstance(old,dict):setattr(client,name,{j:old[i] for j,i in enumerate(valid) if i in old})
 return skipped

def make_call(api,chat,workspace,context_workspace=None,deadline=None):
 ws=Path(workspace);ctx=Path(context_workspace or workspace)
 root=Path(os.environ.get('RF_MODEL_REQUEST_ROOT',str(ctx/'reports/model_requests')))
 actual=isinstance(api,CompatibleAPI)
 if actual:
  free_policy=os.environ.get('RF_BILINGUAL_PROVIDER_POLICY','auto')
  if free_policy not in ('auto','configured','free-only'):raise ValueError('Unknown bilingual provider policy')
  free_only=(free_policy=='free-only' or (free_policy=='auto' and (any(is_tokenharbor_free(api.base,m) for m in (api.model,api.reviewer_model,api.fallback_model)) or (is_freeai(api.base) and getattr(api,'freeai_self_hosted_only',False)))))
  skipped=prepare_free_client(api) if free_only else []
  file=ws/'reports/bilingual_account_header_exclusions.json'
  existing=json.loads(file.read_text(encoding='utf-8')) if file.exists() else []
  atomic_json(file,list({json.dumps(r,sort_keys=True):r for r in existing+skipped}.values()))
  from editorial_joint import proven_free_route
  route=proven_free_route(api,[root/'requests.jsonl'])
  if route:api.request_model=route['model']
 def invoke(system,payload,role):
  wire=json.dumps(payload,ensure_ascii=False,sort_keys=True);binding=hashlib.sha256(json.dumps([system,payload,role],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
  if actual:atomic_json(ws/'request_payloads'/(binding+'.json'),{'system':system,'payload':payload,'role':role})
  journal=RequestJournal(root/'requests.jsonl') if actual else None
  token=journal.start(binding,role,len(system)+len(wire),len(system)+len(wire)) if journal else None
  previous={k:getattr(api,k,None) for k in ['max_tokens','transport_tracker','thinking_mode','deadline','call_timeout','request_timeout']} if actual else {}
  if actual:
   cap=4000 if role=='writer' else 1200
   api.max_tokens=min(previous['max_tokens'],cap) if isinstance(previous['max_tokens'],int) and previous['max_tokens']>0 else cap
   api.thinking_mode='disabled';api.call_timeout=280;api.request_timeout=150
   api.deadline=min(previous['deadline'] if isinstance(previous['deadline'],(int,float)) else float('inf'),deadline if deadline is not None else float('inf'),time.time()+300)
   api.transport_tracker=TransportTracker(root,binding,role,len(system)+len(wire))
  try:
   answer=chat(api,system,payload,role=role)
   if journal:journal.finish(token,'RETURNED',getattr(api,'last_usage',{}))
   return {'text':answer,'finish_reason':getattr(api,'last_finish_reason',None)}
  except Exception as exc:
   if journal:journal.finish(token,'FAILED',{},error_type=type(exc).__name__)
   raise
  finally:
   if actual:
    for name,value in previous.items():
     if value is None:api.__dict__.pop(name,None)
     else:setattr(api,name,value)
 return invoke
