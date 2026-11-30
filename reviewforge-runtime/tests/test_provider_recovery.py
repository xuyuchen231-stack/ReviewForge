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
