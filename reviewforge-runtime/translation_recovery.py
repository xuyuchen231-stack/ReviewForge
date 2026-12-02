"""Recover exact, independently approved translations without new retry grants.
Archives are explicit local inputs. A cache flag alone is never an approval.
"""
import hashlib,json,re
from pathlib import Path
from response_helpers import parse_json_response,cached_text
from translation_pipeline import TOKEN,translation_cache_path,validate_unit

MSE_PATTERN=r'(?<![A-Za-z0-9_])MSEs?(?![A-Za-z0-9_])'
RMSE_PATTERN=r'(?<![A-Za-z0-9_])RMSEs?(?![A-Za-z0-9_])'

def metric_kind(source):
 """Identify a single metric, counting full names without conflating roots."""
 root_name=r'\broot[\s-]+mean[\s-]+square(?:d)?[\s-]+errors?\b'
 root=bool(re.search(root_name,source,re.I))
 remaining=re.sub(root_name,' ',source,flags=re.I)
 if re.search(r'\bsquare[\s-]+root\b|\bsqrt\b',remaining,re.I):return None
 mse=bool(re.search(MSE_PATTERN,remaining) or re.search(r'\bmean[\s-]+square(?:d)?[\s-]+errors?\b',remaining,re.I))
 rmse=root or bool(re.search(RMSE_PATTERN,source))
 return ('MSE' if mse else 'RMSE') if mse!=rmse else None

def metric_guard(source,candidate):
 kind=metric_kind(source)
 if kind=='MSE' and ('均方根误差' in candidate or re.search(RMSE_PATTERN,candidate)):return False,'MSE mistranslated as RMSE'
 if kind=='RMSE' and ('均方误差' in candidate or re.search(MSE_PATTERN,candidate)):return False,'RMSE mistranslated as MSE'
 return True,''

def repair_metric_terms(source,candidate):
 """Correct unambiguous prose terminology, leaving protected atoms untouched."""
 from translation_pipeline import TOKEN
 kind=metric_kind(source)
 if kind is None:return candidate,[]
 mse=kind=='MSE'
 edits=[]
 def repair(text):
  if TOKEN.fullmatch(text):return text
  pairs=[('均方根误差','均方误差'),('RMSE','MSE')] if mse else [('均方误差','均方根误差'),('MSE','RMSE')]
  for before,after in pairs:
   pattern=re.escape(before) if not before.isascii() else r'(?<![A-Za-z0-9_])'+before+r'(s?)(?![A-Za-z0-9_])'
   replacement=after if not before.isascii() else lambda match:after+match.group(1)
   changed,n=re.subn(pattern,replacement,text)
   if n:edits.append({'from':before,'to':after,'count':n});text=changed
  return text
 return ''.join(repair(t) for t in re.split('('+TOKEN.pattern+')',candidate)),edits

def _read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def _sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def _pair(row):return (row['id'],row['en'].strip(),row['zh'].strip())

def review_events(directory,times):
 """Index actual complete pairs, including negative and unparseable decisions."""
 from translation_workflow import parse_reviews
 directory=Path(directory);events={}
 for f in (directory/'request_payloads').glob('*.json'):
  req=_read(f);rows=req.get('payload',{}).get('units',[])
  if req.get('role')!='reviewer' or not rows or not all(isinstance(u,dict) and all(k in u for k in ['id','en','zh']) for u in rows):continue
  response=directory/'responses'/f.name
  if not response.exists():response=directory/'reports/bilingual_workflow/responses'/f.name
  if not response.exists():continue
  binding=hashlib.sha256(json.dumps([req['system'],req['payload'],req['role']],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
  if binding!=f.stem:raise ValueError('Archive request binding mismatch')
  record=_read(response);raw=cached_text(record)
  repair=record.get('local_envelope_repair')
  if repair and _sha(directory/'response_originals'/f.name)!=repair['raw_response_sha256']:raise ValueError('Unverified repaired response')
  try:
   parsed=parse_reviews(raw,[r['id'] for r in rows],partial=True)
  except (ValueError,KeyError,TypeError):parsed={}
  # Empty/malformed verdict is not a pass, and blocks later evidence reuse.
  for row in rows:
   events.setdefault(_pair(row),[]).append({'binding':binding,'epoch':times.get(binding,0),'accepted':parsed.get(row['id'],{}).get('accepted',False),'request':str(f),'response':str(response)})
 return events

def archive_index(units,context,archive,journal,current_directory=None):
 from translation_workflow import legacy_approval,sha
 archive=Path(archive);audit=_read(archive/'strict_final_audit.json')
 if audit.get('status')!='PASS':raise ValueError('Archive has no completed fidelity audit')
 times={}
 for line in Path(journal).read_text(encoding='utf-8').splitlines():
  row=json.loads(line)
  if row.get('scope')=='transport' and row.get('status')=='RETURNED':times[row['binding']]=max(times.get(row['binding'],0),row.get('started_epoch',0))
 events=review_events(archive,times)
 if current_directory:
  for key,values in review_events(current_directory,times).items():events.setdefault(key,[]).extend(values)
 proofs={}
 for unit in units:
  key=unit['key'];i=unit['id']
  if key!=sha(context+'\0'+unit['source']):raise ValueError('Archive context/source key mismatch')
  file=translation_cache_path(archive/'reports/translation_units',key)
  if not file.exists() or i not in audit.get('current_translation_receipts',{}):continue
  cache=_read(file)
  if cache.get('source_sha256')!=key:raise ValueError('Archive cache key changed')
  candidate=cache['text'];restore=lambda s:TOKEN.sub(lambda m:unit['saved'][int(m.group()[9:15])],s)
  target=(i,restore(unit['source']).strip(),restore(candidate).strip())
  if not metric_guard(target[1],target[2])[0]:raise ValueError('Archive metric terminology defect')
  records=events.get(target,[])
  if not records:raise ValueError('Missing actual source/target receipt')
  known=[r for r in records if r['epoch']>0]
  if len(known)!=len(records):raise ValueError('Missing actual returned transport record')
  latest=max(known,key=lambda r:r['epoch'])
  if not latest['accepted']:raise ValueError('Later negative/unresolved review for same bilingual pair')
  bindings={r['binding'] for r in audit['current_translation_receipts'][i]}
  matching=[r for r in known if r['accepted'] and r['binding'] in bindings]
  if not matching:raise ValueError('Audit has no matching explicit positive receipt')
  event=max(matching,key=lambda r:r['epoch']);req=_read(event['request']);pair=next(u for u in req['payload']['units'] if _pair(u)==target)
  # The actual raw response is interpreted again; the audit flag is not trusted.
  record=_read(event['response']);data=parse_json_response(cached_text(record))[0];rows=data.get('units',[])
  if len([r for r in rows if r.get('id')==i])!=1:raise ValueError('Conflicting archive review rows')
  row=next(r for r in rows if r.get('id')==i)
  proof=legacy_approval(unit,candidate,context,pair,row,_sha(event['response']))
  proof['evidence']={'archive':str(archive),'request':event['request'],'response':event['response'],'request_sha256':_sha(event['request']),'response_sha256':_sha(event['response']),'binding':event['binding'],'epoch':event['epoch'],'inherited_prior_revision':True}
  proofs[i]=proof
 return proofs

def restore_verified(units,state,context,proofs,blocked=()):
 from translation_workflow import source_contract,sha
 restored=[]
 for unit in units:
  i=unit['id'];r=state['units'][i]
  if r['accepted'] or i in blocked or i not in proofs:continue
  proof=proofs[i];candidate=proof.get('candidate','')
  if isinstance(candidate,str) and sha(candidate.strip())==r.get('rejected_candidate_sha256'):continue
  if proof.get('source_sha256')!=source_contract(unit) or proof.get('context_sha256')!=sha(context) or proof.get('candidate_sha256')!=sha(candidate) or proof.get('checks')!='1111' or proof.get('issues') or not proof.get('receipt_sha256') or not validate_unit(unit['source'],candidate)[0] or not metric_guard(unit['source'],candidate)[0]:raise ValueError('Invalid recovered bilingual proof')
  r.setdefault('history',[]).append({'restored_verified_snapshot':proof.get('evidence',{}),'previous_candidate_sha256':r.get('candidate_sha256'),'previous_reason':r.get('reason')})
  r.update(accepted=True,candidate=candidate,candidate_sha256=sha(candidate),receipt=proof,needs_review=False)
  restored.append(i)
 return restored

def recover_checkpoint(units,state,context,config,current_directory):
 from translation_workflow import source_contract,sha,budget_used
 unresolved=[u for u in units if not state['units'][u['id']]['accepted']]
 if not unresolved:return []
 proofs={}
 for archive in config.get('archives',[]):
  proofs.update(archive_index(unresolved,context,archive['directory'],archive['journal'],current_directory))
 restored=restore_verified(unresolved,state,context,proofs,blocked=config.get('blocked_units',{}))
 for unit in unresolved:
  i=unit['id'];r=state['units'][i];edit=config.get('pending_patches',{}).get(i)
  if r['accepted'] or not edit:continue
  if r.get('pending_patch_sha256')==sha(json.dumps(edit,ensure_ascii=False,sort_keys=True)):continue
  if i not in config.get('blocked_units',{}) or i not in proofs:raise ValueError('Unbound pending patch base')
  proof=proofs[i];base=proof['candidate'];restore=lambda s:TOKEN.sub(lambda m:unit['saved'][int(m.group()[9:15])],s)
  if edit.get('source_sha256')!=source_contract(unit) or edit.get('context_sha256')!=sha(context) or edit.get('base_candidate_sha256')!=sha(base) or edit.get('source_excerpt','') not in restore(unit['source']) or not edit.get('source_excerpt'):raise ValueError('Pending patch source/base mismatch')
  before=edit['before'];after=edit['after']
  if not before or base.count(before)!=1 or not isinstance(after,str):raise ValueError('Pending patch is not exact unique replacement')
  candidate=base.replace(before,after,1)
  if candidate==base or not validate_unit(unit['source'],candidate)[0] or not metric_guard(restore(unit['source']),restore(candidate))[0]:raise ValueError('Invalid pending translation patch')
  # No new writer allowance. Must fit the existing normal reviewer counter.
  if budget_used(r,'reviewer')>=2:raise ValueError('Existing reviewer budget exhausted for pending patch')
  r.setdefault('history',[]).append({'staged_unaccepted_patch':edit,'base_receipt_evidence':proof['evidence'],'previous_reason':r.get('reason')})
  r.update(accepted=False,candidate=candidate,candidate_sha256=sha(candidate),needs_review=True,pending_patch_sha256=sha(json.dumps(edit,ensure_ascii=False,sort_keys=True)))
 return restored
