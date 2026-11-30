import contextlib,hashlib,io,json,os,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import reviewforge
from provider_errors import ProviderCooldown

class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        env={'RF_ACCOUNT_HEALTH_FILE':str(self.root/'health.json'),
             'RF_ACCOUNT_ALLOWANCE_FILE':str(self.root/'allowance.json'),
             'RF_TOKENHARBOR_CYCLES_FILE':str(self.root/'cycles.json')}
        self.env=patch.dict(os.environ,env);self.env.start();self.addCleanup(self.env.stop)
    def api(self):
        return reviewforge.CompatibleAPI({'RF_API_KEYS':'fixture-one,fixture-two','RF_API_KEY':'fixture-one',
          'RF_BASE_URL':'https://tokenharbor.ai/v1','RF_WRITER_MODEL':'fixture:free',
          'RF_REVIEWER_MODEL':'fixture:free','RF_FALLBACK_MODEL':'fixture:free'})
    def test_blocked_entry_never_dispatches_or_clears_cooldowns(self):
        api=self.api();api.key_cooldowns={0:time.time()+60,1:time.time()+600};api.key_statuses={0:'temporary_network_failure',1:'temporary_rate_limit'}
        before=dict(api.key_cooldowns)
        with patch.object(reviewforge,'open_chat_response',side_effect=AssertionError('No HTTP')) as opened:
            with self.assertRaises(ProviderCooldown) as caught:api._chat('fixture','fixture')
        self.assertFalse(opened.called);self.assertTrue(caught.exception.no_model_request_dispatch)
        self.assertEqual(caught.exception.dispatch_count,0);self.assertEqual(api.key_cooldowns,before)
    def test_real_timeout_is_never_relabelled_as_no_dispatch(self):
        api=self.api();api.key_cooldowns={1:time.time()+600};api.call_timeout=5;api.request_timeout=5
        with patch.object(reviewforge,'open_chat_response',side_effect=TimeoutError('fixture timeout')) as opened,contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(ProviderCooldown) as caught:api._chat('fixture','fixture')
        self.assertEqual(opened.call_count,1);self.assertEqual(caught.exception.dispatch_count,1)
        self.assertFalse(caught.exception.no_model_request_dispatch)
    def test_ready_allowed_account_is_not_blocked_by_another_cooldown(self):
        api=self.api();api.key_cooldowns={0:time.time()+600};before=dict(api.key_cooldowns)
        self.assertIsNone(api.transport_admission());self.assertEqual(api.key_cooldowns,before)
    def test_disabled_account_does_not_disguise_cooldown_as_available_transport(self):
        api=self.api();api.allowance_metadata.record(api.base,api.keys[0],{'models_enabled':False})
        api.key_cooldowns={1:time.time()+60};api.key_statuses={1:'temporary_network_failure'}
        with self.assertRaises(ProviderCooldown) as caught:api.transport_admission()
        self.assertEqual(caught.exception.dispatch_count,0)
    def test_all_fresh_metadata_exhausted_blocks_before_reservation_without_inferred_week(self):
        api=self.api();now=time.time()
        for key in api.keys:
            api.allowance_metadata.record(api.base,key,{'exhausted':True,'reset_at':'not a reset date'},observed_at=now)
        before=api.allowance_metadata.path.read_bytes()
        with patch.object(reviewforge,'open_chat_response',side_effect=AssertionError('No HTTP')) as opened,patch.object(api,'transport_tracker',create=True) as tracker:
            with self.assertRaises(ProviderCooldown) as caught:api._chat('fixture','fixture')
        self.assertFalse(opened.called);tracker.reserve.assert_not_called()
        self.assertEqual(caught.exception.category,'quota')
        self.assertEqual(caught.exception.dispatch_count,0)
        self.assertIsNone(caught.exception.subtype)
        self.assertGreater(caught.exception.retry_not_before_epoch,now)
        self.assertLessEqual(caught.exception.retry_not_before_epoch,now+301)
        self.assertFalse(api.weekly_accounts.path.exists())
        self.assertEqual(api.allowance_metadata.path.read_bytes(),before)
        self.assertEqual(api.key_cooldowns,{})
    def test_metadata_exhausted_account_does_not_block_another_eligible_account(self):
        api=self.api();api.allowance_metadata.record(api.base,api.keys[0],{'exhausted':True})
        response=json.dumps({'choices':[{'message':{'content':'OK'},'finish_reason':'stop'}]}).encode()
        with patch.object(reviewforge,'open_chat_response') as opened,patch.object(reviewforge,'read_response_body',return_value=response),patch.object(api,'transport_tracker',create=True) as tracker,contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(api.transport_admission())
            self.assertEqual(api._chat('fixture','fixture'),'OK')
        self.assertEqual(opened.call_count,1)
        self.assertEqual(tracker.reserve.call_args.args[1],2)
        self.assertEqual(tracker.reserve.call_count,1)
        self.assertEqual(api.last_key_slot,2)
        self.assertFalse(api.weekly_accounts.blocked(api.base,api.keys[0]))
    def test_metadata_wait_preserves_longer_cooldowns_and_expires_without_a_reset(self):
        api=self.api();now=time.time()
        for key in api.keys:api.allowance_metadata.record(api.base,key,{'exhausted':True},observed_at=now)
        api.key_cooldowns={0:now+600,1:now+900};before=dict(api.key_cooldowns)
        with self.assertRaises(ProviderCooldown) as caught:api.transport_admission()
        self.assertEqual(caught.exception.retry_not_before_epoch,now+600)
        self.assertEqual(api.key_cooldowns,before)
        with patch.object(reviewforge.time,'time',return_value=now+901):
            self.assertIsNone(api.transport_admission())
        self.assertFalse(api.weekly_accounts.path.exists())
        self.assertEqual(api.key_cooldowns,before)
    def test_stale_or_invalid_observation_does_not_fabricate_quota_cooldown(self):
        api=self.api();now=time.time()
        api.allowance_metadata.record(api.base,api.keys[0],{'exhausted':True},observed_at=now-301)
        api.allowance_metadata.record(api.base,api.keys[1],{'exhausted':True},observed_at=now+60)
        before=api.allowance_metadata.path.read_bytes()
        self.assertIsNone(api.transport_admission())
        self.assertEqual(api.key_cooldowns,{})
        self.assertFalse(api.weekly_accounts.path.exists())
        self.assertEqual(api.allowance_metadata.path.read_bytes(),before)
    def test_network_failure_preserves_newer_cooldown_and_refusal_metadata(self):
        api=self.api();api.key_cooldowns={1:time.time()+600};future=time.time()+900
        slot=hashlib.sha256((api.base+'\0'+api.keys[0]).encode()).hexdigest()
        def failed(request,timeout):
            api.health_path.write_text(json.dumps({slot:{'status':'temporary_rate_limit','retry_after_epoch':future,'code':'rate_limit_exceeded'}}))
            raise TimeoutError('fixture timeout')
        with patch.object(reviewforge,'open_chat_response',side_effect=failed),contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(ProviderCooldown):api._chat('fixture','fixture')
        row=json.loads(api.health_path.read_text())[slot]
        self.assertEqual(row['retry_after_epoch'],future);self.assertEqual(api.key_cooldowns[0],future)
        self.assertEqual(row['code'],'rate_limit_exceeded')
    def test_later_provider_zero_dispatch_does_not_erase_earlier_unknown_route(self):
        api=self.api();backup=self.api();backup.provider_name='backup';api.providers=[backup]
        later=ProviderCooldown(time.time()+60,dispatch_count=0)
        with patch.object(api,'_chat',side_effect=RuntimeError('API attempts failed: fixture earlier route')),patch.object(backup,'_chat',side_effect=later),contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError) as caught:api.chat('fixture','fixture')
        self.assertNotIsInstance(caught.exception,ProviderCooldown)
        self.assertIn('earlier provider',str(caught.exception))
    def test_rate_retry_ready_uses_only_local_allowed_free_account(self):
        api=self.api();until=time.time()+2700
        api.key_cooldowns={0:until};api.key_statuses={0:'temporary_rate_limit'}
        before=dict(api.key_cooldowns)
        with patch.object(reviewforge,'open_chat_response',side_effect=AssertionError('No HTTP')) as opened:
            self.assertTrue(api.allowed_rate_retry_ready())
        self.assertFalse(opened.called);self.assertEqual(api.key_cooldowns,before)
        api.allowance_metadata.record(api.base,api.keys[1],{'models_enabled':False})
        self.assertFalse(api.allowed_rate_retry_ready());self.assertEqual(api.key_cooldowns,before)
    def test_rate_retry_not_ready_when_all_accounts_cooling_or_paid(self):
        api=self.api();api.key_cooldowns={0:time.time()+2700,1:time.time()+60}
        api.key_statuses={0:'temporary_rate_limit',1:'temporary_rate_limit'}
        before=dict(api.key_cooldowns)
        self.assertFalse(api.allowed_rate_retry_ready());self.assertEqual(api.key_cooldowns,before)
        api.key_cooldowns={};api.fallback_model='paid-model'
        self.assertFalse(api.allowed_rate_retry_ready())
    def test_generic_connection_error_has_no_zero_dispatch_proof(self):
        error=ConnectionError('Configured accounts are temporarily in network cooldown; respect Retry-After: 60')
        self.assertNotIsInstance(error,ProviderCooldown)
        with self.assertRaises(ValueError):ProviderCooldown(time.time()+30,dispatch_count=-1)

if __name__=='__main__':unittest.main()
