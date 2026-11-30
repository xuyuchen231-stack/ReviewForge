"""Public, synthetic regressions for authentication before the HTTP send boundary."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNTIME=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0,str(RUNTIME))
import reviewforge as module


class FakeWeekly:
    def __init__(self,order=None):
        self.order=order
        self.successes=[]
    def ordered_eligible(self,base,keys,cooldowns):
        return list(self.order) if self.order is not None else list(range(len(keys)))
    def blocked(self,base,key):return False
    def success(self,base,key,started):self.successes.append(key)
    def entry(self,base,key):return {}


class FakeTracker:
    def __init__(self):self.reservations=[];self.finishes=[]
    def reserve(self,model,slot,provider):
        token={'model':model,'slot':slot,'provider':provider}
        self.reservations.append(token)
        return token
    def finish(self,token,status,usage=None,**kwargs):self.finishes.append((token,status))


class Response:
    def __enter__(self):return self
    def __exit__(self,*args):return False


class CredentialValidation(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.env=patch.dict(os.environ,{'RF_ACCOUNT_HEALTH_FILE':str(self.root/'health.json'),
                                       'RF_TOKENHARBOR_CYCLES_FILE':str(self.root/'cycles.json')})
        self.env.start();self.addCleanup(self.env.stop)
        self.health=self.root/'health.json'
        self.health.write_text('{"existing":{"status":"temporary_rate_limit","retry_after_epoch":123}}')

    def client(self,keys,order=None):
        api=module.CompatibleAPI({'RF_API_KEY':'offline-seed','RF_BASE_URL':'https://tokenharbor.ai/v1',
                                  'RF_WRITER_MODEL':'offline:free','RF_REVIEWER_MODEL':'offline:free',
                                  'RF_FALLBACK_MODEL':'offline:free'})
        api.keys=list(keys);api.key=keys[0];api.weekly_accounts=FakeWeekly(order)
        api.transport_tracker=FakeTracker()
        return api

    def invoke(self,api,prime=False):
        calls=[]
        def fake_open(request,timeout):
            calls.append(request)
            # Reproduce stdlib Authorization serialization, without a socket.
            request.get_header('Authorization').encode('latin-1')
            return Response()
        body=json.dumps({'choices':[{'message':{'content':'OK'},'finish_reason':'stop'}],
                         'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}}).encode()
        captured=io.StringIO()
        with patch.object(module,'open_chat_response',side_effect=fake_open), \
             patch.object(module,'read_response_body',return_value=body),contextlib.redirect_stdout(captured):
            try:
                result=api.prime_free_accounts() if prime else api._chat('offline','offline')
                error=None
            except Exception as exc:result=None;error=exc
        return result,error,calls,captured.getvalue()

    def test_invalid_unicode_does_not_reach_http_or_reserve_and_slot2_remains_slot2(self):
        bad='\u2018'+'fake-not-a-real-key'
        api=self.client([bad,'second-valid-offline'])
        original=list(api.keys);before=self.health.read_bytes()
        result,error,calls,output=self.invoke(api)
        self.assertIsNone(error)
        self.assertEqual(result,'OK')
        self.assertEqual(len(calls),1,'Malformed header must be rejected before HTTP open')
        self.assertEqual([r['slot'] for r in api.transport_tracker.reservations],[2])
        self.assertEqual(api.keys,original,'Never normalize, delete or renumber configured slots')
        self.assertEqual(api.last_key_slot,2)
        self.assertNotIn(bad,output)
        self.assertEqual(self.health.read_bytes(),before,'Local credential fault is not rate/quota health')

    def test_control_empty_and_non_latin1_values_are_skipped_without_reservations(self):
        for bad in ('','a\rb','a\nb','a\tb','a\x00b','a\x7fb','a\x85b','a b','\u4e2dabc'):
            with self.subTest(shape=type(bad).__name__,characters=len(bad)):
                api=self.client([bad,'valid-offline'])
                result,error,calls,output=self.invoke(api)
                self.assertIsNone(error)
                self.assertEqual(result,'OK')
                self.assertEqual(len(calls),1)
                self.assertEqual([r['slot'] for r in api.transport_tracker.reservations],[2])
                self.assertEqual(api.keys,[bad,'valid-offline'])

    def test_all_invalid_refuses_without_http_or_budget_reservation(self):
        api=self.client(['\u2018private-offline','bad\nvalue'])
        result,error,calls,output=self.invoke(api)
        self.assertIsNone(result)
        self.assertIsInstance(error,RuntimeError)
        self.assertEqual(calls,[])
        self.assertEqual(api.transport_tracker.reservations,[])
        self.assertNotIn('private-offline',str(error)+output)
        self.assertNotIn('bad\nvalue',str(error)+output)

    def test_weekly_order_and_existing_cooldowns_are_not_changed(self):
        api=self.client(['one-valid','\u2018invalid','three-valid'],[1,2,0])
        api.key_cooldowns={0:123};api.key_statuses={0:'temporary_rate_limit'}
        cooldowns=dict(api.key_cooldowns);statuses=dict(api.key_statuses)
        result,error,calls,output=self.invoke(api)
        self.assertIsNone(error)
        self.assertEqual([r['slot'] for r in api.transport_tracker.reservations],[3])
        self.assertEqual(api.key_cooldowns,cooldowns)
        self.assertEqual(api.key_statuses,statuses)
        self.assertEqual(api.weekly_accounts.successes,['three-valid'])

    def test_visible_latin1_header_and_ascii_quotes_are_not_silently_normalized(self):
        # This guard is about transport legality, not guessing the user's intended token.
        for value in ('latin1-\xe9-offline','"literal-quote-offline"','ascii+/_=-offline'):
            api=self.client([value])
            result,error,calls,output=self.invoke(api)
            self.assertIsNone(error)
            self.assertEqual(calls[0].get_header('Authorization'),'Bearer '+value)
            self.assertEqual(api.keys,[value])

    def test_explicit_activation_path_also_skips_bad_header_with_original_slot(self):
        api=self.client(['\u2018invalid-offline','second-valid-offline'])
        result,error,calls,output=self.invoke(api,prime=True)
        self.assertIsNone(error)
        self.assertEqual(len(calls),1)
        self.assertEqual(result[0]['slot'],1)
        self.assertEqual(result[0]['status'],'invalid_authorization_header')
        self.assertEqual(result[1]['slot'],2)
        self.assertEqual(result[1]['status'],'first_success_recorded')
        self.assertEqual(api.weekly_accounts.successes,['second-valid-offline'])

    def test_existing_freeai_fallback_stays_configured_only_and_keeps_its_slots(self):
        api=self.client(['\u2018invalid-primary'])
        backup=module.CompatibleAPI({'RF_API_KEY':'offline-backup','RF_BASE_URL':'https://api.free.ai/v1',
                                     'RF_MODEL':'qwen7b','RF_WRITER_MODEL':'qwen7b',
                                     'RF_REVIEWER_MODEL':'qwen7b','RF_FALLBACK_MODEL':'qwen7b',
                                     'RF_FREEAI_SELF_HOSTED_ONLY':'1','name':'freeai'})
        backup.keys=['\u2018invalid-backup','valid-backup-slot2']
        api.providers=[backup]
        calls=[]
        def fake_open(request,timeout):calls.append(request);return Response()
        body=json.dumps({'choices':[{'message':{'content':'OK'},'finish_reason':'stop'}],
                         'usage':{'prompt_tokens':1,'completion_tokens':1,'total_tokens':2}}).encode()
        with patch.object(module,'open_chat_response',side_effect=fake_open), \
             patch.object(module,'read_response_body',return_value=body),contextlib.redirect_stdout(io.StringIO()):
            result=api.chat('offline','offline')
        self.assertEqual(result,'OK')
        self.assertEqual([r['slot'] for r in api.transport_tracker.reservations],[2])
        self.assertEqual(api.transport_tracker.reservations[0]['provider'],'freeai')
        self.assertEqual(api.last_model,'qwen7b')
        self.assertEqual(api.last_key_slot,2)
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0].full_url,'https://api.free.ai/v1/chat/')


if __name__=='__main__':unittest.main()
