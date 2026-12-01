"""Explicit user-issued continuation windows; no model-work or historical-clock reset."""
import hashlib,json,math,time
from pathlib import Path

def canonical_sha(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf-8')).hexdigest()
def file_sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def _path(base,value):
    path=(base/str(value)).resolve()
    if not path.is_relative_to(base) or not path.is_file():raise ValueError('Continuation artifact outside authorized local bundle')
    return path

def _bound(base,binding):
    path=_path(base,binding['path'])
    if file_sha(path)!=binding['sha256']:raise ValueError('Continuation artifact hash changed')
    return path

def effective_deadline(state,work=False):
    lease=state.get('active_execution_lease')
    if lease:
        key='work_deadline_epoch' if work else 'deadline_epoch'
        if lease.get('window_mode')=='until_complete':
            if lease.get(key) is not None:raise ValueError('Unbounded lease contains a finite deadline')
            return float('inf')
        return float(lease[key])
    return float(state.get('work_deadline',state['deadline']) if work else state['deadline'])

def _observation(base,audit,raw,reservation,proof):
    if proof['raw_reservation']!=reservation or canonical_sha(reservation)!=proof['raw_reservation_sha256']:
        raise ValueError('Historical non-dispatch reservation binding changed')
    start,stop=proof['byte_start'],proof['byte_end']
    if type(start) is not int or type(stop) is not int or not 0<=start<stop<=audit['journal_byte_length']:
        raise ValueError('Invalid historical logical interval')
    part=raw[start:stop]
    if hashlib.sha256(part).hexdigest()!=proof['exact_interval_sha256']:raise ValueError('Historical logical interval hash changed')
    # Require line-boundary aligned, complete logical START/FAILED; never infer from text.
    if (start and raw[start-1:start]!=b'\n') or raw[stop-1:stop]!=b'\n':raise ValueError('Historical interval is not a complete journal interval')
    rows=[json.loads(line) for line in part.decode('utf-8').splitlines() if line.strip()]
    if not rows:raise ValueError('Empty historical interval')
    a,b=rows[0],rows[-1]
    if (a.get('scope')!='logical' or a.get('status')!='STARTED' or b.get('scope')!='logical' or b.get('status')!='FAILED'
        or a.get('request_id')!=b.get('request_id') or a.get('request_id')!=proof['logical_request_id']
        or a.get('binding')!=proof['binding'] or b.get('binding')!=proof['binding']
        or a.get('role')!=reservation['role'] or b.get('role')!=reservation['role']
        or not 0<=a.get('started_epoch',-1)-reservation['reserved_epoch']<.1):raise ValueError('Historical logical request identity changed')
    if any(row.get('scope')=='transport' and row.get('status')=='STARTED' for row in rows):raise ValueError('A real transport dispatch cannot receive non-dispatch credit')
    if any(row.get('scope')=='logical' and row.get('status')=='STARTED' for row in rows[1:]):raise ValueError('Overlapping logical requests cannot prove non-dispatch')
    line_start=raw[:start].count(b'\n')+1;line_stop=raw[:stop].count(b'\n')
    if line_start!=proof['start_line'] or line_stop!=proof['finish_line']:raise ValueError('Historical interval line binding changed')
    return {'type':'VerifiedJournalNonDispatch','sequence':reservation['sequence'],'unit_id':reservation['unit_id'],
            'role':reservation['role'],'reservation_sha256':canonical_sha(reservation),'binding':proof['binding'],
            'journal_prefix_bytes':audit['journal_byte_length'],'journal_prefix_sha256':audit['journal_full_sha256'],
            'byte_start':start,'byte_end':stop,'interval_sha256':proof['exact_interval_sha256'],'transport_start_count':0}

def verify_continuation(workspace,run,state,auth_path):
    base=Path(auth_path).resolve().parent;auth_file=Path(auth_path).resolve();auth=read(auth_file);auth_sha=file_sha(auth_file)
    if auth.get('version') not in (1,2) or auth.get('authorization')!='explicit_user_continuation':raise ValueError('An explicit user continuation manifest is required')
    times=[auth.get(k) for k in ('started_epoch','work_deadline_epoch','deadline_epoch')]
    start,work,end=times
    if auth.get('version')==2:
        if (auth.get('window_mode')!='until_complete' or auth.get('explicit_user_no_time_limit') is not True
                or type(start) not in (int,float) or not math.isfinite(start) or start>time.time()
                or work is not None or end is not None):raise ValueError('An explicit user no-time-limit authorization is required')
    else:
        if any(type(value) not in (int,float) or not math.isfinite(value) for value in times):raise ValueError('Invalid continuation execution window')
        if not start<work<=end or end-start>4*3600+.001 or not start<=time.time()<end:raise ValueError('Continuation window must be finite, active and at most four hours')
    audit_file=_bound(base,auth['admission_audit']);audit=read(audit_file);parent_file=_bound(base,auth['parent_state']);parent=read(parent_file)
    if file_sha(parent_file)!=audit['state_sha256']:raise ValueError('Parent state is not the audited checkpoint')
    if canonical_sha(parent['strict_resume_budget'])!=auth['strict_budget_sha256']:raise ValueError('Parent model budget binding changed')
    if state['master_source_sha256']!=audit['source_master_sha256'] or parent['master_source_sha256']!=state['master_source_sha256']:raise ValueError('Continuation master source changed')
    policy=state['strict_resume_budget']['policy_sha256']
    if policy!=auth['parent_policy_sha256'] or parent['strict_resume_budget']['policy_sha256']!=policy:raise ValueError('Continuation cannot replace the original strict policy')
    _bound(base,{'path':audit['original_claim_path'],'sha256':audit['original_claim_sha256']})
    for field in ('deadline','work_deadline','session_started','started'):
        if state.get(field)!=parent.get(field):raise ValueError('Historical execution clock was rewritten')
    existing=[entry for entry in state.get('execution_lease_history',[]) if entry.get('manifest_sha256')==auth_sha]
    if not existing and file_sha(Path(run)/'autonomous_state.json')!=audit['state_sha256']:raise ValueError('Current checkpoint differs from the explicitly audited parent')
    baseline=parent['strict_resume_budget'];current=state['strict_resume_budget'];old_rows=baseline['reservations']
    if current['units']!=baseline['units'] or current['reservations'][:len(old_rows)]!=old_rows:raise ValueError('Original model budget or reservations were rewritten')
    if any(state.get(k,0)<parent.get(k,0) for k in ('calls','requests_attempted')):raise ValueError('Cumulative request counters decreased')
    if any(state['tasks'][key].get('visits',0)<row.get('visits',0) for key,row in parent['tasks'].items()):raise ValueError('Cumulative visits decreased')
    journal=_path(base,audit['journal_path']);raw=journal.read_bytes();prefix=raw[:audit['journal_byte_length']]
    if len(prefix)!=audit['journal_byte_length'] or hashlib.sha256(prefix).hexdigest()!=audit['journal_full_sha256']:raise ValueError('Historical request journal prefix changed')
    accepted={}
    for key,binding in audit['preserve_accepted_units'].items():
        record=Path(run)/'synthesis_candidates/accepted'/(key+'.json');text=record.with_suffix('.tex')
        if (file_sha(record)!=binding['review_json_sha256'] or file_sha(text)!=binding['tex_sha256']
            or read(record).get('status')!='model_review_passed' or state['tasks'][key].get('status')!='completed'):
            # A real later global verdict may revoke an originally admitted
            # unit. Resume only with the native exact revocation/delta proof;
            # this admits work and never changes a scientific approval.
            proved=False
            if existing and state.get('active_execution_lease',{}).get('manifest_sha256')==auth_sha:
                try:
                    from scoped_coherence_delta import validate_delta_admission
                    proved=validate_delta_admission(Path(run),key,binding) is True
                except (ImportError,AttributeError,ValueError,OSError,KeyError,TypeError):pass
            if not proved:raise ValueError('A previously accepted unit changed during continuation admission')
        accepted[key]=binding
    observations=[]
    for proof in audit['dispatch_interval_observations']:
        if proof.get('transport_start_count')!=0:continue
        reservation=next((row for row in old_rows if row['sequence']==proof['sequence']),None)
        if reservation is None:raise ValueError('Historical observation names no reservation')
        observations.append(_observation(base,audit,prefix,reservation,proof))
    return {'manifest':auth,'manifest_sha256':auth_sha,'audit_sha256':file_sha(audit_file),'base':base,'parent':parent,
            'observations':observations,'accepted':accepted,'same_visit_candidates':audit.get('same_visit_admission_candidates',[])}

def apply_continuation(run,state,verified):
    auth=verified['manifest'];auth_sha=verified['manifest_sha256'];parent=verified['parent']
    budget=state['strict_resume_budget'];observations=budget.setdefault('non_dispatch_observations',[])
    for item in verified['observations']:
        record={**item,'admission_audit_sha256':verified['audit_sha256'],'continuation_manifest_sha256':auth_sha}
        if not any(old.get('sequence')==record['sequence'] and old.get('reservation_sha256')==record['reservation_sha256'] for old in observations):observations.append(record)
    lease={'manifest_sha256':auth_sha,'parent_state_sha256':auth['parent_state']['sha256'],'started_epoch':auth['started_epoch'],
           'work_deadline_epoch':auth['work_deadline_epoch'],'deadline_epoch':auth['deadline_epoch'],'original_window_result':'expired_with_unresolved'}
    if auth.get('version')==2:lease['window_mode']='until_complete'
    history=state.setdefault('execution_lease_history',[])
    if not any(old.get('manifest_sha256')==auth_sha for old in history):history.append(lease)
    state['active_execution_lease']=lease
    sequences={row['sequence'] for row in observations if row.get('continuation_manifest_sha256')==auth_sha}
    admissions=state.setdefault('continuation_stage_admissions',[])
    for item in verified['same_visit_candidates']:
        key=item['unit_id'];task=state['tasks'][key]
        if item['proof_sequence'] not in sequences:raise ValueError('Same-visit admission has no verified non-dispatch observation')
        if task.get('status')!='retry':continue # Never reopen blocked or completed work.
        if any(old.get('manifest_sha256')==auth_sha and old.get('proof_sequence')==item['proof_sequence'] for old in admissions):continue
        if task.get('visits')!=item['visit'] or parent['tasks'][key].get('visits')!=item['visit']:raise ValueError('Same-visit admission cannot allocate another visit')
        if task.get('cooldown_stage_cursor'):continue
        task['cooldown_stage_cursor']={'visit':item['visit'],'stage':item['stage'],'source_sha256':state['master_source_sha256'],
            'retry_not_before_epoch':time.time(),'last_dispatch_count':0,'last_request_binding':item['binding'],
            'historical_non_dispatch_sequence':item['proof_sequence'],'continuation_manifest_sha256':auth_sha}
        admissions.append({'manifest_sha256':auth_sha,'proof_sequence':item['proof_sequence'],'unit_id':key,'visit':item['visit']})
