import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from autonomous_review import checkpoint_call,structured_call
from provider_errors import ProviderCooldown,ProviderRetryLimit

class CheckpointRateWaitTests(unittest.TestCase):
    def invoke(self,responses,structured=False):
        current=[1000.0]
        class API:
            max_tokens=4000
            def __init__(self):self.inputs=[]
            def chat(self,system,user,role='writer'):
                self.inputs.append(user);value=responses.pop(0)
                if value=='429':raise ProviderCooldown(current[0]+11,dispatch_count=1,category='account',subtype='rate_limit')
                return value
        api=API();state={'phase':'delivery','deadline':1100,'calls':10,'requests_attempted':7,'tasks':{'kept':{'status':'completed','visits':2}}}
        def sleep(seconds):current[0]+=seconds
        return current,api,state,sleep
    def test_delivery_waits_in_process_and_keeps_source_counts_and_deadline(self):
        current,api,state,sleep=self.invoke(['429','complete'])
        with tempfile.TemporaryDirectory() as tmp,patch('provider_wait.time.time',side_effect=lambda:current[0]),patch('provider_wait.time.sleep',side_effect=sleep):
            self.assertEqual(checkpoint_call(api,state,Path(tmp)/'state.json','translation',{'translation_request':'exact source'},'writer'),'complete')
        self.assertEqual(api.inputs[0],api.inputs[1]);self.assertEqual(state['calls'],11);self.assertEqual(state['requests_attempted'],9)
        self.assertEqual(state['deadline'],1100);self.assertEqual(state['tasks']['kept']['visits'],2)
        self.assertEqual(list(state['provider_wait_attempts'].values())[0]['rate_limit_dispatches'],1)
    def test_rate_dispatch_cap_survives_restart_without_another_api_call(self):
        current,api,state,sleep=self.invoke(['429','429','429'])
        with tempfile.TemporaryDirectory() as tmp,patch('provider_wait.time.time',side_effect=lambda:current[0]),patch('provider_wait.time.sleep',side_effect=sleep):
            path=Path(tmp)/'state.json'
            with self.assertRaises(ProviderRetryLimit):checkpoint_call(api,state,path,'same',{},'writer')
            saved=json.loads(path.read_text());self.assertEqual(saved['requests_attempted'],10)
            with self.assertRaises(ProviderRetryLimit):checkpoint_call(api,saved,path,'same',{},'writer')
        self.assertEqual(len(api.inputs),3);self.assertEqual(saved['calls'],10)
    def test_eligible_free_pool_retries_without_waiting_refused_account(self):
        current,api,state,sleep=self.invoke(['429','complete'])
        api.allowed_rate_retry_ready=lambda:True
        api.cooldown=3700
        with tempfile.TemporaryDirectory() as tmp,patch('provider_wait.time.time',side_effect=lambda:current[0]),patch('provider_wait.time.sleep',side_effect=sleep):
            self.assertEqual(checkpoint_call(api,state,Path(tmp)/'state.json','work',{},'writer'),'complete')
        self.assertEqual(current[0],1000.0);self.assertEqual(api.cooldown,3700)
        self.assertEqual(len(api.inputs),2);self.assertEqual(state['requests_attempted'],9)

    def test_format_feedback_shares_original_rate_limit_cap(self):
        current,api,state,sleep=self.invoke(['429','not-json','429','{"value":1}'])
        with tempfile.TemporaryDirectory() as tmp,patch('provider_wait.time.time',side_effect=lambda:current[0]),patch('provider_wait.time.sleep',side_effect=sleep):
            result=structured_call(api,state,Path(tmp)/'state.json','schema',{'translation_request':'full source'},'value')
        self.assertEqual(result,{'value':1});self.assertEqual(len(state['provider_wait_attempts']),1)
        self.assertEqual(list(state['provider_wait_attempts'].values())[0]['rate_limit_dispatches'],2)
        self.assertEqual(state['calls'],12);self.assertEqual(state['requests_attempted'],11)

if __name__=='__main__':unittest.main()
