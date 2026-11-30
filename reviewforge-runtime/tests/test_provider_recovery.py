import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from execution_lease import canonical_sha,file_sha

def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')

class DeferredReceiptTests(unittest.TestCase):
    def fixture(self,binding=None):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name);state_path=root/'manuscript/autonomous_runs/one/autonomous_state.json'
        binding='b'*64 if binding is None else binding
        state={'master_source_sha256':'source','phase':'coherence','deadline':50,'work_deadline':40,
               'strict_resume_budget':{'units':{},'reservations':[]},'coherence_rounds':2,
               'coherence_revalidation':{'binding_sha256':'global','round':2},'calls':8,'requests_attempted':10}
        auth={'version':1,'authorization':'explicit_user_continuation','started_epoch':100,
              'work_deadline_epoch':1900,'deadline_epoch':2000,'strict_budget_sha256':canonical_sha(state['strict_resume_budget'])}
        auth_path=root/'delivery_authorization.json';write(auth_path,auth)
        state['active_execution_lease']={'manifest_sha256':file_sha(auth_path),'work_deadline_epoch':1900,'deadline_epoch':2000}
        journal=root/'logs/physical_requests/requests.jsonl';journal.parent.mkdir(parents=True)
        rows=[]
        for number in range(3):
            token={'request_id':'r'+str(number),'binding':binding,'scope':'transport','role':'reviewer','started_epoch':110+number}
            rows.extend([{**token,'status':'STARTED'},{**token,'status':'REFUSED','error_type':'HTTP 429','charge_unknown':False,'usage':{}}])
        raw=b''.join((json.dumps(row)+'\n').encode() for row in rows);journal.write_bytes(raw)
        physical=journal.parent/'transport_attempts'/(binding+'.json');write(physical,{'total':3,'chargeable_or_unknown':0})
        receipt={'version':1,'kind':'DEFERRED_SERVER_429_CONTINUATION','request_binding':binding,'master_source_sha256':'source',
                 'authorization_sha256':file_sha(auth_path),'execution_deadline_epoch':2000,'request_deadline_epoch':1900,
                 'baseline_rate_dispatches':3,'max_additional_dispatches':1,'not_before_epoch':123,
                 'strict_budget_sha256':auth['strict_budget_sha256'],'coherence_round':2,'coherence_revalidation_binding_sha256':'global',
                 'journal':{'path':journal.relative_to(root).as_posix(),'prefix_bytes':len(raw),'prefix_sha256':hashlib.sha256(raw).hexdigest(),'refusal_ids':['r0','r1','r2']},
                 'physical_budget':{'path':physical.relative_to(root).as_posix(),'sha256':file_sha(physical),'baseline_total':3,'baseline_chargeable':0,'max_total':24},
                 'header_evidence':[{'account_slot':6,'status':'temporary_rate_limit','http_status':429,'code':'rate_limit_exceeded',
                    'observed_at_epoch':110,'retry_after':'10','retry_after_seconds':10,'provider_retry_not_before_epoch':120,'retry_basis':'provider_retry_after_seconds'}]}
        receipt_path=root/'retry03/deferred_rate_retry.json';write(receipt_path,receipt)
        retry={'rate_limit_dispatches':3,'deferred_retry':{'receipt_path':str(receipt_path),'grant_binding':file_sha(receipt_path),
                    'not_before_epoch':123,'baseline_rate_dispatches':3,'max_additional_dispatches':1,'used':False}}
        state['provider_wait_attempts']={binding:copy.deepcopy(retry)};write(state_path,state)
        return root,state_path,state,binding,receipt_path,receipt,retry,journal,physical
    def verify(self,fixture,retry=None,deadline=1900):
        from provider_recovery import validate_deferred_retry
        _,path,state,binding,_,_,original,*_=fixture
        return validate_deferred_retry(state,path,binding,original if retry is None else retry,deadline)
    def rebind(self,fixture):
        _,_,_,_,path,receipt,retry,*_=fixture
        write(path,receipt);retry['deferred_retry']['grant_binding']=file_sha(path)
    def test_valid_receipt_is_read_only_and_accepts_smaller_local_request_budget(self):
        f=self.fixture();before=copy.deepcopy(f[2]);snapshot=[p.read_bytes() for p in (f[1],f[4],f[7],f[8])]
        self.assertEqual(self.verify(f,deadline=1500),f[5]);self.assertEqual(f[2],before)
        self.assertEqual(snapshot,[p.read_bytes() for p in (f[1],f[4],f[7],f[8])])
    def test_source_authorization_deadline_budget_and_global_marker_cannot_change(self):
        for change in ('source','authorization','deadline','budget','global','round','count'):
            f=self.fixture();state=f[2]
            if change=='source':state['master_source_sha256']='changed'
            if change=='authorization':state['active_execution_lease']['manifest_sha256']='changed'
            if change=='deadline':state['active_execution_lease']['work_deadline_epoch']=1901
            if change=='budget':state['strict_resume_budget']['reservations'].append({'changed':True})
            if change=='global':state['coherence_revalidation']['binding_sha256']='changed'
            if change=='round':state['coherence_rounds']=3
            if change=='count':f[6]['rate_limit_dispatches']=2
            with self.subTest(change=change),self.assertRaises(ValueError):self.verify(f)
    def test_hash_prefix_open_returned_duplicate_and_physical_tampering_are_rejected(self):
        for change in ('receipt_hash','prefix_hash','open','returned','duplicate','physical'):
            f=self.fixture();receipt=f[5]
            if change=='receipt_hash':f[4].write_bytes(f[4].read_bytes()+b' ')
            elif change=='prefix_hash':f[7].write_bytes(b'X'+f[7].read_bytes()[1:])
            elif change=='physical':write(f[8],{'total':4,'chargeable_or_unknown':0})
            else:
                rows=[json.loads(line) for line in f[7].read_bytes().splitlines()]
                if change=='open':rows.pop()
                if change=='returned':rows[-1]['status']='RETURNED'
                if change=='duplicate':rows.append(rows[-1])
                raw=b''.join((json.dumps(row)+'\n').encode() for row in rows);f[7].write_bytes(raw)
                receipt['journal'].update(prefix_bytes=len(raw),prefix_sha256=hashlib.sha256(raw).hexdigest());self.rebind(f)
            with self.subTest(change=change),self.assertRaises(ValueError):self.verify(f)
    def test_used_grant_allows_monotonic_physical_increment_and_durable_returned_success(self):
        f=self.fixture();retry=f[6];retry['deferred_retry'].update(used=True,used_at_epoch=123)
        retry['success_at_count']=3
        token={'request_id':'new','binding':f[3],'scope':'transport','role':'reviewer','started_epoch':124}
        with f[7].open('a') as stream:
            for row in ({**token,'status':'STARTED'},{**token,'status':'RETURNED','charge_unknown':False,'usage':{'total_tokens':3}}):
                stream.write(json.dumps(row)+'\n')
        write(f[8],{'total':4,'chargeable_or_unknown':1})
        self.assertEqual(self.verify(f),f[5])
        write(f[8],{'total':25,'chargeable_or_unknown':1})
        with self.assertRaises(ValueError):self.verify(f)
    def test_used_success_marker_requires_durable_returned_transport(self):
        f=self.fixture();f[6]['deferred_retry'].update(used=True,used_at_epoch=123);f[6]['success_at_count']=3
        with self.assertRaises(ValueError):self.verify(f)
    def test_outside_receipt_path_and_forged_earlier_header_deadline_are_rejected(self):
        f=self.fixture();f[6]['deferred_retry']['receipt_path']=str(f[0].parent/'outside.json')
        with self.assertRaises(ValueError):self.verify(f)
        f=self.fixture();f[5]['not_before_epoch']=119;self.rebind(f);f[6]['deferred_retry']['not_before_epoch']=119
        with self.assertRaises(ValueError):self.verify(f)
    def test_grant_helper_adds_only_one_due_grant_without_resetting_any_counter(self):
        from provider_recovery import grant_deferred_retry
        f=self.fixture();state=f[2];state['provider_wait_attempts'][f[3]]={'rate_limit_dispatches':3}
        before=copy.deepcopy(state)
        with patch('provider_recovery.time.time',return_value=122),self.assertRaises(ValueError):
            grant_deferred_retry(state,f[1],f[4],file_sha(f[4]),1900)
        self.assertEqual(state,before)
        with patch('provider_recovery.time.time',return_value=123):
            grant_deferred_retry(state,f[1],f[4],file_sha(f[4]),1900)
        expected=copy.deepcopy(before);expected['provider_wait_attempts'][f[3]]['deferred_retry']=f[6]['deferred_retry']
        self.assertEqual(state,expected);self.assertEqual(json.loads(f[1].read_text()),state)

    def successor_fixture(self,binding=None):
        f=self.fixture(binding);root,path,state,binding,old_path,old_receipt,_,journal,physical=f
        old_retry=copy.deepcopy(state['provider_wait_attempts'][binding])
        old_retry['rate_limit_dispatches']=4
        old_retry['deferred_retry'].update(used=True,used_at_epoch=123)
        old_retry['last_rate_limit']={'retry_not_before_epoch':134,'dispatch_count':1,'rate_limit_dispatches':4}
        state['provider_wait_attempts'][binding]=old_retry
        token={'request_id':'r3','binding':binding,'scope':'transport','role':'reviewer','started_epoch':124}
        with journal.open('a') as stream:
            for row in ({**token,'status':'STARTED'},{**token,'status':'REFUSED','error_type':'HTTP 429','charge_unknown':False,'usage':{}}):
                stream.write(json.dumps(row)+'\n')
        write(physical,{'total':4,'chargeable_or_unknown':0})
        auth={'version':1,'authorization':'explicit_user_continuation','started_epoch':2001,
              'work_deadline_epoch':3801,'deadline_epoch':3901,'strict_budget_sha256':canonical_sha(state['strict_resume_budget'])}
        auth_path=root/'next_authorization.json';write(auth_path,auth)
        state['active_execution_lease']={'manifest_sha256':file_sha(auth_path),'work_deadline_epoch':3801,'deadline_epoch':3901}
        receipt=copy.deepcopy(old_receipt);raw=journal.read_bytes()
        snapshot={k:copy.deepcopy(v) for k,v in old_retry.items() if k!='deferred_retry_history'}
        receipt.update(authorization_sha256=file_sha(auth_path),execution_deadline_epoch=3901,request_deadline_epoch=3801,
             baseline_rate_dispatches=4,not_before_epoch=137,
             predecessor={'retry_state_sha256':canonical_sha(snapshot),'receipt_sha256':old_retry['deferred_retry']['grant_binding'],
                          'history_length':0,'history_sha256':canonical_sha([])})
        receipt['journal'].update(prefix_bytes=len(raw),prefix_sha256=hashlib.sha256(raw).hexdigest(),refusal_ids=['r0','r1','r2','r3'])
        receipt['physical_budget'].update(sha256=file_sha(physical),baseline_total=4)
        receipt['header_evidence'][0].update(observed_at_epoch=124,provider_retry_not_before_epoch=134)
        receipt_path=root/'next/deferred_rate_retry.json';write(receipt_path,receipt);write(path,state)
        return root,path,state,binding,receipt_path,receipt,old_retry,journal,physical
    def test_successor_preparation_is_pure_and_archives_exact_consumed_predecessor(self):
        from provider_recovery import prepare_deferred_retry,validate_deferred_retry
        f=self.successor_fixture();before=copy.deepcopy(f[2]);raw=f[1].read_bytes()
        proposed=prepare_deferred_retry(f[2],f[1],f[4],file_sha(f[4]),3801)
        self.assertEqual(f[2],before);self.assertEqual(f[1].read_bytes(),raw)
        self.assertEqual(proposed['rate_limit_dispatches'],4);self.assertEqual(proposed['last_rate_limit'],f[6]['last_rate_limit'])
        snapshot={k:v for k,v in f[6].items() if k!='deferred_retry_history'}
        self.assertEqual(proposed['deferred_retry_history'],[{'snapshot':snapshot,'snapshot_sha256':canonical_sha(snapshot),'receipt_sha256':snapshot['deferred_retry']['grant_binding']}])
        self.assertFalse(proposed['deferred_retry']['used']);self.assertEqual(proposed['deferred_retry']['baseline_rate_dispatches'],4)
        self.assertEqual(validate_deferred_retry(f[2],f[1],f[3],proposed,3801),f[5])
    def test_successor_grant_only_appends_history_and_replaces_consumed_grant(self):
        from provider_recovery import grant_deferred_retry
        f=self.successor_fixture();before=copy.deepcopy(f[2])
        with patch('provider_recovery.time.time',return_value=2100):
            grant_deferred_retry(f[2],f[1],f[4],file_sha(f[4]),3801)
        current=f[2]['provider_wait_attempts'][f[3]]
        self.assertEqual(current['rate_limit_dispatches'],4);self.assertEqual(current['last_rate_limit'],f[6]['last_rate_limit'])
        before['provider_wait_attempts'][f[3]]=copy.deepcopy(current)
        self.assertEqual(f[2],before);self.assertEqual(json.loads(f[1].read_text()),f[2])
    def test_successor_cannot_replace_active_grant_or_change_predecessor_and_history(self):
        from provider_recovery import prepare_deferred_retry,validate_deferred_retry
        for change in ('unused','snapshot','receipt','missing','same_auth','same_baseline','history'):
            f=self.successor_fixture();receipt=f[5];retry=f[2]['provider_wait_attempts'][f[3]]
            if change=='unused':retry['deferred_retry']['used']=False
            if change=='snapshot':retry['last_rate_limit']['rate_limit_dispatches']=99
            if change=='receipt':receipt['predecessor']['receipt_sha256']='x'
            if change=='missing':receipt.pop('predecessor')
            if change=='same_auth':
                old=json.loads(Path(retry['deferred_retry']['receipt_path']).read_text())
                receipt['authorization_sha256']=old['authorization_sha256']
                f[2]['active_execution_lease'].update(manifest_sha256=old['authorization_sha256'],work_deadline_epoch=old['request_deadline_epoch'],deadline_epoch=old['execution_deadline_epoch'])
                receipt.update(request_deadline_epoch=old['request_deadline_epoch'],execution_deadline_epoch=old['execution_deadline_epoch'])
            if change=='same_baseline':receipt['baseline_rate_dispatches']=3
            if change=='history':retry['deferred_retry_history']=[{'changed':True}]
            write(f[4],receipt)
            with self.subTest(change=change),self.assertRaises(ValueError):
                prepare_deferred_retry(f[2],f[1],f[4],file_sha(f[4]),receipt['request_deadline_epoch'])
        f=self.successor_fixture();proposed=prepare_deferred_retry(f[2],f[1],f[4],file_sha(f[4]),3801)
        proposed['deferred_retry_history'][0]['snapshot']['deferred_retry']['used_at_epoch']=124
        with self.assertRaises(ValueError):validate_deferred_retry(f[2],f[1],f[3],proposed,3801)
    def test_successor_baseline_must_have_exact_closed_refusals_and_stay_below_physical_cap(self):
        from provider_recovery import prepare_deferred_retry
        for change in ('count','open','unknown','physical','limit'):
            f=self.successor_fixture();retry=f[2]['provider_wait_attempts'][f[3]];receipt=f[5]
            if change=='count':retry['rate_limit_dispatches']=3
            elif change=='physical':write(f[8],{'total':4,'chargeable_or_unknown':1});receipt['physical_budget']['sha256']=file_sha(f[8])
            elif change=='limit':receipt['baseline_rate_dispatches']=24
            else:
                rows=[json.loads(line) for line in f[7].read_bytes().splitlines()]
                if change=='open':rows.pop()
                if change=='unknown':rows[-1].update(status='FAILED',error_type='TimeoutError',charge_unknown=True)
                raw=b''.join((json.dumps(row)+'\n').encode() for row in rows);f[7].write_bytes(raw)
                receipt['journal'].update(prefix_bytes=len(raw),prefix_sha256=hashlib.sha256(raw).hexdigest())
            write(f[4],receipt)
            with self.subTest(change=change),self.assertRaises(ValueError):
                prepare_deferred_retry(f[2],f[1],f[4],file_sha(f[4]),3801)

    def physical_mode_fixture(self,binding=None):
        from provider_recovery import prepare_deferred_retry
        f=self.successor_fixture(binding);root,path,state,binding,previous_path,previous,_,journal,physical=f
        current=prepare_deferred_retry(state,path,previous_path,file_sha(previous_path),3801)
        current['deferred_retry'].update(used=True,used_at_epoch=2100)
        current['rate_limit_dispatches']=5
        current['last_rate_limit']={'rate_limit_dispatches':5,'dispatch_count':1,'retry_not_before_epoch':2111}
        state['provider_wait_attempts'][binding]=current
        token={'request_id':'r4','binding':binding,'scope':'transport','role':'reviewer','started_epoch':2101}
        with journal.open('a') as stream:
            for row in ({**token,'status':'STARTED'},{**token,'status':'REFUSED','error_type':'HTTP 429','charge_unknown':False,'usage':{}}):
                stream.write(json.dumps(row)+'\n')
        write(physical,{'total':5,'chargeable_or_unknown':0});raw=journal.read_bytes()
        snapshot={k:copy.deepcopy(v) for k,v in current.items() if k!='deferred_retry_history'}
        history=current['deferred_retry_history']
        receipt=copy.deepcopy(previous)
        receipt.update(continuation_mode='original_physical_budget',baseline_rate_dispatches=5,max_additional_dispatches=19,not_before_epoch=2114,
            predecessor={'retry_state_sha256':canonical_sha(snapshot),'receipt_sha256':current['deferred_retry']['grant_binding'],
                         'history_length':len(history),'history_sha256':canonical_sha(history)})
        receipt['journal'].update(prefix_bytes=len(raw),prefix_sha256=hashlib.sha256(raw).hexdigest(),refusal_ids=['r0','r1','r2','r3','r4'])
        receipt['physical_budget'].update(sha256=file_sha(physical),baseline_total=5)
        receipt['header_evidence'][0].update(observed_at_epoch=2101,provider_retry_not_before_epoch=2111)
        receipt_path=root/'rate_wait/rate_wait_policy.json';write(receipt_path,receipt);write(path,state)
        return root,path,state,binding,receipt_path,receipt,current,journal,physical
    def test_physical_mode_accepts_same_auth_only_with_original_remaining_budget_and_exact_history(self):
        from provider_recovery import prepare_deferred_retry,validate_deferred_retry
        f=self.physical_mode_fixture();before=copy.deepcopy(f[2])
        proposed=prepare_deferred_retry(f[2],f[1],f[4],file_sha(f[4]),3801)
        self.assertEqual(f[2],before);self.assertEqual(len(proposed['deferred_retry_history']),2)
        self.assertEqual(proposed['deferred_retry']['continuation_mode'],'original_physical_budget')
        self.assertEqual(proposed['deferred_retry']['max_additional_dispatches'],19)
        self.assertEqual(validate_deferred_retry(f[2],f[1],f[3],proposed,3801),f[5])
        f[5]['max_additional_dispatches']=20;write(f[4],f[5])
        with self.assertRaises(ValueError):prepare_deferred_retry(f[2],f[1],f[4],file_sha(f[4]),3801)
    def test_physical_mode_revalidates_actual_total_and_charge_cap_before_dispatch(self):
        from provider_recovery import prepare_deferred_retry,validate_deferred_retry
        from efficient_payload import InputBudgetExceeded
        f=self.physical_mode_fixture();proposed=prepare_deferred_retry(f[2],f[1],f[4],file_sha(f[4]),3801)
        proposed['deferred_retry'].update(used=True,used_at_epoch=2114)
        for number in range(5,24):
            token={'request_id':'r'+str(number),'binding':f[3],'scope':'transport','role':'reviewer','started_epoch':2115+number}
            with f[7].open('a') as stream:
                for row in ({**token,'status':'STARTED'},{**token,'status':'REFUSED','error_type':'HTTP 429','charge_unknown':False,'usage':{}}):
                    stream.write(json.dumps(row)+'\n')
        write(f[8],{'total':24,'chargeable_or_unknown':0});proposed['rate_limit_dispatches']=24
        validate_deferred_retry(f[2],f[1],f[3],proposed,3801)
        with self.assertRaises(InputBudgetExceeded):validate_deferred_retry(f[2],f[1],f[3],proposed,3801,for_dispatch=True)

    def test_checkpoint_mode_uses_one_physical_ledger_for_format_feedback_then_restores_api(self):
        from provider_recovery import prepare_deferred_retry
        from autonomous_review import checkpoint_call
        from evidence_transport import encode_context_payload
        from synthesis_pipeline import digest
        from request_accounting import TransportTracker
        payload={'units':[]}
        binding=digest(json.dumps(['review',encode_context_payload(payload),'reviewer'],ensure_ascii=False,separators=(',',':')))
        f=self.physical_mode_fixture(binding);state=f[2]
        state['provider_wait_attempts'][binding]=prepare_deferred_retry(state,f[1],f[4],file_sha(f[4]),3801)
        observations=[]
        class API:
            max_tokens=4000
            def refresh_allowance_metadata(self,**kwargs):pass
            def chat(self,system,user,role='writer'):
                wire=digest(json.dumps([system,user,role],ensure_ascii=False,separators=(',',':')))
                override=getattr(self,'transport_request_binding',None);observations.append((wire,override))
                tracker=TransportTracker(f[7].parent,override or wire,role,len(user))
                token=tracker.reserve('fixture:free',6,'primary');tracker.finish(token,'RETURNED',{'total_tokens':2})
                return '{"accept":false}'
        api=API()
        with patch('provider_wait.time.time',return_value=2114):
            checkpoint_call(api,state,f[1],'review',payload,'reviewer')
            self.assertFalse(hasattr(api,'transport_request_binding'))
            checkpoint_call(api,state,f[1],'review',{'units':[],'format_retry':{'error':'malformed'}},'reviewer')
            self.assertFalse(hasattr(api,'transport_request_binding'))
            state['phase']='delivery'
            checkpoint_call(api,state,f[1],'translation',{'translation_request':'different source'},'writer')
        self.assertEqual(observations[0][1],binding);self.assertEqual(observations[1][1],binding)
        self.assertNotEqual(observations[0][0],observations[1][0]);self.assertIsNone(observations[2][1])
        self.assertEqual(json.loads(f[8].read_text())['total'],7)
        self.assertEqual(state['provider_wait_attempts'][binding]['rate_limit_dispatches'],5)

    def checkpoint_fixture(self):
        from synthesis_pipeline import digest
        from evidence_transport import encode_context_payload
        payload={'units':[]}
        binding=digest(json.dumps(['review',encode_context_payload(payload),'reviewer'],ensure_ascii=False,separators=(',',':')))
        return self.fixture(binding),payload
    def test_checkpoint_rejects_receipt_before_allowance_metadata_or_model_traffic(self):
        from autonomous_review import checkpoint_call
        f,payload=self.checkpoint_fixture();f[4].write_bytes(f[4].read_bytes()+b' ')
        class API:
            max_tokens=4000
            def refresh_allowance_metadata(self,**kwargs):raise AssertionError('No metadata before validation')
            def chat(self,*args,**kwargs):raise AssertionError('No model before validation')
        with patch('provider_wait.time.time',return_value=110),self.assertRaises(ValueError):
            checkpoint_call(API(),f[2],f[1],'review',payload,'reviewer')
    def test_checkpoint_waits_before_metadata_and_preserves_counts_and_deadlines(self):
        from autonomous_review import checkpoint_call
        f,payload=self.checkpoint_fixture();now=[110.0];events=[]
        class API:
            max_tokens=4000
            def refresh_allowance_metadata(self,**kwargs):events.append(('metadata',now[0]))
            def chat(self,*args,**kwargs):events.append(('model',now[0]));return '{"accept":false}'
        with patch('provider_wait.time.time',side_effect=lambda:now[0]),patch('provider_wait.time.sleep',side_effect=lambda delay:now.__setitem__(0,now[0]+delay)):
            self.assertEqual(checkpoint_call(API(),f[2],f[1],'review',payload,'reviewer'),'{"accept":false}')
        self.assertEqual(events,[('metadata',123),('model',123)])
        self.assertEqual(f[2]['calls'],9);self.assertEqual(f[2]['requests_attempted'],11)
        self.assertEqual(f[2]['provider_wait_attempts'][f[3]]['rate_limit_dispatches'],3)
        self.assertEqual(f[2]['active_execution_lease']['deadline_epoch'],2000)

if __name__=='__main__':unittest.main()
