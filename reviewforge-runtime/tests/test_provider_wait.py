import unittest
from provider_errors import ProviderCooldown,ProviderRetryLimit

class ProviderWaitTests(unittest.TestCase):
    def helper(self):
        from provider_wait import call_with_provider_wait
        return call_with_provider_wait
    def test_rate_limit_wait_retries_same_operation_in_twenty_second_chunks(self):
        now=[100.0];waits=[];records=[];calls=[]
        def operation():
            calls.append(now[0])
            if len(calls)==1:raise ProviderCooldown(145,dispatch_count=1,category='account',subtype='rate_limit')
            return 'unchanged response'
        def sleep(delay):waits.append(delay);now[0]+=delay
        state={}
        result=self.helper()(operation,deadline=200,on_wait=records.append,retry_state=state,sleep=sleep,clock=lambda:now[0])
        self.assertEqual(result,'unchanged response');self.assertEqual(calls,[100,145])
        self.assertEqual(waits,[20,20,5]);self.assertTrue(records)
        self.assertEqual(state['rate_limit_dispatches'],1)
    def test_three_actual_refusals_stop_without_a_fourth_dispatch(self):
        now=[100.0];calls=[];state={}
        def operation():
            calls.append(1);raise ProviderCooldown(now[0]+1,dispatch_count=1,category='account',subtype='rate_limit')
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(operation,deadline=200,on_wait=lambda row:None,retry_state=state,sleep=lambda delay:now.__setitem__(0,now[0]+delay),clock=lambda:now[0])
        self.assertEqual(len(calls),3);self.assertEqual(state['rate_limit_dispatches'],3)
    def test_cap_is_shared_across_format_attempts(self):
        now=[100.0];state={'rate_limit_dispatches':2};calls=[]
        def operation():
            calls.append(1);raise ProviderCooldown(101,dispatch_count=1,category='account',subtype='rate_limit')
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(operation,deadline=200,on_wait=lambda row:None,retry_state=state,sleep=lambda delay:self.fail('No fourth request wait'),clock=lambda:now[0])
        self.assertEqual(len(calls),1)
    def test_stored_cap_refuses_before_operation_without_http(self):
        calls=[]
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(lambda:calls.append(1),deadline=200,on_wait=lambda row:None,retry_state={'rate_limit_dispatches':3},clock=lambda:100)
        self.assertEqual(calls,[])
    def test_returned_scientific_negative_or_malformed_content_is_never_retried(self):
        for response in ('{"accept":false,"issues":["scientific negative"]}','malformed JSON'):
            calls=[]
            def operation():calls.append(1);return response
            self.assertEqual(self.helper()(operation,deadline=200,on_wait=lambda row:None,clock=lambda:100),response)
            self.assertEqual(calls,[1])
    def test_zero_dispatch_rate_admission_wait_does_not_spend_http_refusal_cap(self):
        now=[100.0];state={'rate_limit_dispatches':2};calls=[]
        def operation():
            calls.append(1)
            if len(calls)==1:raise ProviderCooldown(101,dispatch_count=0,category='account',subtype='rate_limit')
            return 'ok'
        self.assertEqual(self.helper()(operation,deadline=200,on_wait=lambda row:None,retry_state=state,sleep=lambda delay:now.__setitem__(0,now[0]+delay),clock=lambda:now[0]),'ok')
        self.assertEqual(state['rate_limit_dispatches'],2)
    def test_deadline_stops_wait_without_dispatch(self):
        now=[100.0];calls=[];records=[]
        def operation():
            calls.append(1);raise ProviderCooldown(160,dispatch_count=1,category='account',subtype='rate_limit')
        with self.assertRaises(ProviderCooldown):
            self.helper()(operation,deadline=125,on_wait=records.append,sleep=lambda delay:now.__setitem__(0,now[0]+delay),clock=lambda:now[0])
        self.assertEqual(len(calls),1);self.assertLessEqual(now[0],125);self.assertTrue(records)
    def test_ready_allowed_account_retries_without_waiting_failed_account(self):
        now=[100.0];calls=[];state={}
        def operation():
            calls.append(1)
            if len(calls)==1:raise ProviderCooldown(2800,dispatch_count=1,category='account',subtype='rate_limit')
            return 'same payload result'
        result=self.helper()(operation,deadline=4000,on_wait=lambda row:self.fail('Other allowed account is ready'),retry_state=state,retry_ready=lambda:True,sleep=lambda delay:self.fail('No 45 minute wait'),clock=lambda:now[0])
        self.assertEqual(result,'same payload result');self.assertEqual(len(calls),2)
        self.assertEqual(state['rate_limit_dispatches'],1)
    def test_all_allowed_accounts_cooling_preserves_retry_wait(self):
        now=[100.0];waits=[];calls=[]
        def operation():
            calls.append(1)
            if len(calls)==1:raise ProviderCooldown(145,dispatch_count=1,category='account',subtype='rate_limit')
            return 'ok'
        def sleep(delay):waits.append(delay);now[0]+=delay
        self.assertEqual(self.helper()(operation,deadline=200,on_wait=lambda row:None,retry_ready=lambda:False,sleep=sleep,clock=lambda:now[0]),'ok')
        self.assertEqual(waits,[20,20,5]);self.assertEqual(len(calls),2)
    def test_switching_ready_accounts_keeps_three_refusal_cap(self):
        calls=[];state={}
        def operation():
            calls.append(1);raise ProviderCooldown(2800,dispatch_count=1,category='account',subtype='rate_limit')
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(operation,deadline=4000,on_wait=lambda row:None,retry_state=state,retry_ready=lambda:True,sleep=lambda delay:self.fail('Ready pool'),clock=lambda:100)
        self.assertEqual(len(calls),3);self.assertEqual(state['rate_limit_dispatches'],3)
    def test_network_dispatch_and_string_lookalikes_are_not_retried(self):
        for error in (ProviderCooldown(101,dispatch_count=1,category='network'),RuntimeError('Provider rate limit (429); respect Retry-After: 1'),ValueError('malformed JSON')):
            with self.subTest(error=type(error).__name__),self.assertRaises(type(error)):
                self.helper()(lambda:(_ for _ in ()).throw(error),deadline=200,on_wait=lambda row:None,sleep=lambda delay:self.fail('No wait'),clock=lambda:100)

if __name__=='__main__':unittest.main()
