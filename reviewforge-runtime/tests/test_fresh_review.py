import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from reviewforge import atomic_json


class FreshReviewTests(unittest.TestCase):
    def fixture(self, directory):
        ws=Path(directory)
        (ws/'review_en.tex').write_text('\\documentclass[twocolumn]{article}\n\\begin{document}\n\\section*{Abstract}\nQuestion and synthesis pending.\n\\section{Mechanisms}\nUnaccepted source-grounded scaffold \\cite{a,b}.\n\\begin{thebibliography}{9}\n\\bibitem{a}A.\n\\bibitem{b}B.\n\\end{thebibliography}\n\\end{document}',encoding='utf-8')
        atomic_json(ws/'literature.json',[{'key':'a','doi':'10.1/a'},{'key':'b','doi':'10.1/b'}])
        atomic_json(ws/'evidence_ledger.json',{'entries':[]})
        atomic_json(ws/'scientific_revision_policy.json',{'version':1})
        atomic_json(ws/'task.json',{'topic':'Hybrid fermentation','requirements':{'minimum_references':60}})
        return ws,ws/'task.json'

    def test_admission_is_once_and_never_refunds_or_resets(self):
        from fresh_admission import FreshAdmission
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory)
            first=FreshAdmission(ws,manifest)
            first.state['tasks'][next(iter(first.state['tasks']))].update(visits=2,status='blocked_budget',in_flight=True)
            first.state.update(calls=9,requests_attempted=12,coherence_rounds=2)
            first.state['strict_resume_budget']['reservations'].append({'sequence':1,'unit_id':'old','role':'writer'})
            atomic_json(first.path,first.state)
            with patch('autonomous_review.bootstrap',side_effect=AssertionError('Must not bootstrap twice')):
                second=FreshAdmission(ws,manifest)
            self.assertEqual(second.run,first.run)
            self.assertEqual(second.state,first.state)
            self.assertEqual(second.state['active_execution_lease']['window_mode'],'until_complete')
            self.assertTrue((second.run/'scientific_revision_policy.json').is_file())

    def test_changed_source_cannot_obtain_a_new_budget(self):
        from fresh_admission import FreshAdmission
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory);first=FreshAdmission(ws,manifest)
            original=first.path.read_bytes()
            (ws/'review_en.tex').write_text('changed',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'changed'):
                FreshAdmission(ws,manifest)
            self.assertEqual(first.path.read_bytes(),original)

    def test_exact_saved_response_is_reused_without_another_reservation(self):
        from fresh_admission import FreshAdmission,begin_request,save_response
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory);fresh=FreshAdmission(ws,manifest)
            state=fresh.state;state.update(active_unit=next(iter(state['tasks'])),phase='writing')
            payload={'body':'unaccepted'}
            self.assertIsNone(begin_request(state,fresh.path,'prompt',payload,'writer'))
            save_response(state,fresh.path,'rejected or accepted raw response','stop')
            before=copy.deepcopy(state)
            returned=begin_request(state,fresh.path,'prompt',payload,'writer')
            self.assertEqual(returned,('rejected or accepted raw response','stop'))
            self.assertEqual(state,before)
            self.assertIsNone(begin_request(state,fresh.path,'prompt',{'body':'actually changed'},'writer'))

    def test_unknown_interrupted_request_does_not_blindly_resend(self):
        from fresh_admission import FreshAdmission,begin_request
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory);fresh=FreshAdmission(ws,manifest)
            fresh.state.update(active_unit=next(iter(fresh.state['tasks'])),phase='writing')
            begin_request(fresh.state,fresh.path,'prompt',{'body':'same'},'writer')
            # An unknown response cannot be declared returned or bought again.
            with self.assertRaisesRegex(ValueError,'unresolved transport'):
                begin_request(fresh.state,fresh.path,'prompt',{'body':'same'},'writer')

    def test_partial_science_never_enters_translation(self):
        from fresh_delivery import validate_science
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory)
            from fresh_admission import FreshAdmission
            fresh=FreshAdmission(ws,manifest)
            with self.assertRaisesRegex(ValueError,'incomplete'):
                validate_science(fresh.run,fresh.state,{'accepted_ids':[]})

    def test_native_checkpoint_uses_exact_saved_return_after_consumer_disconnect(self):
        from fresh_admission import FreshAdmission
        from autonomous_review import checkpoint_call
        class API:
            max_tokens=1000;last_finish_reason='stop';calls=0
            def chat(self,*args,**kwargs):self.calls+=1;return 'raw independent rejection'
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory);fresh=FreshAdmission(ws,manifest)
            fresh.state.update(active_unit=next(iter(fresh.state['tasks'])),phase='writing')
            api=API()
            with patch('autonomous_review.journaled_transport_root',return_value=None):
                first=checkpoint_call(api,fresh.state,fresh.path,'prompt',{'body':'same'},'writer')
                second=checkpoint_call(api,fresh.state,fresh.path,'prompt',{'body':'same'},'writer')
            self.assertEqual(first,second);self.assertEqual(api.calls,1)
            self.assertEqual(len(fresh.state['strict_resume_budget']['reservations']),1)

    def test_complete_gate_requires_exact_complete_coherence_not_just_round_count(self):
        from fresh_admission import FreshAdmission,read
        from fresh_delivery import validate_science
        from synthesis_pipeline import units,digest
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory);fresh=FreshAdmission(ws,manifest)
            source=(fresh.run/'review_en.tex').read_text(encoding='utf-8');allunits=units(source)
            for task in fresh.state['tasks'].values():task['status']='completed'
            fresh.state['coherence_rounds']=1
            packets=[{'unit_id':u['id'],'heading':u['heading'],'text':u['body'],'review_status':'model_review_passed'} for u in allunits]
            proof={'status':'complete','completed_batches':1,'total_batches':1,'requeued':[],
                   'verdict':{'issues':[]},'manuscript_snapshot_sha256':digest(json.dumps(packets,sort_keys=True))}
            path=fresh.run/'reports/coherence_01.json';atomic_json(path,proof)
            (fresh.run/'output').mkdir(exist_ok=True);(fresh.run/'output/review_en.tex').write_text(source,encoding='utf-8')
            report={'accepted_ids':[u['id'] for u in allunits]}
            with patch('autonomous_review.current_accepted_candidate',side_effect=lambda run,unit,original:unit['body']):
                result=validate_science(fresh.run,fresh.state,report)
                self.assertEqual(result['scientific_status'],'ALL_NATIVE_MODEL_GATES_PASSED')
                self.assertTrue(fresh.science_current() is False) # No saved assembly receipt yet.
                atomic_json(fresh.run/'reports/assembly.json',report)
                self.assertTrue(fresh.science_current())
                output=fresh.run/'output/review_en.tex'
                output.write_text(source.replace('Unaccepted source-grounded','Tampered unsupported'),encoding='utf-8')
                with self.assertRaisesRegex(ValueError,'assembly'):
                    validate_science(fresh.run,fresh.state,report)
                output.write_text(source,encoding='utf-8')
                proof['verdict']['issues']=[{'severity':'major','reason':'real conflict'}];atomic_json(path,proof)
                with self.assertRaisesRegex(ValueError,'negative'):
                    validate_science(fresh.run,fresh.state,report)

    def test_paid_or_unjournaled_client_rejected_before_request_reservation(self):
        from fresh_admission import FreshAdmission
        from autonomous_review import checkpoint_call
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory);fresh=FreshAdmission(ws,manifest)
            class API:
                def chat(self,*args,**kwargs):raise AssertionError('No send authorized')
            with self.assertRaisesRegex(ValueError,'journaled free'):
                checkpoint_call(API(),fresh.state,fresh.path,'p',{},'writer')
            self.assertFalse((fresh.run/'fresh_requests').exists())

    def test_controller_creation_and_status_have_no_provider_calls(self):
        from fresh_review import create,status
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory)
            with patch('incremental_workflow.configure_free_api',side_effect=AssertionError('No API')):
                first=create(ws,manifest);second=create(ws,manifest);third=status(ws)
            self.assertEqual(first['run_directory'],second['run_directory'])
            self.assertEqual(third['calls'],0);self.assertFalse(third['final_delivery_complete'])

    def test_until_complete_admission_does_not_expire_at_bootstrap_clock(self):
        from fresh_admission import FreshAdmission
        from execution_lease import effective_deadline
        from autonomous_review import checkpoint_call
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory);fresh=FreshAdmission(ws,manifest)
            fresh.state['deadline']=fresh.state['work_deadline']=1
            self.assertEqual(effective_deadline(fresh.state,work=True),float('inf'))
            self.assertEqual(effective_deadline(fresh.state),float('inf'))
            class API:
                max_tokens=1000
                def chat(self,*args,**kwargs):return 'A response after the obsolete bootstrap clock.'
            with patch('autonomous_review.journaled_transport_root',return_value=None):
                result=checkpoint_call(API(),fresh.state,fresh.path,'prompt',{},'writer')
            self.assertIn('obsolete bootstrap',result)

    def test_final_export_requires_actual_all_page_visual_pass(self):
        from fresh_delivery import finalize_export
        with tempfile.TemporaryDirectory() as directory:
            outcome={'science':{'scientific_status':'ALL_NATIVE_MODEL_GATES_PASSED'},
                     'translation':{'status':'PASS'},'requirements':{'en':{'status':'PASS'},'zh':{'status':'PASS'}},
                     'visual':{'status':'VISUAL_REVISION_REQUIRED'},'export':{}}
            with self.assertRaisesRegex(ValueError,'visual'):
                finalize_export(outcome,Path(directory))

    def test_proven_zero_dispatch_network_wait_keeps_the_same_request_reservation(self):
        from fresh_admission import FreshAdmission
        from autonomous_review import checkpoint_call
        from provider_errors import ProviderCooldown
        import time
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory);fresh=FreshAdmission(ws,manifest)
            fresh.state.update(phase='writing',active_unit=next(iter(fresh.state['tasks'])))
            now=[time.time()]
            class API:
                max_tokens=1000;calls=0
                def chat(self,*args,**kwargs):
                    self.calls+=1
                    if self.calls==1:raise ProviderCooldown(now[0]+3,dispatch_count=0,category='network')
                    return 'Actual return after a proven local cooldown.'
            api=API()
            with patch('autonomous_review.journaled_transport_root',return_value=ws/'physical_requests'),\
                 patch('provider_wait.time.sleep',side_effect=lambda seconds:now.__setitem__(0,now[0]+seconds)),\
                 patch('provider_wait.time.time',side_effect=lambda:now[0]):
                text=checkpoint_call(api,fresh.state,fresh.path,'p',{'body':'same'},'writer')
            self.assertIn('Actual return',text);self.assertEqual(api.calls,2)
            self.assertEqual(len(fresh.state['strict_resume_budget']['reservations']),1)
            self.assertEqual(fresh.state['provider_wait_attempts'][fresh.state['last_request_binding']]['network_cooldown_waits'],1)

    def test_author_manuscript_is_copied_and_hash_bound_without_new_budget(self):
        from fresh_admission import FreshAdmission
        with tempfile.TemporaryDirectory() as directory:
            ws,manifest=self.fixture(directory)
            (ws/'author_manuscript.txt').write_text('Author model draft $q=1$.',encoding='utf-8')
            atomic_json(ws/'author_manuscript_provenance.json',{'text_sha256':'fixture'})
            fresh=FreshAdmission(ws,manifest)
            self.assertEqual((fresh.run/'author_manuscript.txt').read_bytes(),(ws/'author_manuscript.txt').read_bytes())
            before=fresh.path.read_bytes()
            (ws/'author_manuscript.txt').write_text('Changed author model.',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'changed'):
                FreshAdmission(ws,manifest)
            self.assertEqual(fresh.path.read_bytes(),before)


if __name__=='__main__':unittest.main()
