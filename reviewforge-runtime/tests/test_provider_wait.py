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
    def deferred_state(self,not_before=100):
        return {'rate_limit_dispatches':3,'deferred_retry':{'not_before_epoch':not_before,'baseline_rate_dispatches':3,'max_additional_dispatches':1,'grant_binding':'fixture-source-bound-proof','used':False}}
    def test_due_deferred_grant_admits_one_operation_and_records_success_without_reset(self):
        state=self.deferred_state();records=[];calls=[]
        def operation():
            self.assertTrue(state['deferred_retry']['used'])
            self.assertEqual(records[-1]['status'],'RECOVERY_ADMITTED')
            calls.append(1);return '{"accept":false}'
        self.assertEqual(self.helper()(operation,deadline=200,on_wait=records.append,retry_state=state,clock=lambda:100),'{"accept":false}')
        self.assertEqual(calls,[1]);self.assertEqual(state['rate_limit_dispatches'],3)
        self.assertEqual(state['success_at_count'],3)
    def test_deferred_grant_waits_until_header_despite_ready_account_pool(self):
        now=[100.0];state=self.deferred_state(145);waits=[];calls=[]
        def operation():calls.append(now[0]);return 'ok'
        def sleep(delay):waits.append(delay);now[0]+=delay
        self.assertEqual(self.helper()(operation,deadline=200,on_wait=lambda row:None,retry_state=state,retry_ready=lambda:True,sleep=sleep,clock=lambda:now[0]),'ok')
        self.assertEqual(calls,[145]);self.assertEqual(waits,[20,20,5]);self.assertEqual(state['rate_limit_dispatches'],3)
    def test_deferred_grant_is_consumed_before_failed_operation_and_cannot_be_reused(self):
        state=self.deferred_state();snapshots=[];calls=[]
        def record(row):snapshots.append((row['status'],state['deferred_retry']['used']))
        def operation():calls.append(1);raise RuntimeError('network failure')
        with self.assertRaisesRegex(RuntimeError,'network failure'):
            self.helper()(operation,deadline=200,on_wait=record,retry_state=state,clock=lambda:100)
        self.assertEqual(snapshots,[('RECOVERY_ADMITTED',True)])
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(operation,deadline=200,on_wait=record,retry_state=state,clock=lambda:100)
        self.assertEqual(calls,[1]);self.assertEqual(state['rate_limit_dispatches'],3)
    def test_deadline_before_deferred_grant_never_dispatches_or_consumes(self):
        now=[100.0];state=self.deferred_state(160);calls=[]
        with self.assertRaises(ProviderCooldown) as caught:
            self.helper()(lambda:calls.append(1),deadline=125,on_wait=lambda row:None,retry_state=state,retry_ready=lambda:True,sleep=lambda delay:now.__setitem__(0,now[0]+delay),clock=lambda:now[0])
        self.assertEqual(calls,[]);self.assertFalse(state['deferred_retry']['used'])
        self.assertEqual(caught.exception.retry_not_before_epoch,160);self.assertEqual(state['rate_limit_dispatches'],3)
    def test_deferred_success_allows_format_attempt_but_next_429_is_terminal_four(self):
        state=self.deferred_state()
        self.assertEqual(self.helper()(lambda:'malformed returned content',deadline=200,on_wait=lambda row:None,retry_state=state,clock=lambda:100),'malformed returned content')
        calls=[]
        def format_operation():
            calls.append(1);raise ProviderCooldown(145,dispatch_count=1,category='account',subtype='rate_limit')
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(format_operation,deadline=200,on_wait=lambda row:None,retry_state=state,clock=lambda:100)
        self.assertEqual(state['rate_limit_dispatches'],4);self.assertEqual(state['success_at_count'],3)
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(format_operation,deadline=200,on_wait=lambda row:None,retry_state=state,clock=lambda:100)
        self.assertEqual(calls,[1])
    def test_deferred_refusal_is_terminal_four_and_grant_is_not_reused(self):
        state=self.deferred_state();calls=[]
        def operation():
            calls.append(1);raise ProviderCooldown(145,dispatch_count=1,category='account',subtype='rate_limit')
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(operation,deadline=200,on_wait=lambda row:None,retry_state=state,clock=lambda:100)
        self.assertEqual(state['rate_limit_dispatches'],4);self.assertTrue(state['deferred_retry']['used'])
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(operation,deadline=200,on_wait=lambda row:None,retry_state=state,clock=lambda:100)
        self.assertEqual(calls,[1])
    def test_invalid_deferred_grant_cannot_increase_the_one_operation_allowance(self):
        for field,value in (('max_additional_dispatches',2),('baseline_rate_dispatches',2),('used',True),('grant_binding','')):
            state=self.deferred_state();state['deferred_retry'][field]=value
            with self.subTest(field=field),self.assertRaises(ProviderRetryLimit):
                self.helper()(lambda:self.fail('Invalid grant cannot dispatch'),deadline=200,on_wait=lambda row:None,retry_state=state,clock=lambda:100)
            self.assertEqual(state['rate_limit_dispatches'],3)
    def test_verified_baseline_four_admits_one_without_reset_then_five_is_terminal(self):
        state=self.deferred_state();state['rate_limit_dispatches']=4;state['deferred_retry']['baseline_rate_dispatches']=4
        calls=[]
        def operation():
            calls.append(1);raise ProviderCooldown(145,dispatch_count=1,category='account',subtype='rate_limit')
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(operation,deadline=200,on_wait=lambda row:None,retry_state=state,clock=lambda:100)
        self.assertEqual(calls,[1]);self.assertEqual(state['rate_limit_dispatches'],5)
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(operation,deadline=200,on_wait=lambda row:None,retry_state=state,clock=lambda:100)
        self.assertEqual(calls,[1])
    def test_verified_baseline_four_success_keeps_existing_format_retry_without_reset(self):
        state=self.deferred_state();state['rate_limit_dispatches']=4;state['deferred_retry']['baseline_rate_dispatches']=4
        self.assertEqual(self.helper()(lambda:'returned content',deadline=200,on_wait=lambda row:None,retry_state=state,clock=lambda:100),'returned content')
        self.assertEqual(state['rate_limit_dispatches'],4);self.assertEqual(state['success_at_count'],4)
        self.assertEqual(self.helper()(lambda:'format result',deadline=200,on_wait=lambda row:None,retry_state=state,clock=lambda:100),'format result')
        self.assertEqual(state['rate_limit_dispatches'],4)

    def physical_mode_state(self):
        state=self.deferred_state()
        state.update(rate_limit_dispatches=5)
        state['deferred_retry'].update(baseline_rate_dispatches=5,max_additional_dispatches=19,continuation_mode='original_physical_budget')
        return state
    def test_physical_mode_waits_each_429_and_returns_scientific_negative_without_reset(self):
        now=[100.0];state=self.physical_mode_state();calls=[];waits=[]
        def operation():
            calls.append(now[0])
            if len(calls)<3:raise ProviderCooldown(now[0]+45,dispatch_count=1,category='account',subtype='rate_limit')
            return '{"accept":false}'
        def sleep(delay):waits.append(delay);now[0]+=delay
        self.assertEqual(self.helper()(operation,deadline=500,on_wait=lambda row:None,retry_state=state,retry_ready=lambda:True,sleep=sleep,clock=lambda:now[0]),'{"accept":false}')
        self.assertEqual(calls,[100,145,190]);self.assertEqual(state['rate_limit_dispatches'],7)
        self.assertEqual(state['success_at_count'],7);self.assertTrue(all(delay<=20 for delay in waits))
    def test_physical_mode_stops_at_original_24_without_a_twentieth_new_send(self):
        now=[100.0];state=self.physical_mode_state();calls=[]
        def operation():
            calls.append(1);raise ProviderCooldown(now[0]+1,dispatch_count=1,category='account',subtype='rate_limit')
        with self.assertRaises(ProviderRetryLimit):
            self.helper()(operation,deadline=500,on_wait=lambda row:None,retry_state=state,sleep=lambda delay:now.__setitem__(0,now[0]+delay),clock=lambda:now[0])
        self.assertEqual(len(calls),19);self.assertEqual(state['rate_limit_dispatches'],24)
    def test_physical_mode_preserves_latest_cooldown_across_same_process_reentry(self):
        now=[100.0];state=self.physical_mode_state();state['deferred_retry'].update(used=True,used_at_epoch=100)
        state['rate_limit_dispatches']=6
        state['last_rate_limit']={'rate_limit_dispatches':6,'retry_not_before_epoch':145,'dispatch_count':1}
        calls=[]
        self.assertEqual(self.helper()(lambda:calls.append(now[0]) or 'ok',deadline=200,on_wait=lambda row:None,retry_state=state,retry_ready=lambda:True,sleep=lambda delay:now.__setitem__(0,now[0]+delay),clock=lambda:now[0]),'ok')
        self.assertEqual(calls,[145]);self.assertEqual(state['rate_limit_dispatches'],6)

    def test_network_dispatch_and_string_lookalikes_are_not_retried(self):
        for error in (ProviderCooldown(101,dispatch_count=1,category='network'),RuntimeError('Provider rate limit (429); respect Retry-After: 1'),ValueError('malformed JSON')):
            with self.subTest(error=type(error).__name__),self.assertRaises(type(error)):
                self.helper()(lambda:(_ for _ in ()).throw(error),deadline=200,on_wait=lambda row:None,sleep=lambda delay:self.fail('No wait'),clock=lambda:100)

if __name__=='__main__':unittest.main()
