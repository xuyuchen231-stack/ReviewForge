"""Synthetic offline checks for explicit allowance metadata and refusal routing."""
import contextlib,datetime,hashlib,io,json,os,sys,tempfile,time,unittest,urllib.error
from email.message import Message
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import reviewforge as runtime
from account_allowance import AllowanceMetadata,retry_after_metadata,explicit_free_exhaustion

class Response:
    def __enter__(self):return self
    def __exit__(self,*args):return False

class Weekly:
    def __init__(self):self.exhaustions=[];self.resets=[];self.successes=[]
    def ordered_eligible(self,base,keys,cooldowns):return list(range(len(keys)))
    def blocked(self,base,key):return False
    def success(self,*args):self.successes.append(args)
    def exhausted(self,base,key,**kwargs):self.exhaustions.append(key);return time.time()+600
    def record_provider_reset(self,*args):self.resets.append(args)

class Tracker:
    def __init__(self):self.slots=[]
    def reserve(self,model,slot,provider):self.slots.append(slot);return {}
    def finish(self,*args,**kwargs):pass

class AccountAllowance(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.env=patch.dict(os.environ,{'RF_ACCOUNT_HEALTH_FILE':str(self.root/'health.json'),
            'RF_ACCOUNT_ALLOWANCE_FILE':str(self.root/'allowance.json'),
            'RF_TOKENHARBOR_CYCLES_FILE':str(self.root/'cycles.json'),
            'RF_ACCOUNT_COOLDOWN_SECONDS':'36000','RF_ALLOW_RATE_LIMIT_FAILOVER':'1'})
        self.env.start();self.addCleanup(self.env.stop)
    def client(self,keys=('key-one','key-two')):
        api=runtime.CompatibleAPI({'RF_API_KEY':keys[0],'RF_API_KEYS':','.join(keys),
            'RF_BASE_URL':'https://tokenharbor.ai/v1','RF_MODEL':'offline:free',
            'RF_WRITER_MODEL':'offline:free','RF_REVIEWER_MODEL':'offline:free','RF_FALLBACK_MODEL':'offline:free'})
        api.weekly_accounts=Weekly();api.transport_tracker=Tracker()
        api.allowance_metadata=AllowanceMetadata(self.root/'allowance.json')
        return api
    def completion(self):return json.dumps({'choices':[{'message':{'content':'OK'},'finish_reason':'stop'}],
        'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}}).encode()
    def test_constructor_never_looks_up_allowance(self):
        with patch.object(runtime,'open_chat_response',side_effect=AssertionError('No constructor network')) as opened:
            self.client();self.assertFalse(opened.called)
        self.assertFalse((self.root/'allowance.json').exists())
    def test_explicit_refresh_is_get_allowlist_only_and_zero_usage_does_not_clear_history(self):
        api=self.client(('key-one',));self.assertTrue(callable(getattr(api,'refresh_allowance_metadata',None)))
        api.key_cooldowns={0:time.time()+900};before=dict(api.key_cooldowns)
        payload={'used_pct':0,'exhausted':False,'models_enabled':True,'activated':False,
                 'models':['offline:free','reported-base-model'],'unknown_secret':'forbidden-sentinel'}
        calls=[]
        def opened(request,timeout):calls.append(request);return Response()
        with patch.object(runtime,'open_chat_response',side_effect=opened),patch.object(runtime,'read_response_body',return_value=json.dumps(payload).encode()):
            result=api.refresh_allowance_metadata()
        self.assertEqual(calls[0].get_method(),'GET')
        self.assertEqual(calls[0].full_url,'https://tokenharbor.ai/api/cli/free-tier')
        self.assertEqual(api.key_cooldowns,before)
        self.assertEqual(api.weekly_accounts.successes,[])
        self.assertEqual(api.weekly_accounts.exhaustions,[])
        self.assertEqual(result[0]['metadata']['activated'],False)
        self.assertEqual(result[0]['metadata']['models'],['offline:free','reported-base-model'])
        stored=(self.root/'allowance.json').read_text()
        self.assertNotIn('forbidden-sentinel',stored);self.assertNotIn('key-one',stored)
    def test_only_fresh_confirmed_disabled_or_exhausted_skip_before_reservation(self):
        api=self.client(('key-one','key-two','key-three'))
        api.allowance_metadata.record(api.base,api.keys[0],{'models_enabled':False,'exhausted':False})
        api.allowance_metadata.record(api.base,api.keys[1],{'models_enabled':True,'exhausted':True})
        api.allowance_metadata.record(api.base,api.keys[2],{'models_enabled':True,'exhausted':False})
        with patch.object(runtime,'open_chat_response',return_value=Response()),patch.object(runtime,'read_response_body',return_value=self.completion()),contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(api._chat('offline','offline'),'OK')
        self.assertEqual(api.transport_tracker.slots,[3]);self.assertEqual(api.last_key_slot,3)
        self.assertEqual(api.keys,['key-one','key-two','key-three'])
    def test_stale_metadata_does_not_establish_a_current_block(self):
        api=self.client();api.allowance_metadata.record(api.base,api.keys[0],{'models_enabled':False},observed_at=time.time()-301)
        self.assertIsNone(api.allowance_metadata.skip_reason(api.base,api.keys[0]))
    def test_retry_after_seconds_date_and_missing_header(self):
        self.assertEqual(retry_after_metadata('2',at=100)['retry_after_seconds'],2)
        future=datetime.datetime.fromtimestamp(130,datetime.timezone.utc).strftime('%a, %d %b %Y %H:%M:%S GMT')
        self.assertEqual(retry_after_metadata(future,at=100)['retry_after_seconds'],30)
        for value in (None,'nonsense','-1','2\nsecret'):
            self.assertEqual(retry_after_metadata(value,at=100)['retry_after_seconds'],60)
    def test_ordinary_429_waits_same_account_without_backup_or_ten_hour_default(self):
        api=self.client();api.providers=[self.client(('backup-key',))];api.providers[0].provider_name='backup'
        calls=[];headers=Message();headers['Retry-After']='2'
        body=json.dumps({'error':{'code':'rate_limit_exceeded','message':'private message forbidden-sentinel'}}).encode()
        def opened(request,timeout):
            calls.append(request);raise urllib.error.HTTPError(request.full_url,429,'Too Many Requests',headers,io.BytesIO(body))
        started=time.time()
        with patch.object(runtime,'open_chat_response',side_effect=opened),contextlib.redirect_stdout(io.StringIO()):
            from provider_errors import ProviderCooldown
            with self.assertRaisesRegex(ProviderCooldown,'Retry-After: 2') as caught:api.chat('offline','offline')
        self.assertEqual(caught.exception.subtype,'rate_limit')
        self.assertEqual(caught.exception.dispatch_count,1)
        self.assertEqual(caught.exception.category,'account')
        self.assertEqual(len(calls),1,'Do not rotate accounts or fall back on ordinary rate limit')
        self.assertLess(api.key_cooldowns[0]-started,5)
        data=json.loads((self.root/'health.json').read_text());row=next(iter(data.values()))
        self.assertEqual(row['code'],'rate_limit_exceeded');self.assertEqual(row['http_status'],429)
        self.assertEqual(row['retry_after'],'2');self.assertNotIn('forbidden-sentinel',json.dumps(data))
        self.assertEqual(api.weekly_accounts.exhaustions,[])
    def test_generic_402_is_not_automatically_free_weekly_exhaustion(self):
        api=self.client(('key-one',));headers=Message()
        body=json.dumps({'error':{'code':'payment_required','message':'Payment required'}}).encode()
        with patch.object(runtime,'open_chat_response',side_effect=urllib.error.HTTPError('https://tokenharbor.ai/v1/chat/completions',402,'Payment',headers,io.BytesIO(body))),contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):api._chat('offline','offline')
        self.assertEqual(api.weekly_accounts.exhaustions,[])
        self.assertFalse(explicit_free_exhaustion(402,{'error':{'message':'Payment required'}}))
    def test_explicit_free_exhaustion_can_advance_to_next_account(self):
        api=self.client();calls=[];headers=Message()
        quota=json.dumps({'error':{'code':'free_allowance_exhausted','message':"used this period's free allowance"}}).encode()
        def opened(request,timeout):
            calls.append(request)
            if len(calls)==1:raise urllib.error.HTTPError(request.full_url,429,'Quota',headers,io.BytesIO(quota))
            return Response()
        with patch.object(runtime,'open_chat_response',side_effect=opened),patch.object(runtime,'read_response_body',return_value=self.completion()),contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(api._chat('offline','offline'),'OK')
        self.assertEqual(api.weekly_accounts.exhaustions,['key-one'])
        self.assertEqual(api.last_key_slot,2)

    def test_future_reset_is_recorded_without_exhaustion_or_first_use_invention(self):
        api=self.client(('key-one',));reset=time.time()+3600
        stamp=datetime.datetime.fromtimestamp(reset,datetime.timezone.utc).isoformat()
        payload={'used_pct':0,'exhausted':False,'activated':True,'models_enabled':True,'reset_at':stamp}
        health=self.root/'health.json';health.write_text('{"old":{"status":"temporary_rate_limit","retry_after_epoch":9999999999}}')
        before=health.read_bytes()
        with patch.object(runtime,'open_chat_response',return_value=Response()),patch.object(runtime,'read_response_body',return_value=json.dumps(payload).encode()):
            api.refresh_allowance_metadata()
        self.assertEqual(len(api.weekly_accounts.resets),1)
        self.assertAlmostEqual(api.weekly_accounts.resets[0][2],reset,places=3)
        self.assertEqual(api.weekly_accounts.exhaustions,[]);self.assertEqual(api.weekly_accounts.successes,[])
        self.assertEqual(health.read_bytes(),before)

    def test_stale_only_refresh_reuses_cache_then_refreshes_expired_disabled_state(self):
        api=self.client(('key-one',));api.allowance_metadata.record(api.base,api.keys[0],{'models_enabled':False})
        with patch.object(runtime,'open_chat_response',side_effect=AssertionError('Fresh cache must not fetch')):
            self.assertEqual(api.refresh_allowance_metadata(stale_only=True)[0]['status'],'cached')
        api.allowance_metadata.record(api.base,api.keys[0],{'models_enabled':False},observed_at=time.time()-301)
        with patch.object(runtime,'open_chat_response',return_value=Response()) as opened,patch.object(runtime,'read_response_body',return_value=json.dumps({'models_enabled':True,'exhausted':False,'used_pct':0}).encode()):
            self.assertEqual(api.refresh_allowance_metadata(stale_only=True)[0]['status'],'observed')
        self.assertEqual(opened.call_count,1)

    def test_existing_long_cooldown_is_not_cleared_by_new_refusal_observation(self):
        from account_allowance import persist_refusal
        path=self.root/'health.json';key='key-one';base='https://tokenharbor.ai/v1'
        slot=hashlib.sha256((base+'\0'+key).encode()).hexdigest()
        until=time.time()+36000;path.write_text(json.dumps({slot:{'status':'temporary_rate_limit','retry_after_epoch':until}}))
        row=persist_refusal(path,base,key,{'http_status':429,'code':'rate_limit_exceeded'},not_before=time.time()+2)
        self.assertEqual(row['retry_after_epoch'],until)

    def test_spending_cap_does_not_rotate_to_second_account(self):
        api=self.client();headers=Message();headers['Retry-After']='10';calls=[]
        body=json.dumps({'error':{'code':'spend_limit_exceeded','message':'Key spending cap'}}).encode()
        def opened(request,timeout):calls.append(request);raise urllib.error.HTTPError(request.full_url,429,'Cap',headers,io.BytesIO(body))
        with patch.object(runtime,'open_chat_response',side_effect=opened),contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError,'key spending cap'):api.chat('offline','offline')
        self.assertEqual(len(calls),1);self.assertEqual(api.weekly_accounts.exhaustions,[])

if __name__=='__main__':unittest.main()
