import hashlib,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from strict_resume import StrictResume,StrictBudgetExhausted,reserve_request
from synthesis_pipeline import digest,units

class StrictRecoveryTests(unittest.TestCase):
    def fixture(self,root,with_math=False):
        ws=root/'workspace';run=ws/'autonomous_runs'/'one';run.mkdir(parents=True)
        tex="\\documentclass{article}\n\\begin{document}\n\\section{Mechanism}\nA grounded argument.\n\\end{document}"
        if with_math:tex=tex.replace(r'\end{document}',r'\begin{equation}a=1,\;b=2\end{equation}'+'\n'+r'\end{document}')
        (ws/'review_en.tex').write_text(tex);(run/'review_en.tex').write_text(tex)
        unit=units(tex)[0];key=unit['id'];stamp=time.time()
        state={'source_name':'review_en.tex','master_source_sha256':digest(tex),'started':stamp-30,'session_started':stamp-30,'deadline':stamp+900,'work_deadline':stamp+600,'calls':42,'requests_attempted':45,'coherence_rounds':1,'consecutive_provider_failures':2,'tasks':{key:{'status':'retry','visits':0}}}
        def write(path,data):path.write_text(json.dumps(data));return {'path':str(path.relative_to(root)),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
        write(run/'autonomous_state.json',state);write(ws/'autonomous_active.json',{'run_directory':str(run.relative_to(ws))})
        log=root/'requests.jsonl';log.write_bytes(b'old journal\n')
        mapping={'source_master_sha256':digest(tex),'original_job_deadline_epoch':stamp+700,'file_hashes':{},'journal_snapshot':{'path':'requests.jsonl','byte_length':len(log.read_bytes()),'prefix_sha256':hashlib.sha256(log.read_bytes()).hexdigest()},'requests':[],'units':{key:{'writer_drafts_returned':2,'scientific_review_returns_including_invalid_protocol':1,'successful_return_calls':3}}}
        m=write(root/'mapping.json',mapping);once=write(root/'once.json',{'deadline_epoch':stamp+800})
        write(root/'policy.json',{'mapping':m,'run_once':once,'pending_reviews':{}})
        return ws,run,state,key
    def pending_fixture(self,root):
        ws,run,old,key=self.fixture(root,with_math=True)
        tex=(run/'review_en.tex').read_text();unit=units(tex)[0];canonical=unit['body'];raw=canonical.replace(r'\;',r'\; ')
        (run/'synthesis_plan.json').write_text(json.dumps({'units':[{'id':key}]}))
        folder=run/'synthesis_candidates';folder.mkdir();(folder/(key+'.tex')).write_bytes(raw.encode('utf-8'))
        record={'status':'needs_revision','source_sha256':digest(tex),'contract_sha256':'contract','candidate_sha256':digest(raw),'history':[],'open_major_issues':[]}
        (folder/(key+'.json')).write_text(json.dumps(record))
        (root/'canonical.tex').write_bytes(canonical.encode('utf-8'))
        receipt={'unit_id':key,'source_sha256':digest(tex),'unit_source_sha256':unit['source_sha256'],'contract_sha256':'contract','raw_candidate_sha256':digest(raw),'canonical_candidate_sha256':digest(canonical)}
        (root/'receipt.json').write_text(json.dumps(receipt))
        def bind(name):return {'path':name,'sha256':hashlib.sha256((root/name).read_bytes()).hexdigest()}
        policy=json.loads((root/'policy.json').read_text());policy['pending_reviews']={key:{'candidate':bind('canonical.tex'),'receipt':bind('receipt.json')}}
        (root/'policy.json').write_text(json.dumps(policy))
        return ws,run,old,key
    def constructor(self,ws,root):
        with patch('synthesis_pipeline.contract_digest',return_value='contract'),patch('synthesis_pipeline.matrix_for_unit',return_value={}),patch('synthesis_pipeline.unit_evidence',return_value={}):
            return StrictResume(ws,root/'policy.json')
    def test_constructor_does_not_resurrect_a_rejected_restored_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ws,run,old,key=self.pending_fixture(root);r=self.constructor(ws,root)
            record_path=run/'synthesis_candidates'/(key+'.json');record=json.loads(record_path.read_text())
            record['status']='needs_revision';record['open_major_issues']=['Genuine-scientific-defect'];record_path.write_text(json.dumps(record))
            before=record_path.read_bytes();r=self.constructor(ws,root)
            self.assertIsNone(r.pending_key());self.assertEqual(record_path.read_bytes(),before)
    def test_constructor_keeps_a_scientific_revocation_when_native_result_dropped_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ws,run,old,key=self.pending_fixture(root);r=self.constructor(ws,root)
            record_path=run/'synthesis_candidates'/(key+'.json');record=json.loads(record_path.read_text())
            record.pop('strict_pending_receipt_sha256');record.update(status='needs_revision',open_major_issues=['External-source-audit'])
            record_path.write_text(json.dumps(record));before=record_path.read_bytes();r=self.constructor(ws,root)
            self.assertIsNone(r.pending_key());self.assertEqual(record_path.read_bytes(),before)
    def test_constructor_can_resume_transport_pending_with_original_caps(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ws,run,old,key=self.pending_fixture(root);r=self.constructor(ws,root)
            r.state.update(active_unit=key,phase='reviewing');reserve_request(r.state,r.path,'reviewer',{'candidate':'saved'})
            r=self.constructor(ws,root)
            self.assertEqual(r.pending_key(),key);self.assertEqual(r.state['tasks'][key]['visits'],2)
            self.assertEqual(len(r.state['strict_resume_budget']['reservations']),1)
    def test_original_clock_counters_and_used_visits_are_carried(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ws,run,old,key=self.fixture(root);r=StrictResume(ws,root/'policy.json')
            for k in ('session_started','work_deadline','calls','requests_attempted','coherence_rounds','consecutive_provider_failures'):self.assertEqual(r.state[k],old[k])
            self.assertLess(r.state['deadline'],old['deadline']);self.assertEqual(r.state['tasks'][key]['visits'],2)
            r.state['active_unit']=key;r.state['phase']='writing'
            with self.assertRaises(StrictBudgetExhausted):reserve_request(r.state,r.path,'writer',{'body':'saved'})
    def test_failed_reserved_review_is_not_refunded_on_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ws,run,old,key=self.fixture(root);r=StrictResume(ws,root/'policy.json');r.state.update(active_unit=key,phase='reviewing')
            for _ in range(3):reserve_request(r.state,r.path,'reviewer',{'candidate':'actual'})
            r=StrictResume(ws,root/'policy.json')
            with self.assertRaises(StrictBudgetExhausted):reserve_request(r.state,r.path,'reviewer',{'candidate':'actual'})
            self.assertEqual(len(r.state['strict_resume_budget']['reservations']),3)
    def test_rewritten_old_journal_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ws,*_=self.fixture(root);(root/'requests.jsonl').write_bytes(b'new journal\n')
            with self.assertRaisesRegex(ValueError,'journal was rewritten'):StrictResume(ws,root/'policy.json')
    def test_policy_cannot_grant_more_time_or_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ws,*_=self.fixture(root);p=root/'policy.json';data=json.loads(p.read_text());data['max_visits']=99;p.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,'override runtime budgets'):StrictResume(ws,p)
    def test_pending_transport_retry_keeps_draft_but_a_negative_result_does_not_repeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=StrictResume.__new__(StrictResume);r.run=Path(tmp);folder=r.run/'synthesis_candidates';folder.mkdir()
            key='unit_001';record=folder/(key+'.json');r.pending={key:'saved original draft'};r.state={'tasks':{key:{'status':'retry','visits':2}}}
            record.write_text(json.dumps({'status':'review_pending'}))
            self.assertEqual(r.pending_key(),key);self.assertEqual(r.take_pending(key),'saved original draft')
            self.assertEqual(r.pending_key(),key) # Transport failure leaves review_pending.
            record.write_text(json.dumps({'status':'needs_revision'}))
            self.assertIsNone(r.pending_key()) # An actual negative result cannot be reviewed again unchanged.
    def test_in_flight_flag_cannot_be_cleared_without_diagnosis(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ws,run,old,key=self.fixture(root);old['tasks'][key]['in_flight']=True
            (run/'autonomous_state.json').write_text(json.dumps(old))
            with self.assertRaisesRegex(ValueError,'explicit saved-boundary'):StrictResume(ws,root/'policy.json')
    def test_preparation_does_not_consume_manuscript_writer_allowance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ws,*_=self.fixture(root);r=StrictResume(ws,root/'policy.json');r.state['phase']='argument_planning'
            reserve_request(r.state,r.path,'writer',{'body':'source'})
            self.assertEqual(r.state['strict_resume_budget']['reservations'],[])
if __name__=='__main__':unittest.main()
