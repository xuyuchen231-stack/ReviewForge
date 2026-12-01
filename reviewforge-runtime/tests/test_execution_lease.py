import copy,hashlib,json,tempfile,time,unittest
from pathlib import Path
from execution_lease import verify_continuation,apply_continuation,effective_deadline,canonical_sha,file_sha
from strict_resume import StrictResume,remaining_model_calls
from synthesis_pipeline import digest,units

def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(json.dumps(value,sort_keys=True).encode())
    return {'path':str(path),'sha256':file_sha(path)}

class ExecutionLeaseTests(unittest.TestCase):
    def fixture(self,base):
        now=time.time();ws=base/'workspace';run=ws/'autonomous_runs/one';run.mkdir(parents=True)
        tex=''.join('\\section{Topic '+str(i)+'}\nGrounded argument '+str(i)+'.\n' for i in range(1,9))
        (ws/'review_en.tex').write_bytes(tex.encode());(run/'review_en.tex').write_bytes(tex.encode());inventory=units(tex);pending=inventory[-1]['id']
        state={'deadline':now-5,'work_deadline':now-100,'session_started':now-1000,'started':now-1000,'source_name':'review_en.tex','master_source_sha256':digest(tex),'calls':20,'requests_attempted':22,'coherence_rounds':0,'tasks':{},'strict_resume_budget':{'policy_sha256':'pending','units':{},'reservations':[]}}
        accepted={}
        for item in inventory:
            key=item['id'];passed=key!=pending;state['tasks'][key]={'status':'completed' if passed else 'retry','visits':1 if passed else 2,'in_flight':False}
            state['strict_resume_budget']['units'][key]={'writer':1 if passed else 0,'reviewer':1 if passed else 0}
            if passed:
                text=run/'synthesis_candidates/accepted'/(key+'.tex');text.parent.mkdir(parents=True,exist_ok=True);text.write_bytes(item['body'].encode())
                record=text.with_suffix('.json');write(record,{'status':'model_review_passed','source_sha256':digest(tex),'candidate_sha256':file_sha(text)})
                accepted[key]={'tex_sha256':file_sha(text),'review_json_sha256':file_sha(record),'status':'model_review_passed','contract_sha256':'fixture'}
        timestamp=now-300
        rows=[{'unit_id':pending,'role':'writer','reserved_epoch':timestamp-.01,'sequence':1},{'unit_id':pending,'role':'writer','reserved_epoch':timestamp+.99,'sequence':2}]
        state['strict_resume_budget']['reservations']=rows
        events=[{'request_id':'L1','binding':'B1','scope':'logical','status':'STARTED','role':'writer','started_epoch':timestamp},
                {'request_id':'T1','binding':'B1','scope':'transport','status':'STARTED','role':'writer','started_epoch':timestamp+.001},
                {'request_id':'T1','binding':'B1','scope':'transport','status':'FAILED','role':'writer','error_type':'TimeoutError','charge_unknown':True},
                {'request_id':'L1','binding':'B1','scope':'logical','status':'FAILED','role':'writer','error_type':'ConnectionError','charge_unknown':True},
                {'request_id':'L2','binding':'B2','scope':'logical','status':'STARTED','role':'writer','started_epoch':timestamp+1},
                {'request_id':'L2','binding':'B2','scope':'logical','status':'FAILED','role':'writer','error_type':'ConnectionError','charge_unknown':True}]
        lines=[json.dumps(row).encode()+b'\n' for row in events];raw=b''.join(lines);journal=base/'requests.jsonl';journal.write_bytes(raw)
        claim=base/'run_once.json';claim_binding=write(claim,{'deadline_epoch':state['deadline']})
        mapping={'source_master_sha256':digest(tex),'original_job_deadline_epoch':state['deadline'],'file_hashes':{},'journal_snapshot':{'path':str(journal),'byte_length':len(raw),'prefix_sha256':hashlib.sha256(raw).hexdigest()},'requests':[],'units':{key:{'writer_drafts_returned':row['writer'],'scientific_review_returns_including_invalid_protocol':row['reviewer'],'successful_return_calls':row['writer']+row['reviewer']} for key,row in state['strict_resume_budget']['units'].items()}}
        mapping_binding=write(base/'mapping.json',mapping);policy=base/'policy.json';write(policy,{'mapping':mapping_binding,'run_once':claim_binding,'pending_reviews':{}})
        state['strict_resume_budget']['policy_sha256']=file_sha(policy);write(run/'autonomous_state.json',state);write(ws/'autonomous_active.json',{'run_directory':str(run.relative_to(ws))});parent_binding=write(base/'parent.json',state)
        start=len(b''.join(lines[:4]));stop=len(raw);proof={'sequence':2,'unit_id':pending,'role':'writer','raw_reservation':rows[1],'raw_reservation_sha256':canonical_sha(rows[1]),'logical_request_id':'L2','binding':'B2','byte_start':start,'byte_end':stop,'start_line':5,'finish_line':6,'exact_interval_sha256':hashlib.sha256(raw[start:stop]).hexdigest(),'transport_start_count':0}
        audit={'state_sha256':file_sha(run/'autonomous_state.json'),'source_master_sha256':digest(tex),'original_claim_path':str(claim),'original_claim_sha256':file_sha(claim),'journal_path':str(journal),'journal_byte_length':len(raw),'journal_full_sha256':hashlib.sha256(raw).hexdigest(),'preserve_accepted_units':accepted,'dispatch_interval_observations':[proof],'same_visit_admission_candidates':[{'unit_id':pending,'visit':2,'stage':'writing','proof_sequence':2,'binding':'B2'}]}
        audit_binding=write(base/'audit.json',audit)
        auth={'version':1,'authorization':'explicit_user_continuation','started_epoch':now-1,'work_deadline_epoch':now+100,'deadline_epoch':now+200,'admission_audit':audit_binding,'parent_state':parent_binding,'parent_policy_sha256':file_sha(policy),'strict_budget_sha256':canonical_sha(state['strict_resume_budget']),'selected_repairs':{}}
        auth_path=base/'auth.json';write(auth_path,auth)
        return ws,run,state,pending,policy,auth_path,audit,auth
    def test_expired_run_without_a_separate_lease_stays_expired(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws,run,state,key,policy,*_=self.fixture(Path(tmp));before=(run/'autonomous_state.json').read_bytes()
            with self.assertRaises(TimeoutError):StrictResume(ws,policy)
            self.assertEqual((run/'autonomous_state.json').read_bytes(),before)
    def test_new_window_preserves_old_clock_budget_visits_and_seven_accepted_units(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);ws,run,state,key,policy,auth_path,audit,auth=self.fixture(base);old=copy.deepcopy(state)
            r=StrictResume(ws,policy,continuation=auth_path)
            for field in ('deadline','work_deadline','session_started','started','calls','requests_attempted'):self.assertEqual(r.state[field],old[field])
            self.assertEqual(r.state['strict_resume_budget']['reservations'],old['strict_resume_budget']['reservations'])
            self.assertEqual(r.state['tasks'][key]['visits'],2);self.assertEqual(remaining_model_calls(r.state,key,'writer'),1)
            self.assertEqual(effective_deadline(r.state),auth['deadline_epoch']);self.assertEqual(effective_deadline(r.state,work=True),auth['work_deadline_epoch'])
            for accepted,binding in audit['preserve_accepted_units'].items():
                p=run/'synthesis_candidates/accepted'/(accepted+'.json');self.assertEqual(file_sha(p),binding['review_json_sha256']);self.assertEqual(file_sha(p.with_suffix('.tex')),binding['tex_sha256'])
    def test_tampered_historical_prefix_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);ws,run,state,key,policy,auth_path,*_=self.fixture(base);p=base/'requests.jsonl';p.write_bytes(b'X'+p.read_bytes()[1:])
            with self.assertRaisesRegex(ValueError,'journal prefix'):verify_continuation(ws,run,state,auth_path)
    def test_tampered_parent_budget_row_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);ws,run,state,key,policy,auth_path,*_=self.fixture(base);state['strict_resume_budget']['reservations'][0]['role']='reviewer';write(run/'autonomous_state.json',state)
            with self.assertRaisesRegex(ValueError,'audited parent|reservations'):verify_continuation(ws,run,state,auth_path)
    def test_real_timeout_cannot_be_relabelled_as_zero_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);ws,run,state,key,policy,auth_path,audit,auth=self.fixture(base);raw=(base/'requests.jsonl').read_bytes();stop=raw.index(b'"L2"') # Use line-aligned first four events.
            lines=raw.splitlines(keepends=True);part=b''.join(lines[:4]);row=state['strict_resume_budget']['reservations'][0]
            audit['dispatch_interval_observations']=[{'sequence':1,'unit_id':key,'role':'writer','raw_reservation':row,'raw_reservation_sha256':canonical_sha(row),'logical_request_id':'L1','binding':'B1','byte_start':0,'byte_end':len(part),'start_line':1,'finish_line':4,'exact_interval_sha256':hashlib.sha256(part).hexdigest(),'transport_start_count':0}]
            auth['admission_audit']=write(base/'audit.json',audit);write(auth_path,auth)
            with self.assertRaisesRegex(ValueError,'real transport dispatch'):verify_continuation(ws,run,state,auth_path)
    def test_same_lease_resume_cannot_reopen_a_blocked_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws,run,state,key,policy,auth_path,*_=self.fixture(Path(tmp));r=StrictResume(ws,policy,continuation=auth_path)
            r.state['tasks'][key].update(status='blocked_scientific');r.state['tasks'][key].pop('cooldown_stage_cursor',None);write(run/'autonomous_state.json',r.state)
            r=StrictResume(ws,policy,continuation=auth_path)
            self.assertEqual(r.state['tasks'][key]['status'],'blocked_scientific');self.assertNotIn('cooldown_stage_cursor',r.state['tasks'][key])
    def test_consumed_same_visit_admission_is_not_recreated_after_a_negative_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws,run,state,key,policy,auth_path,*_=self.fixture(Path(tmp));r=StrictResume(ws,policy,continuation=auth_path)
            r.state['tasks'][key].pop('cooldown_stage_cursor');r.state['tasks'][key].update(status='retry',last_result='needs_revision')
            write(run/'autonomous_state.json',r.state);r=StrictResume(ws,policy,continuation=auth_path)
            self.assertNotIn('cooldown_stage_cursor',r.state['tasks'][key]);self.assertEqual(len(r.state['continuation_stage_admissions']),1)
    def test_lease_cannot_extend_past_four_hours(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws,run,state,key,policy,auth_path,audit,auth=self.fixture(Path(tmp));auth['deadline_epoch']=auth['started_epoch']+14401;write(auth_path,auth)
            with self.assertRaisesRegex(ValueError,'four hours'):verify_continuation(ws,run,state,auth_path)
    def test_existing_lease_can_admit_proven_revocation_without_approving_it(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            ws,run,state,pending,policy,auth_path,audit,auth=self.fixture(Path(tmp))
            current=StrictResume(ws,policy,continuation=auth_path).state
            budget_before=copy.deepcopy(current['strict_resume_budget'])
            key=next(iter(audit['preserve_accepted_units']))
            record=run/'synthesis_candidates/accepted'/(key+'.json')
            data=json.loads(record.read_text());data['status']='needs_revision';write(record,data)
            current['tasks'][key]['status']='retry';write(run/'autonomous_state.json',current)
            checker=SimpleNamespace(validate_delta_admission=lambda actual_run,actual_key,binding: actual_run==run and actual_key==key and binding==audit['preserve_accepted_units'][key])
            with patch.dict('sys.modules',{'scoped_coherence_delta':checker}):
                try:verified=verify_continuation(ws,run,current,auth_path)
                except ValueError:self.fail('Proven native revocation is still denied')
            self.assertIn(key,verified['accepted'])
            self.assertEqual(current['tasks'][key]['status'],'retry')
            self.assertEqual(json.loads(record.read_text())['status'],'needs_revision')
            self.assertEqual(current['strict_resume_budget'],budget_before)

    def test_unproven_revocation_cannot_use_continuation_admission(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            ws,run,state,pending,policy,auth_path,audit,auth=self.fixture(Path(tmp))
            current=StrictResume(ws,policy,continuation=auth_path).state
            budget_before=copy.deepcopy(current['strict_resume_budget'])
            key=next(iter(audit['preserve_accepted_units']))
            record=run/'synthesis_candidates/accepted'/(key+'.json');write(record,{'status':'needs_revision'})
            current['tasks'][key]['status']='retry';write(run/'autonomous_state.json',current)
            with patch.dict('sys.modules',{'scoped_coherence_delta':SimpleNamespace(validate_delta_admission=lambda *args:False)}):
                with self.assertRaisesRegex(ValueError,'previously accepted'):verify_continuation(ws,run,current,auth_path)

    def test_initial_admission_cannot_delegate_an_edited_preserved_record(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            ws,run,state,pending,policy,auth_path,audit,auth=self.fixture(Path(tmp))
            key=next(iter(audit['preserve_accepted_units']))
            record=run/'synthesis_candidates/accepted'/(key+'.json');write(record,{'status':'needs_revision'})
            with patch.dict('sys.modules',{'scoped_coherence_delta':SimpleNamespace(validate_delta_admission=lambda *args:True)}):
                with self.assertRaisesRegex(ValueError,'previously accepted'):verify_continuation(ws,run,state,auth_path)

    def test_explicit_until_complete_lease_preserves_old_clocks_and_budgets(self):
        import math
        with tempfile.TemporaryDirectory() as tmp:
            ws,run,state,key,policy,auth_path,audit,auth=self.fixture(Path(tmp))
            auth.update(version=2,window_mode='until_complete',explicit_user_no_time_limit=True,
                        deadline_epoch=None,work_deadline_epoch=None)
            write(auth_path,auth);old=copy.deepcopy(state)
            try:recovery=StrictResume(ws,policy,continuation=auth_path)
            except ValueError:self.fail('Explicit user removal of time limit was rejected')
            self.assertTrue(math.isinf(effective_deadline(recovery.state)))
            self.assertTrue(math.isinf(effective_deadline(recovery.state,work=True)))
            for name in ('deadline','work_deadline','session_started','started','calls','requests_attempted'):
                self.assertEqual(recovery.state[name],old[name])
            self.assertEqual(recovery.state['strict_resume_budget']['units'],old['strict_resume_budget']['units'])
            self.assertEqual(recovery.state['strict_resume_budget']['reservations'],old['strict_resume_budget']['reservations'])
            self.assertIsNone(recovery.state['active_execution_lease']['deadline_epoch'])

    def test_unbounded_lease_requires_explicit_user_no_time_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws,run,state,key,policy,auth_path,audit,auth=self.fixture(Path(tmp))
            auth.update(version=2,window_mode='until_complete',deadline_epoch=None,work_deadline_epoch=None)
            write(auth_path,auth)
            with self.assertRaises(ValueError):verify_continuation(ws,run,state,auth_path)

    def test_until_complete_does_not_accept_mixed_finite_deadlines(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws,run,state,key,policy,auth_path,audit,auth=self.fixture(Path(tmp))
            auth.update(version=2,window_mode='until_complete',explicit_user_no_time_limit=True)
            write(auth_path,auth)
            with self.assertRaises(ValueError):verify_continuation(ws,run,state,auth_path)

if __name__=='__main__':unittest.main()
