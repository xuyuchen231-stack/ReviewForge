"""Local proof checks for a single source-bound, deferred HTTP 429 continuation."""
import copy,hashlib,json,math,time
from pathlib import Path
from execution_lease import canonical_sha,file_sha,read,_path,effective_deadline
from request_accounting import known_refusal

def _require(condition,message):
    if not condition:raise ValueError(message)

def _finite(value):return type(value) in (int,float) and math.isfinite(value)

def validate_deferred_retry(state,state_path,request_binding,retry_state,request_deadline_epoch,for_dispatch=False):
    """Read-only validation; the caller supplies the trusted receipt hash."""
    try:return _validate(state,state_path,request_binding,retry_state,request_deadline_epoch,for_dispatch)
    except (KeyError,TypeError,IndexError,AttributeError,OSError,UnicodeError) as exc:
        raise ValueError('Invalid deferred provider recovery evidence') from None

def _validate(state,state_path,request_binding,retry_state,request_deadline_epoch,for_dispatch=False):
    state_file=Path(state_path).resolve()
    _require(state_file.parent.parent.name=='autonomous_runs','Recovery requires the original run layout')
    root=state_file.parents[3]
    _path(root,state_file)
    grant=retry_state['deferred_retry']
    receipt_file=_path(root,grant['receipt_path'])
    _require(file_sha(receipt_file)==grant['grant_binding'],'Recovery receipt hash changed')
    receipt=read(receipt_file)
    _require(receipt.get('version')==1 and receipt.get('kind')=='DEFERRED_SERVER_429_CONTINUATION','Invalid recovery receipt kind')
    _require(receipt['request_binding']==request_binding,'Recovery request binding changed')
    _require(receipt['master_source_sha256']==state['master_source_sha256'],'Recovery master source changed')
    lease=state['active_execution_lease']
    _require(lease['manifest_sha256']==receipt['authorization_sha256'],'Recovery authorization changed')
    auth_files=[p for p in root.glob('*authorization*.json') if p.is_file() and file_sha(p)==receipt['authorization_sha256']]
    _require(bool(auth_files),'Original recovery authorization missing')
    auth=read(auth_files[0])
    _require(auth.get('version')==1 and auth.get('authorization')=='explicit_user_continuation','Explicit continuation authorization required')
    _require(receipt['execution_deadline_epoch']==lease['deadline_epoch']==auth['deadline_epoch'],'Recovery execution deadline changed')
    _require(receipt['request_deadline_epoch']==lease['work_deadline_epoch']==auth['work_deadline_epoch']==effective_deadline(state,work=True),'Recovery request deadline changed')
    _require(all(_finite(v) for v in (auth['started_epoch'],receipt['request_deadline_epoch'],receipt['execution_deadline_epoch'],request_deadline_epoch))
             and auth['started_epoch']<request_deadline_epoch<=receipt['request_deadline_epoch']<=receipt['execution_deadline_epoch']
             and receipt['execution_deadline_epoch']-auth['started_epoch']<=4*3600+.001,'Invalid original recovery execution window')
    _require(canonical_sha(state['strict_resume_budget'])==receipt['strict_budget_sha256']==auth['strict_budget_sha256'],'Recovery strict budget changed')
    _require(state['coherence_rounds']==receipt['coherence_round']==state['coherence_revalidation']['round']
             and state['coherence_revalidation']['binding_sha256']==receipt['coherence_revalidation_binding_sha256'],'Recovery coherence marker changed')
    physical_mode=receipt.get('continuation_mode')=='original_physical_budget'
    _require(receipt.get('continuation_mode') in (None,'original_physical_budget') and grant.get('continuation_mode')==receipt.get('continuation_mode'),'Recovery continuation mode changed')
    baseline=receipt['baseline_rate_dispatches']
    _require(type(baseline) is int and 3<=baseline<24
             and type(receipt['max_additional_dispatches']) is int and receipt['max_additional_dispatches']==(24-baseline if physical_mode else 1),'Recovery cannot increase retry allowance')
    _require(type(retry_state['rate_limit_dispatches']) is int and baseline<=retry_state['rate_limit_dispatches']<=24,'Recovery cumulative refusal count decreased')
    _validate_history(root,receipt,retry_state,baseline)
    for field in ('not_before_epoch','baseline_rate_dispatches','max_additional_dispatches'):
        _require(type(grant[field]) is type(receipt[field]) and grant[field]==receipt[field],'Recovery grant differs from bound receipt')
    _require(type(grant['used']) is bool,'Invalid recovery consumption marker')
    _require(_finite(receipt['not_before_epoch']) and receipt['not_before_epoch']<receipt['request_deadline_epoch'],'Invalid recovery admission time')
    headers=receipt['header_evidence']
    _require(isinstance(headers,list) and bool(headers),'Recovery server headers missing')
    for row in headers:
        _require(row.get('status')=='temporary_rate_limit' and row.get('http_status')==429 and row.get('code')=='rate_limit_exceeded','Recovery requires explicit ordinary HTTP 429 evidence')
        _require(type(row['account_slot']) is int and row['account_slot']>0
                 and _finite(row['observed_at_epoch']) and _finite(row['provider_retry_not_before_epoch'])
                 and type(row['retry_after_seconds']) is int and row['retry_after_seconds']>=1,'Invalid recovery header values')
        from account_allowance import retry_after_metadata
        parsed=retry_after_metadata(row['retry_after'],at=row['observed_at_epoch'])
        _require(parsed['retry_basis']==row['retry_basis'] and row['retry_basis'].startswith('provider_retry_after_')
                 and parsed['retry_after_seconds']==row['retry_after_seconds']
                 and abs(parsed['provider_retry_not_before_epoch']-row['provider_retry_not_before_epoch'])<.01,'Recovery server retry evidence changed')
    _require(receipt['not_before_epoch']>=max(row['provider_retry_not_before_epoch'] for row in headers)+3,'Recovery cannot precede provider Retry-After')
    proof=receipt['journal'];journal=_path(root,proof['path']);raw=journal.read_bytes();size=proof['prefix_bytes']
    _require(type(size) is int and 0<size<=len(raw) and raw[size-1:size]==b'\n','Recovery journal prefix is incomplete')
    prefix=raw[:size]
    _require(hashlib.sha256(prefix).hexdigest()==proof['prefix_sha256'],'Recovery journal prefix changed')
    rows=[json.loads(line) for line in prefix.splitlines() if line.strip()]
    matching=[row for row in rows if row.get('binding')==request_binding]
    transports=[row for row in matching if row.get('scope')=='transport']
    ids=proof['refusal_ids']
    _require(isinstance(ids,list) and len(ids)==len(set(ids))==baseline,'Recovery requires the exact baseline refusal IDs')
    _require(len(transports)==2*baseline and {row['request_id'] for row in transports}==set(ids),'Recovery transport refusal set changed')
    for request_id in {row['request_id'] for row in matching}:
        group=[row for row in matching if row['request_id']==request_id]
        _require(len(group)==2 and group[0].get('status')=='STARTED' and group[1].get('status') not in ('STARTED','RETURNED'),'Recovery baseline request is open, duplicated or returned')
    for request_id in ids:
        group=[row for row in transports if row['request_id']==request_id];a,b=group
        _require(a.get('status')=='STARTED' and b.get('status')=='REFUSED' and b.get('error_type')=='HTTP 429'
                 and b.get('charge_unknown') is False and not b.get('usage')
                 and a.get('role')==b.get('role') and a.get('started_epoch')==b.get('started_epoch'),'Recovery refusal is not a closed known HTTP 429')
    physical=receipt['physical_budget'];physical_file=_path(root,physical['path'])
    _require(physical_file==journal.parent/'transport_attempts'/(request_binding+'.json'),'Recovery physical ledger binding changed')
    _require(type(physical['baseline_total']) is int and physical['baseline_total']==baseline and physical['baseline_chargeable']==0 and physical['max_total']==24,'Recovery physical allowance changed')
    current=read(physical_file)
    _require(type(current['total']) is int and type(current['chargeable_or_unknown']) is int
             and baseline<=current['total']<=24 and 0<=current['chargeable_or_unknown']<=current['total'],'Recovery physical counter decreased or exceeded original cap')
    if not grant['used']:
        _require(retry_state['rate_limit_dispatches']==baseline and current['total']==baseline and current['chargeable_or_unknown']==0
                 and file_sha(physical_file)==physical['sha256'],'Unused recovery physical baseline changed')
    else:
        _require(_finite(grant['used_at_epoch']) and grant['used_at_epoch']>=receipt['not_before_epoch'],'Recovery was consumed before server admission')
        all_rows=[json.loads(line) for line in raw.splitlines() if line.strip()]
        original=[row for row in all_rows if row.get('binding')==request_binding and row.get('scope')=='transport']
        starts=[row for row in original if row.get('status')=='STARTED']
        finishes=[row for row in original if row.get('status')!='STARTED']
        _require(len(starts)==len({row['request_id'] for row in starts})==current['total']
                 and len(finishes)==len({row['request_id'] for row in finishes})
                 and {row['request_id'] for row in finishes}<={row['request_id'] for row in starts},'Recovery durable physical history changed')
        _require(current['chargeable_or_unknown']==current['total']-sum(known_refusal(row) for row in finishes),'Recovery chargeable counter changed')
        if physical_mode:
            _require(current['chargeable_or_unknown']<=3 and retry_state['rate_limit_dispatches']==sum(row.get('status')=='REFUSED' and row.get('error_type')=='HTTP 429' for row in finishes),'Recovery rate count or original charge cap changed')
        if retry_state.get('success_at_count')==(retry_state['rate_limit_dispatches'] if physical_mode else baseline):
            suffix=[json.loads(line) for line in raw[size:].splitlines() if line.strip()]
            _require(any(row.get('binding')==request_binding and row.get('scope')=='transport' and row.get('status')=='RETURNED'
                         and row.get('started_epoch',0)>=grant['used_at_epoch'] for row in suffix),'Recovery success has no durable returned transport')
    if physical_mode and for_dispatch and (current['total']>=24 or current['chargeable_or_unknown']>=3):
        from efficient_payload import InputBudgetExceeded
        raise InputBudgetExceeded('Original physical request budget exhausted; no HTTP send made')
    return receipt

def _history_link(receipt,history):
    _require(bool(history),'Recovery predecessor history missing')
    latest=history[-1]
    expected={'retry_state_sha256':latest['snapshot_sha256'],'receipt_sha256':latest['receipt_sha256'],
              'history_length':len(history)-1,'history_sha256':canonical_sha(history[:-1])}
    _require(receipt.get('predecessor')==expected,'Recovery predecessor history binding changed')

def _validate_history(root,receipt,retry_state,baseline):
    history=retry_state.get('deferred_retry_history',[])
    _require(isinstance(history,list),'Invalid recovery history')
    if baseline==3:
        _require(not history and receipt.get('predecessor') is None,'Initial recovery cannot replace earlier history')
        return
    _history_link(receipt,history)
    _require(len(history)==baseline-3,'Recovery predecessor sequence changed')
    previous_auths=set()
    for index,entry in enumerate(history):
        snapshot=entry['snapshot'];prior=snapshot['deferred_retry'];prior_baseline=prior['baseline_rate_dispatches']
        _require('deferred_retry_history' not in snapshot
                 and entry['snapshot_sha256']==canonical_sha(snapshot),'Recovery predecessor snapshot changed')
        _require(prior.get('used') is True and type(prior_baseline) is int and prior_baseline==3+index
                 and snapshot['rate_limit_dispatches']==prior_baseline+1
                 and prior['max_additional_dispatches']==1,'Recovery predecessor was not a consumed refusal admission')
        prior_file=_path(root,prior['receipt_path'])
        _require(file_sha(prior_file)==prior['grant_binding']==entry['receipt_sha256'],'Recovery predecessor receipt changed')
        old=read(prior_file)
        _require(old['request_binding']==receipt['request_binding'] and old['master_source_sha256']==receipt['master_source_sha256']
                 and old['baseline_rate_dispatches']==prior_baseline and old['max_additional_dispatches']==1
                 and old['strict_budget_sha256']==receipt['strict_budget_sha256']
                 and old['coherence_round']==receipt['coherence_round']
                 and old['coherence_revalidation_binding_sha256']==receipt['coherence_revalidation_binding_sha256'],'Recovery predecessor source binding changed')
        _require(_finite(prior['used_at_epoch']) and prior['used_at_epoch']>=old['not_before_epoch']
                 and prior['not_before_epoch']==old['not_before_epoch'],'Recovery predecessor consumption time changed')
        if index:_history_link(old,history[:index])
        else:_require(old.get('predecessor') is None,'Initial predecessor history changed')
        _require(old['authorization_sha256'] not in previous_auths,'Recovery cannot reuse a predecessor authorization')
        previous_auths.add(old['authorization_sha256'])
        old_proof=old['journal'];old_journal=_path(root,old_proof['path'])
        _require(old_journal==_path(root,receipt['journal']['path'])
                 and 0<old_proof['prefix_bytes']<=receipt['journal']['prefix_bytes']
                 and hashlib.sha256(old_journal.read_bytes()[:old_proof['prefix_bytes']]).hexdigest()==old_proof['prefix_sha256'],'Recovery predecessor journal prefix changed')
    if receipt.get('continuation_mode')=='original_physical_budget':
        _require(receipt['authorization_sha256']==old['authorization_sha256'],'Physical-budget continuation requires the current authorization')
    else:_require(receipt['authorization_sha256'] not in previous_auths,'Recovery successor requires a new explicit authorization')

def prepare_deferred_retry(state,state_path,receipt_path,receipt_sha,request_deadline_epoch):
    """Build and validate a proposed grant/history on a copy; never mutate state."""
    receipt=read(receipt_path);binding=receipt['request_binding']
    current=state.get('provider_wait_attempts',{}).get(binding,{})
    proposed=copy.deepcopy(current);existing=proposed.get('deferred_retry')
    if existing is not None and existing.get('receipt_path')==str(Path(receipt_path).resolve()) and existing.get('grant_binding')==receipt_sha:
        validate_deferred_retry(state,state_path,binding,proposed,request_deadline_epoch)
        return proposed
    if existing is not None:
        _require(existing.get('used') is True,'Cannot replace an unconsumed recovery grant')
        snapshot={k:copy.deepcopy(v) for k,v in current.items() if k!='deferred_retry_history'}
        entry={'snapshot':snapshot,'snapshot_sha256':canonical_sha(snapshot),'receipt_sha256':existing['grant_binding']}
        history=proposed.setdefault('deferred_retry_history',[])
        _require(isinstance(history,list),'Invalid recovery history')
        history.append(entry)
    proposed['deferred_retry']={'receipt_path':str(Path(receipt_path).resolve()),'grant_binding':receipt_sha,
        **{field:receipt[field] for field in ('not_before_epoch','baseline_rate_dispatches','max_additional_dispatches')},'used':False}
    if 'continuation_mode' in receipt:proposed['deferred_retry']['continuation_mode']=receipt['continuation_mode']
    validate_deferred_retry(state,state_path,binding,proposed,request_deadline_epoch)
    return proposed

def grant_deferred_retry(state,state_path,receipt_path,receipt_sha,request_deadline_epoch):
    """Operator admission: preserve counters and archive any consumed predecessor."""
    proposed=prepare_deferred_retry(state,state_path,receipt_path,receipt_sha,request_deadline_epoch)
    receipt=read(receipt_path);binding=receipt['request_binding']
    current=state['provider_wait_attempts'][binding]
    if proposed==current:return current['deferred_retry']
    _require(receipt['not_before_epoch']<=time.time()<request_deadline_epoch-2,'Deferred recovery is not due within the original deadline')
    from reviewforge import atomic_json
    if 'deferred_retry_history' in proposed:current['deferred_retry_history']=proposed['deferred_retry_history']
    current['deferred_retry']=proposed['deferred_retry']
    atomic_json(state_path,state)
    return current['deferred_retry']
