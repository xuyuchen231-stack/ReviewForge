import importlib.util,json,sys,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from provider_errors import ProviderCooldown
from autonomous_review import checkpoint_call
from strict_resume import reserve_request,StrictBudgetExhausted
from cooldown_stage import remember_cooldown,resumable_key,clear_cursor

class FakeAPI:
    max_tokens=1000
    def __init__(self,error,admission=False):self.error=error;self.admission=admission;self.calls=0
    def transport_admission(self):
        if self.admission:raise self.error
    def chat(self,*args,**kwargs):self.calls+=1;raise self.error

class CooldownStageTests(unittest.TestCase):
    def state(self):return {'deadline':time.time()+600,'work_deadline':time.time()+600,'phase':'writing','master_source_sha256':'source','active_unit':'unit_001','tasks':{'unit_001':{'status':'retry','visits':2}},'strict_resume_budget':{'units':{'unit_001':{'writer':1,'reviewer':0}},'reservations':[]}}
    def test_pre_dispatch_admission_wait_spends_no_callback_reservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=self.state();api=FakeAPI(ProviderCooldown(time.time()+60,dispatch_count=0),admission=True)
            with self.assertRaises(ProviderCooldown):checkpoint_call(api,state,Path(tmp)/'s.json','s',{'body':'draft'},'writer')
            self.assertEqual(api.calls,0);self.assertEqual(state['strict_resume_budget']['reservations'],[])
            self.assertNotIn('requests_attempted',state)
    def test_raced_cooldown_appends_zero_dispatch_proof_without_erasing_reservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=self.state();path=Path(tmp)/'s.json';api=FakeAPI(ProviderCooldown(time.time()+60,dispatch_count=0))
            with self.assertRaises(ProviderCooldown):checkpoint_call(api,state,path,'s',{'body':'draft'},'writer')
            rows=state['strict_resume_budget']['reservations'];self.assertEqual(len(rows),1);self.assertEqual(rows[0]['dispatch_status'],'NO_HTTP_DISPATCH')
            self.assertEqual(rows[0]['sequence'],1);reserve_request(state,path,'writer',{'body':'draft'})
            self.assertEqual(len(rows),2);self.assertEqual(state['requests_attempted'],1)
    def test_actual_dispatch_failure_keeps_the_original_writer_cap_spent(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=self.state();path=Path(tmp)/'s.json';api=FakeAPI(ProviderCooldown(time.time()+60,dispatch_count=1))
            with self.assertRaises(ProviderCooldown):checkpoint_call(api,state,path,'s',{'body':'draft'},'writer')
            self.assertEqual(state['strict_resume_budget']['reservations'][0]['dispatch_status'],'TRANSPORT_DISPATCHED_FAILURE')
            with self.assertRaises(StrictBudgetExhausted):reserve_request(state,path,'writer',{'body':'draft'})
    def test_generic_connection_error_is_never_zero_dispatch_proof(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=self.state();path=Path(tmp)/'s.json';api=FakeAPI(ConnectionError('Configured accounts are temporarily in network cooldown; respect Retry-After:60'))
            with self.assertRaises(ConnectionError):checkpoint_call(api,state,path,'s',{'body':'draft'},'writer')
            self.assertNotIn('dispatch_status',state['strict_resume_budget']['reservations'][0])
            with self.assertRaises(StrictBudgetExhausted):reserve_request(state,path,'writer',{'body':'draft'})
    def test_successful_writer_return_ends_consecutive_transport_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=self.state();state['consecutive_provider_failures']=2
            state['tasks']['unit_001']['service_failures']=5
            api=SimpleNamespace(max_tokens=1000,chat=lambda *a,**k:'Actual complete writer response')
            checkpoint_call(api,state,Path(tmp)/'s.json','s',{'body':'original'},'writer')
            self.assertEqual(state['consecutive_provider_failures'],0)
            self.assertEqual(state['tasks']['unit_001']['service_failures'],5)
            self.assertEqual(len(state['strict_resume_budget']['reservations']),1)
    def test_stage_cursor_waits_and_preserves_the_same_visit(self):
        state=self.state();until=time.time()+60;remember_cooldown(state,'unit_001',ProviderCooldown(until,dispatch_count=1))
        self.assertIsNone(resumable_key(state,at=until-1));self.assertEqual(resumable_key(state,at=until),'unit_001')
        self.assertEqual(state['tasks']['unit_001']['visits'],2);self.assertEqual(state['tasks']['unit_001']['cooldown_stage_cursor']['stage'],'writing')
        clear_cursor(state['tasks']['unit_001']);self.assertIsNone(resumable_key(state,at=until))
    def test_string_error_cannot_create_a_same_visit_cursor(self):
        state=self.state()
        with self.assertRaises(TypeError):remember_cooldown(state,'unit_001',ConnectionError('Retry-After:60'))
        self.assertNotIn('cooldown_stage_cursor',state['tasks']['unit_001'])
    def test_coordinator_reenters_the_same_visit_after_a_typed_cooldown(self):
        import autonomous_review as runtime
        from synthesis_pipeline import units
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);tex="\\section{Mechanism}\nA grounded body.\n"
            (run/'review_en.tex').write_text(tex);key=units(tex)[0]['id'];state=self.state()
            state.update(active_unit=key,calls=0,requests_attempted=0,session_started=time.time());state['tasks']={key:{'status':'pending','visits':0,'preparation_ready':True}}
            state['strict_resume_budget']['units']={key:{'writer':0,'reviewer':0}}
            state['consecutive_provider_failures']=1;state['tasks'][key]['service_failures']=5
            api=FakeAPI(ProviderCooldown(time.time()+.01,dispatch_count=0))
            def actual_chat(*args,**kwargs):
                api.calls+=1
                if api.calls==1:raise api.error
                self.assertEqual(state['consecutive_provider_failures'],1)
                self.assertEqual(state['tasks'][key]['service_failures'],5)
                return 'Actual returned candidate'
            api.chat=actual_chat
            recovery=SimpleNamespace(run=run,state=state,pending_key=lambda:None)
            def revise(run,key,chat,**kwargs):
                chat('writer',{'body':'original','study_comparisons':[]},'writer')
                state['work_deadline']=time.time()-1
                return {'status':'model_review_passed','candidate_sha256':'candidate','contract_sha256':'contract','open_major_issues':[],'history':[]}
            with patch('strict_resume.StrictResume',return_value=recovery),patch.object(runtime,'audit_contract',return_value={'ready':True}),patch.object(runtime,'revise_unit',side_effect=revise),patch.object(runtime,'assemble',return_value={'accepted_units':1,'accepted_ids':[key]}),patch('autonomous_delivery.deliver_outputs'),patch.object(runtime,'heartbeat',return_value=None):
                runtime.run_review(run,hours=.1,reserve_minutes=0,max_visits=2,translate=False,api_factory=lambda:api,strict_resume='explicit-policy')
            self.assertEqual(api.calls,2);self.assertEqual(state['tasks'][key]['visits'],1)
            self.assertEqual(len(state['strict_resume_budget']['reservations']),2)
            self.assertEqual(state['strict_resume_budget']['reservations'][0]['dispatch_status'],'NO_HTTP_DISPATCH')
            self.assertNotIn('cooldown_stage_cursor',state['tasks'][key])
    def test_preparation_three_dispatched_failures_use_the_existing_breaker(self):
        import autonomous_review as runtime
        from synthesis_pipeline import units
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);tex="\\section{Mechanism}\nA grounded body.\n";(run/'review_en.tex').write_text(tex)
            key=units(tex)[0]['id'];state=self.state();state.update(active_unit=key,calls=0,requests_attempted=0,session_started=time.time())
            state['tasks']={key:{'status':'pending','visits':0,'preparation_ready':False}}
            state['strict_resume_budget']['units']={key:{'writer':0,'reviewer':0}}
            api=FakeAPI(None)
            def actual_chat(*args,**kwargs):
                api.calls+=1
                if api.calls>3:raise AssertionError('A fourth failed preparation request was opened')
                raise ProviderCooldown(time.time()+.001,dispatch_count=1)
            api.chat=actual_chat;recovery=SimpleNamespace(run=run,state=state,pending_key=lambda:None)
            def prepare(workspace,run,state,unit,api):runtime.checkpoint_call(api,state,run/'autonomous_state.json','prepare',{'evidence_request':'source'},'writer')
            with patch('strict_resume.StrictResume',return_value=recovery),patch.object(runtime,'audit_contract',return_value={'ready':False}),patch.object(runtime,'prepare_unit',side_effect=prepare),patch.object(runtime,'assemble',return_value={'accepted_units':0,'accepted_ids':[]}),patch('autonomous_delivery.deliver_outputs'),patch.object(runtime,'heartbeat',return_value=None):
                report=runtime.run_review(run,hours=.1,reserve_minutes=0,max_visits=2,translate=False,api_factory=lambda:api,strict_resume='explicit-policy')
            self.assertEqual(api.calls,3);self.assertEqual(report['status'],'paused_provider_failure')
            self.assertEqual(state['consecutive_provider_failures'],3);self.assertEqual(state['tasks'][key]['service_failures'],3)
            self.assertEqual(state['tasks'][key]['visits'],1);self.assertEqual(state['strict_resume_budget']['reservations'],[])
            self.assertNotIn('cooldown_stage_cursor',state['tasks'][key])
    def structured_fixture(self,dispatch_count=0,budget=1000):
        import autonomous_review as runtime
        state={'deadline':budget,'work_deadline':budget,'phase':'reviewing'};now=[100.0];requests=[]
        api=SimpleNamespace(max_tokens=1000,last_finish_reason='stop')
        def request(api,state,path,system,payload,role):
            requests.append(dict(payload))
            if len(requests)==2:raise ProviderCooldown(160.0,dispatch_count=dispatch_count)
            state['last_response_file']='r'+str(len(requests))+'.txt'
            return json.dumps({'accept':False,'valid':len(requests)>1})
        def advance(seconds):now[0]+=seconds
        return runtime,state,now,requests,api,request,advance
    def test_format_retry_zero_dispatch_cooldown_waits_inside_same_attempt(self):
        runtime,state,now,requests,api,request,advance=self.structured_fixture()
        with tempfile.TemporaryDirectory() as tmp,patch.object(runtime,'checkpoint_call',side_effect=request),patch.object(runtime.time,'time',side_effect=lambda:now[0]),patch.object(runtime.time,'sleep',side_effect=advance):
            verdict=runtime.structured_call(api,state,Path(tmp)/'s.json','s',{'candidate':'actual'},'accept',role='reviewer',validator=lambda v:v['valid'])
        self.assertFalse(verdict['accept']);self.assertEqual(len(requests),3);self.assertEqual(requests[1],requests[2])
        self.assertNotIn('format_retry',requests[0]);self.assertEqual(now[0],160.0)
        self.assertEqual(state['format_cooldown_wait']['response_files'],['r1.txt']);self.assertTrue(state['format_cooldown_wait']['negative_review_observed'])
    def test_format_retry_dispatched_failure_still_blocks_with_original_negative_refs(self):
        runtime,state,now,requests,api,request,advance=self.structured_fixture(dispatch_count=1)
        with tempfile.TemporaryDirectory() as tmp,patch.object(runtime,'checkpoint_call',side_effect=request),patch.object(runtime.time,'sleep') as sleep:
            with self.assertRaises(runtime.ReviewProtocolError) as raised:runtime.structured_call(api,state,Path(tmp)/'s.json','s',{'candidate':'actual'},'accept',role='reviewer',validator=lambda v:v['valid'])
        self.assertEqual(len(requests),2);sleep.assert_not_called();self.assertEqual(raised.exception.response_files,['r1.txt']);self.assertTrue(raised.exception.negative_review)
    def test_format_zero_dispatch_wait_cannot_extend_original_deadline(self):
        runtime,state,now,requests,api,request,advance=self.structured_fixture(budget=130)
        with tempfile.TemporaryDirectory() as tmp,patch.object(runtime,'checkpoint_call',side_effect=request),patch.object(runtime.time,'time',side_effect=lambda:now[0]),patch.object(runtime.time,'sleep',side_effect=advance):
            with self.assertRaises(runtime.ReviewProtocolError) as raised:runtime.structured_call(api,state,Path(tmp)/'s.json','s',{'candidate':'actual'},'accept',role='reviewer',validator=lambda v:v['valid'])
        self.assertEqual(now[0],130);self.assertEqual(len(requests),2);self.assertEqual(raised.exception.response_files,['r1.txt'])
    def test_completed_or_blocked_stage_is_not_reopened(self):
        for status in ['completed','blocked_protocol','blocked_budget','blocked_no_increment','blocked_scientific','blocked_evidence','blocked_context','needs_revision']:
            state=self.state();state['tasks']['unit_001']['status']=status
            with self.assertRaises(ValueError):remember_cooldown(state,'unit_001',ProviderCooldown(time.time()+60,dispatch_count=0))
if __name__=='__main__':unittest.main()
