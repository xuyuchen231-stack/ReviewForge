import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from reviewforge import CompatibleAPI
from request_accounting import TransportTracker
from autonomous_review import checkpoint_call
from provider_errors import ProviderCooldown,ProviderRetryLimit

class JournaledWaitTests(unittest.TestCase):
    def invoke(self,*args,**kwargs):
        try:return checkpoint_call(*args,**kwargs)
        except (OverflowError,TypeError) as exc:self.fail('Missing safe journaled/unbounded checkpoint support: '+type(exc).__name__)
    def fixture(self,root,refusals):
        current=[1000.0]
        class API(CompatibleAPI):
            def __init__(self):
                self.max_tokens=4000;self.model=self.reviewer_model=self.fallback_model='deepseek-v4.1-flash:free'
                self.base='https://tokenharbor.ai/api/v1';self.providers=[]
                self.transport_retry_cap=24;self.transport_retry_root=root/'requests';self.sends=0
            def refresh_allowance_metadata(self,**kwargs):return []
            def transport_admission(self):return None
            def allowed_rate_retry_ready(self):return False
            def chat(self,system,user,role='writer'):
                self.sends+=1;tracker=self.transport_tracker
                token=tracker.reserve(self.model,1,'primary')
                if self.sends<=refusals:
                    tracker.finish(token,'REFUSED',{},http_status=429)
                    raise ProviderCooldown(current[0]+1,dispatch_count=1,category='account',subtype='rate_limit')
                tracker.finish(token,'RETURNED',{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2})
                return 'complete actual fixture'
        state={'phase':'delivery','deadline':800,'calls':70,'requests_attempted':88,
               'active_execution_lease':{'window_mode':'until_complete','deadline_epoch':None,'work_deadline_epoch':None},
               'strict_resume_budget':{'units':{},'reservations':[]},'tasks':{}}
        return current,API(),state
    def test_journaled_original_cap_waits_beyond_three_without_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);clock,api,state=self.fixture(root,5)
            with patch('provider_wait.time.time',side_effect=lambda:clock[0]),patch('provider_wait.time.sleep',side_effect=lambda n:clock.__setitem__(0,clock[0]+n)):
                result=self.invoke(api,state,root/'state.json','translation',{'translation_request':'exact text'},'writer')
            self.assertEqual(result,'complete actual fixture');self.assertEqual(api.sends,6)
            self.assertEqual(state['calls'],71);self.assertEqual(state['requests_attempted'],94)
            self.assertEqual(next(iter(state['provider_wait_attempts'].values()))['rate_limit_dispatches'],5)
            self.assertEqual(state['strict_resume_budget']['reservations'],[])
            self.assertFalse(hasattr(api,'transport_request_binding'));self.assertFalse(hasattr(api,'transport_tracker'))
            ledgers=list((api.transport_retry_root/'transport_attempts').glob('*.json'))
            self.assertEqual(len(ledgers),1);self.assertEqual(json.loads(ledgers[0].read_text()),{'total':6,'chargeable_or_unknown':1})
    def test_original_physical_24_cap_stops_without_twenty_fifth_send(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);clock,api,state=self.fixture(root,100)
            with patch('provider_wait.time.time',side_effect=lambda:clock[0]),patch('provider_wait.time.sleep',side_effect=lambda n:clock.__setitem__(0,clock[0]+n)):
                with self.assertRaises(ProviderRetryLimit) as caught:self.invoke(api,state,root/'state.json','work',{},'reviewer')
            self.assertEqual(api.sends,24);self.assertEqual(caught.exception.limit,24)
            self.assertEqual(state['calls'],70);self.assertEqual(state['requests_attempted'],112)
            self.assertEqual(next(iter(state['provider_wait_attempts'].values()))['rate_limit_dispatches'],24)
            self.assertEqual(json.loads(next((api.transport_retry_root/'transport_attempts').glob('*.json')).read_text()),{'total':24,'chargeable_or_unknown':0})
    def test_reused_reservation_requires_explicit_native_proof(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);clock,api,state=self.fixture(root,0)
            with self.assertRaises(ValueError):self.invoke(api,state,root/'state.json','work',{},'reviewer',existing_reservation_sequence=26)
            self.assertEqual(api.sends,0)

    def test_reused_row_is_not_refunded_by_later_zero_http_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);clock,api,state=self.fixture(root,0)
            row={'unit_id':'unit_011','role':'reviewer','reserved_epoch':800,'sequence':26}
            state.update(phase='reviewing',active_unit='unit_011')
            state['strict_resume_budget']={'units':{'unit_011':{'writer':0,'reviewer':1}},'reservations':[dict(row)]}
            api.transport_admission=lambda:(_ for _ in ()).throw(ProviderCooldown(1100,dispatch_count=0,category='quota'))
            with patch('provider_wait.time.time',side_effect=lambda:clock[0]),patch('scoped_coherence_delta.validate_checkpoint_reservation_reuse',return_value=True):
                with self.assertRaises(ProviderCooldown):self.invoke(api,state,root/'state.json','work',{'candidate':'exact'},'reviewer',existing_reservation_sequence=26,existing_reservation_proof={'fixture':True})
            self.assertEqual(state['strict_resume_budget']['reservations'],[row]);self.assertEqual(api.sends,0)

    def test_prior_real_rate_refusal_cannot_be_relabelled_zero_http(self):
        from strict_resume import used_model_calls
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);clock,api,state=self.fixture(root,1)
            state.update(phase='reviewing',active_unit='unit_011')
            state['strict_resume_budget']={'units':{'unit_011':{'writer':0,'reviewer':1}},'reservations':[]}
            admissions=[]
            def admit():
                admissions.append(1)
                if len(admissions)>1:raise ProviderCooldown(1100,dispatch_count=0,category='quota')
            api.transport_admission=admit
            with patch('provider_wait.time.time',side_effect=lambda:clock[0]),patch('provider_wait.time.sleep',side_effect=lambda n:clock.__setitem__(0,clock[0]+n)):
                with self.assertRaises(ProviderCooldown):self.invoke(api,state,root/'state.json','work',{'candidate':'exact'},'reviewer')
            self.assertEqual(api.sends,1);self.assertEqual(used_model_calls(state,'unit_011','reviewer'),2)
            self.assertNotEqual(state['strict_resume_budget']['reservations'][0].get('dispatch_status'),'NO_HTTP_DISPATCH')

    def test_unlimited_heartbeat_is_printable_and_json_finite(self):
        import io,contextlib
        from autonomous_review import heartbeat
        class Stop:
            n=0
            def wait(self,seconds):self.n+=1;return self.n>1
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);clock,api,state=self.fixture(root,0);stream=io.StringIO()
            with contextlib.redirect_stdout(stream):heartbeat(Stop(),state,root)
            self.assertIn('remaining=unlimited',stream.getvalue())
            json.dumps(json.loads((root/'heartbeat.json').read_text()),allow_nan=False)

    def test_unlimited_wait_diagnostics_use_null_not_infinity(self):
        from provider_wait import call_with_provider_wait
        now=[1000];records=[];calls=[]
        def operation():
            calls.append(1)
            if len(calls)==1:raise ProviderCooldown(1001,dispatch_count=1,category='account',subtype='rate_limit')
            return 'complete'
        self.assertEqual(call_with_provider_wait(operation,deadline=float('inf'),on_wait=records.append,
            clock=lambda:now[0],sleep=lambda n:now.__setitem__(0,now[0]+n)),'complete')
        self.assertIsNone(records[0]['original_budget_deadline']);json.dumps(records,allow_nan=False)

if __name__=='__main__':unittest.main()
