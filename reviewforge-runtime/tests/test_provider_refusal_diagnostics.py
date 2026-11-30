import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from autonomous_review import checkpoint_call
from editorial_refinement import request_failure
from provider_errors import ProviderCooldown,ProviderRetryLimit
from provider_wait import call_with_provider_wait

class RefusalDiagnosticTests(unittest.TestCase):
    def test_terminal_refusal_preserves_latest_server_time_without_more_sends(self):
        state={'rate_limit_dispatches':2};calls=[]
        def refused():
            calls.append(1)
            raise ProviderCooldown(806,dispatch_count=1,category='account',subtype='rate_limit')
        with self.assertRaises(ProviderRetryLimit) as caught:
            call_with_provider_wait(refused,deadline=2000,on_wait=lambda row:None,
                retry_state=state,clock=lambda:100,sleep=lambda delay:self.fail('Cap must not wait or retry'))
        self.assertEqual(calls,[1]);self.assertEqual(state['rate_limit_dispatches'],3)
        self.assertIn('last_rate_limit',state)
        self.assertEqual(state['last_rate_limit']['retry_not_before_epoch'],806)
        report=request_failure(caught.exception)
        self.assertEqual(report['category'],'provider_retry_budget_exhausted')
        self.assertEqual(report['cause_category'],'rate_limit')
        self.assertEqual(report['retry_not_before_epoch'],806)
        self.assertEqual(report['rate_limit_dispatches'],3)
        self.assertEqual(report['rate_limit_dispatch_cap'],3)
        self.assertIs(report['quota_exhausted_confirmed'],False)

    def test_checkpoint_persists_latest_cooldown_with_cumulative_budget_unchanged(self):
        class API:
            max_tokens=4000
            def __init__(self):self.sends=0
            def chat(self,system,user,role='writer'):
                self.sends+=1
                raise ProviderCooldown(2000+self.sends,dispatch_count=1,category='account',subtype='rate_limit')
        state={'phase':'delivery','deadline':3000,'calls':68,'requests_attempted':77,
               'tasks':{'accepted':{'status':'completed','visits':2}}}
        api=API()
        with tempfile.TemporaryDirectory() as tmp,patch('provider_wait.time.time',return_value=1000),patch('provider_wait.time.sleep'),patch.object(api,'allowed_rate_retry_ready',return_value=True,create=True):
            path=Path(tmp)/'state.json'
            with self.assertRaises(ProviderRetryLimit):checkpoint_call(api,state,path,'translation',{},'writer')
            saved=json.loads(path.read_text())
        retry=next(iter(saved['provider_wait_attempts'].values()))
        self.assertIn('last_rate_limit',retry)
        self.assertEqual(retry['last_rate_limit']['retry_not_before_epoch'],2003)
        self.assertEqual(retry['rate_limit_dispatches'],3)
        self.assertEqual(api.sends,3);self.assertEqual(saved['calls'],68)
        self.assertEqual(saved['requests_attempted'],80);self.assertEqual(saved['deadline'],3000)
        self.assertEqual(saved['tasks'],{'accepted':{'status':'completed','visits':2}})

    def test_cached_quota_admission_is_not_reported_as_connection_failure(self):
        report=request_failure(ProviderCooldown(806,dispatch_count=0,category='quota'))
        self.assertEqual(report['category'],'quota_unavailable')
        self.assertEqual(report['retry_not_before_epoch'],806)
        self.assertEqual(report['dispatch_count'],0)

    def test_cap_without_typed_cause_does_not_invent_provider_cooldown(self):
        report=request_failure(ProviderRetryLimit(4,3))
        self.assertNotIn('retry_not_before_epoch',report)
        self.assertNotIn('cause_category',report)

if __name__=='__main__':unittest.main()
