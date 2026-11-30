"""Explicit checkpoint continuation without extending time or refunding model work.

A source-bound forensic mapping carries old returned drafts/reviews. New request
callback reservations are persisted before HTTP and never refunded on failure.
They supplement, and never rewrite, the append-only transport usage journal.
"""
import hashlib,json,time
from pathlib import Path

class StrictBudgetExhausted(ValueError):pass

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def checked(base,item):
    path=(base/item['path']).resolve()
    if not path.is_relative_to(base) or not path.is_file() or sha(path)!=item['sha256']:
        raise ValueError('Strict recovery artifact binding failed')
    return path

def reserve_request(state,path,role,payload):
    budget=state.get('strict_resume_budget')
    if not budget:return
    phase=state.get('phase')
    scientific=(role=='writer' and phase=='writing' and 'body' in payload) or (role=='reviewer' and phase=='reviewing' and 'candidate' in payload)
    if not scientific:return
    key=state.get('active_unit');row=budget['units'].get(key)
    if row is None:raise ValueError('Unknown strict recovery request unit')
    maximum=2 if role=='writer' else 4
    used=used_model_calls(state,key,role)
    if used>=maximum:raise StrictBudgetExhausted('Original '+role+' allowance exhausted for '+key)
    budget['reservations'].append({'unit_id':key,'role':role,'reserved_epoch':time.time(),'sequence':len(budget['reservations'])+1})
    from reviewforge import atomic_json
    atomic_json(path,state)
    return budget['reservations'][-1]['sequence']

def proven_no_http(row):
    proof=row.get('dispatch_proof',{})
    return (row.get('dispatch_status')=='NO_HTTP_DISPATCH' and proof.get('type')=='ProviderCooldown'
            and type(proof.get('dispatch_count')) is int and proof['dispatch_count']==0)

def mark_cooldown_dispatch(state,path,sequence,error):
    from provider_errors import ProviderCooldown
    if sequence is None or not isinstance(error,ProviderCooldown):return False
    budget=state['strict_resume_budget'];row=next(r for r in budget['reservations'] if r['sequence']==sequence)
    row['dispatch_status']='NO_HTTP_DISPATCH' if error.dispatch_count==0 else 'TRANSPORT_DISPATCHED_FAILURE'
    row['dispatch_proof']={'type':'ProviderCooldown','dispatch_count':error.dispatch_count,
                           'retry_not_before_epoch':error.retry_not_before_epoch}
    from reviewforge import atomic_json
    atomic_json(path,state)
    return True

def observed_no_http(state,row):
    from execution_lease import canonical_sha
    histories={entry.get('manifest_sha256') for entry in state.get('execution_lease_history',[])}
    return any(proof.get('type')=='VerifiedJournalNonDispatch' and proof.get('transport_start_count')==0
               and proof.get('sequence')==row['sequence'] and proof.get('reservation_sha256')==canonical_sha(row)
               and proof.get('continuation_manifest_sha256') in histories
               for proof in state['strict_resume_budget'].get('non_dispatch_observations',[]))

def used_model_calls(state,unit_id,role):
    budget=state['strict_resume_budget']
    return budget['units'][unit_id][role]+sum(row['unit_id']==unit_id and row['role']==role
        and not proven_no_http(row) and not observed_no_http(state,row) for row in budget['reservations'])

def remaining_model_calls(state,unit_id,role):
    if role not in ('writer','reviewer'):raise ValueError('Unknown model budget role')
    return max(0,(2 if role=='writer' else 4)-used_model_calls(state,unit_id,role))

class StrictResume:
    def __init__(self,workspace,policy_path,continuation=None):
        from synthesis_pipeline import digest,units
        self.policy_path=Path(policy_path).resolve();policy=read(self.policy_path)
        self.base=self.policy_path.parent;self.policy_sha=sha(self.policy_path)
        if set(policy)-{'mapping','run_once','pending_reviews','saved_boundary'}:raise ValueError('Strict policy cannot override runtime budgets')
        mapping_path=checked(self.base,policy['mapping']);mapping=read(mapping_path)
        run_once=read(checked(self.base,policy['run_once']))
        ws=Path(workspace).resolve();pointer=read(ws/'autonomous_active.json')
        self.run=(ws/pointer['run_directory']).resolve()
        if not self.run.is_relative_to(ws):raise ValueError('Strict run directory escaped workspace')
        self.path=self.run/'autonomous_state.json';self.state=read(self.path)
        continuation_verified=None
        if continuation is not None:
            from execution_lease import verify_continuation
            continuation_verified=verify_continuation(ws,self.run,self.state,continuation)
        original=(self.run/'review_en.tex').read_text(encoding='utf-8')
        if digest(original)!=mapping['source_master_sha256'] or digest(original)!=self.state['master_source_sha256']:
            raise ValueError('Strict original source binding changed')
        if digest((ws/self.state['source_name']).read_text(encoding='utf-8'))!=digest(original):raise ValueError('Strict workspace source changed')
        self.units={u['id']:u for u in units(original)}
        if set(self.units)!=set(mapping['units']) or set(self.units)!=set(self.state['tasks']):raise ValueError('Strict task inventory changed')
        deadline=min(float(self.state['deadline']),float(run_once['deadline_epoch']),float(mapping['original_job_deadline_epoch']))
        if time.time()>=deadline and continuation_verified is None:raise TimeoutError('Original overall deadline exhausted')
        if not self.state.get('work_deadline') or self.state['work_deadline']>deadline:raise ValueError('Invalid saved writing deadline')
        if continuation_verified is None:self.state['deadline']=deadline
        # Verify immutable old evidence and returned response files, never live append targets.
        for relative,expected in mapping['file_hashes'].items():
            if relative.replace('\\','/').startswith('frozen_failure_checkpoint/'):
                path=(self.base/relative).resolve()
                if not path.is_relative_to(self.base) or sha(path)!=expected:raise ValueError('Historical recovery evidence changed')
        journal=mapping['journal_snapshot'];raw=(self.base/journal['path']).read_bytes()
        if hashlib.sha256(raw[:journal['byte_length']]).hexdigest()!=journal['prefix_sha256']:raise ValueError('Historical request journal was rewritten')
        stale=[key for key,t in self.state['tasks'].items() if t.get('in_flight')]
        if stale:
            if 'saved_boundary' not in policy:raise ValueError('In-flight checkpoint needs an explicit saved-boundary diagnosis')
            boundary_path=checked(self.base,policy['saved_boundary']);boundary=read(boundary_path)
            events=[json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
            finished={event.get('request_id') for event in events if event.get('status')!='STARTED'}
            if (boundary.get('status')!='STOPPED_AT_SAVED_BOUNDARY' or boundary.get('pending_http_reservations')!=0
                or boundary.get('native_phase')!='provider_backoff' or boundary.get('original_deadline_epoch')!=mapping['original_job_deadline_epoch']
                or Path(boundary.get('run','')).name!=self.run.name
                or any(event.get('status')=='STARTED' and event.get('request_id') not in finished for event in events)
                or any(self.state['tasks'][key].get('status')!='retry' for key in stale)):
                raise ValueError('In-flight checkpoint has no verified empty-transport saved boundary')
            self.state.setdefault('strict_stale_activity_diagnosis',[]).extend({'unit_id':key,'boundary_sha256':sha(boundary_path),'reason':'saved provider-backoff flag after all HTTP reservations finished; no visit refunded'} for key in stale)
            for key in stale:self.state['tasks'][key]['in_flight']=False
        if self.state.get('calls',0)<sum(row.get('successful_return_calls',0) for row in mapping['units'].values()):raise ValueError('Saved cumulative calls are below historical evidence')
        budget=self.state.get('strict_resume_budget');resuming_existing_budget=bool(budget)
        if budget and budget.get('policy_sha256')!=self.policy_sha:raise ValueError('Strict recovery policy changed')
        if not budget:
            budget={'policy_sha256':self.policy_sha,'mapping_sha256':sha(mapping_path),'units':{},'reservations':[],
                    'scope':'Original returned manuscript drafts/reviews plus conservative new callback reservations, including failed callbacks; transport journal remains authoritative for HTTP/usage.'}
            for key,row in mapping['units'].items():
                w=row['writer_drafts_returned'];r=row['scientific_review_returns_including_invalid_protocol']
                if type(w) is not int or type(r) is not int or w<0 or r<0 or w>2 or r>4:raise ValueError('Historical original allowance invalid')
                budget['units'][key]={'writer':w,'reviewer':r}
                task=self.state['tasks'][key];task['visits']=max(task.get('visits',0),w)
            self.state['strict_resume_budget']=budget
            self._carry_negative_reviews(mapping)
        self.pending={}
        for key,item in policy.get('pending_reviews',{}).items():
            if continuation_verified and key in continuation_verified['manifest'].get('selected_repairs',{}):continue
            if key not in self.units:raise ValueError('Unknown pending review unit')
            candidate_path=checked(self.base,item['candidate']);receipt_path=checked(self.base,item['receipt'])
            receipt=read(receipt_path);receipt_sha256=sha(receipt_path)
            candidate=candidate_path.read_text(encoding='utf-8')
            raw_path=self.run/'synthesis_candidates'/(key+'.tex');record_path=raw_path.with_suffix('.json');record=read(record_path)
            # A recovery packet is an interrupted-stage continuation, not a reusable
            # invitation to re-review a scientific rejection or undo a revocation.
            # Native result writers may omit the temporary receipt field; the
            # persisted same-policy budget still proves this recovery already began.
            if record.get('status')!='review_pending' and (
                    record.get('strict_pending_receipt_sha256')==receipt_sha256 or resuming_existing_budget):
                continue
            from synthesis_pipeline import contract_digest,matrix_for_unit,unit_evidence
            plan=read(self.run/'synthesis_plan.json');argument=next(u for u in plan['units'] if u['id']==key)
            current=contract_digest(plan,matrix_for_unit(self.run,key),unit_evidence(self.run,self.units[key],argument),key)
            if receipt['unit_id']!=key or receipt['source_sha256']!=digest(original) or receipt['unit_source_sha256']!=self.units[key]['source_sha256'] or receipt['contract_sha256']!=current:
                raise ValueError('Pending review source/contract binding changed')
            if sha(raw_path) not in (receipt['raw_candidate_sha256'],receipt['canonical_candidate_sha256']) or digest(candidate)!=receipt['canonical_candidate_sha256']:
                raise ValueError('Pending candidate binding changed')
            from math_spacing_restore import restore_protected_math_spacing
            if sha(raw_path)==receipt['raw_candidate_sha256']:
                restored,audit=restore_protected_math_spacing(self.units[key]['body'],raw_path.read_text(encoding='utf-8'))
                if restored!=candidate or audit['status']!='RESTORED':raise ValueError('Pending candidate is not reproducible lexical restoration')
            from reviewforge_v4 import gate_block
            from manuscript_integrity import unique_label_targets
            if not gate_block(self.units[key]['body'],candidate,known_reference_targets=unique_label_targets(original))[0]:raise ValueError('Pending candidate remains structurally invalid')
            from reviewforge import atomic_json
            if record.get('source_sha256')!=digest(original) or record.get('contract_sha256')!=current:raise ValueError('Saved pending review contract changed')
            if record.get('status')=='model_review_passed':continue
            raw_path.write_bytes(candidate.encode('utf-8'))
            record.update(status='review_pending',candidate_sha256=digest(candidate),strict_pending_receipt_sha256=receipt_sha256)
            atomic_json(record_path,record)
            self.pending[key]=candidate
        if continuation_verified is not None:
            from execution_lease import apply_continuation
            apply_continuation(self.run,self.state,continuation_verified)
            if continuation_verified['manifest'].get('selected_repairs'):
                from repair_resume import stage_selected_repair
                for key,binding in continuation_verified['manifest']['selected_repairs'].items():
                    selected=stage_selected_repair(self.run,self.state,key,binding)
                    if selected.get('candidate_text'):self.pending[key]=selected['candidate_text']
        from reviewforge import atomic_json
        atomic_json(self.path,self.state)
    def _carry_negative_reviews(self,mapping):
        from reviewforge import extract_json,atomic_json
        from synthesis_pipeline import validate_review_response,digest
        for request in mapping['requests']:
            if request['purpose'] not in ('scientific_review_return','scientific_review_format_retry_return'):continue
            raw_path=(self.base/request['response_file']).resolve()
            if not raw_path.is_relative_to(self.base) or sha(raw_path)!=request['response_file_sha256']:raise ValueError('Historical review response changed')
            verdict=extract_json(raw_path.read_text(encoding='utf-8'));key=request['unit_id']
            if verdict.get('accept') is not False:raise ValueError('Historical review requires manual diagnosis')
            record_path=self.run/'synthesis_candidates'/(key+'.json');record=read(record_path)
            candidate=record_path.with_suffix('.tex').read_text(encoding='utf-8')
            if digest(candidate)!=mapping['units'][key]['saved_candidate']['candidate_sha256']:raise ValueError('Historical negative review candidate changed')
            try:valid=validate_review_response(verdict,candidate)
            except (ValueError,TypeError):valid=False
            history=record.setdefault('history',[])
            if not any(h.get('historical_response_sha256')==request['response_file_sha256'] for h in history):
                history.append({'accepted':False,'candidate_sha256':digest(candidate),'historical_response_sha256':request['response_file_sha256'],
                                'protocol_valid_after_literal_recovery':bool(valid),'problems':['historical_review_rejected'],'review':verdict})
            prior=set(record.get('open_major_issues',[]));prior.update(i['id'] for i in verdict.get('issues',[]) if isinstance(i,dict) and i.get('severity')=='major' and isinstance(i.get('id'),str))
            record.update(status='needs_revision',open_major_issues=sorted(prior));atomic_json(record_path,record)
            self.state['tasks'][key]['status']='retry'
    def pending_key(self):
        for key in self.pending:
            if self.state['tasks'][key].get('status') not in ('completed','blocked_budget','blocked_protocol','blocked_revision','blocked_no_increment') and read(self.run/'synthesis_candidates'/(key+'.json')).get('status')=='review_pending':
                return key
        return None
    def take_pending(self,key):return self.pending.get(key)
