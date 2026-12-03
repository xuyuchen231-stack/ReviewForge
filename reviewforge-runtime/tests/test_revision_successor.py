import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from reviewforge import atomic_json
from incremental_revision import prepare_revision,read,file_sha,RevisionScope
from tests import test_incremental_revision as fixture_module


class SuccessorTests(unittest.TestCase):
    def parent(self,root):
        fixture=fixture_module.IncrementalRevisionTests();run,auth,plan,evidence=fixture.fixture(root)
        scope=prepare_revision(run,auth,plan,evidence);scope.run(fixture.review)
        delivery=root/'accepted_delivery';delivery.mkdir()
        (delivery/'publication').mkdir();(delivery/'reports/bilingual_workflow').mkdir(parents=True)
        source=(scope.directory/'output/review_en.tex').read_bytes()
        (delivery/'publication_english.tex').write_bytes(source)
        (delivery/'publication/review_en.tex').write_bytes(source)
        atomic_json(delivery/'manifest.json',{'scope_directory':str(scope.directory)})
        atomic_json(delivery/'reports/bilingual_workflow/workflow.json',{'status':'PASS','units':{'translated':{'accepted':True}},'requests':{}})
        fake=type('Delivery',(),{})();fake.directory=delivery;fake.publication=delivery/'publication'
        fake.workflow=delivery/'reports/bilingual_workflow';fake.manifest={'scope_directory':str(scope.directory)}
        fake.verify=lambda:scope
        return scope,delivery,fake,evidence

    def inputs(self,root,scope,delivery,evidence):
        from revision_successor import parent_bindings
        source=(delivery/'publication_english.tex').read_text(encoding='utf-8')
        before='Expanded comparison \\cite{old,new}.'
        plan=root/'successor-plan.json';atomic_json(plan,{'version':1,'targets':[{
            'id':'substantive_revision','unit_id':'unit_001','before':before,
            'after':'The measured rate comparison connects kinetics to independent validation \\cite{old,new}.',
            'scope_reason':'Explain the mechanism and actual evaluation instead of a shallow summary.',
            'new_evidence_keys':['new']}]})
        auth=root/'successor-auth.json';bindings=parent_bindings(scope.directory,delivery)
        atomic_json(auth,{'version':1,'authorization':'explicit_user_substantive_revision',
            'user_instruction':'Substantially revise the currently completed review without invented new references.',
            'baseline_source_sha256':file_sha(delivery/'publication_english.tex'),
            'plan_sha256':file_sha(plan),'evidence_sha256':file_sha(evidence),
            'transport_root':scope.manifest['transport_root'],'window_mode':'until_complete',**bindings})
        return auth,plan

    def test_real_passed_parent_can_be_revised_without_fabricating_new_citations(self):
        from revision_successor import prepare_successor
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);parent,delivery,fake,evidence=self.parent(root)
            before=parent.path.read_bytes()
            with patch('revision_delivery.RevisionDelivery',return_value=fake),patch('revision_successor.verify_parent_translation',return_value=True):
                auth,plan=self.inputs(root,parent,delivery,evidence)
                successor=prepare_successor(parent.directory,auth,plan,evidence,delivery)
                self.assertEqual(successor.state['calls'],parent.state['calls'])
                self.assertEqual(successor.manifest['baseline_source_sha256'],file_sha(delivery/'publication_english.tex'))
                self.assertEqual(successor.used('substantive_revision','reviewer'),0)
                self.assertEqual(parent.path.read_bytes(),before)
                result=successor.run(fixture_module.IncrementalRevisionTests().review)
                self.assertEqual(result['status'],'model_review_passed')
                self.assertEqual(parent.path.read_bytes(),before)

    def test_failed_parent_and_renamed_failed_successor_cannot_buy_allowance(self):
        from revision_successor import prepare_successor
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);parent,delivery,fake,evidence=self.parent(root)
            with patch('revision_delivery.RevisionDelivery',return_value=fake),patch('revision_successor.verify_parent_translation',return_value=True):
                auth,plan=self.inputs(root,parent,delivery,evidence)
                successor=prepare_successor(parent.directory,auth,plan,evidence,delivery)
                successor.run(lambda *args:'invalid')
                altered=read(plan);altered['targets'][0]['id']='renamed';atomic_json(root/'renamed.json',altered)
                a=read(auth);a['plan_sha256']=file_sha(root/'renamed.json');atomic_json(root/'renamed-auth.json',a)
                with self.assertRaisesRegex(ValueError,'already scoped'):
                    prepare_successor(parent.directory,root/'renamed-auth.json',root/'renamed.json',evidence,delivery)
                parent.state['status']='needs_attention';parent.save()
                with self.assertRaisesRegex(ValueError,'passed'):
                    prepare_successor(parent.directory,auth,plan,evidence,delivery)

    def test_parent_raw_scientific_response_and_history_are_required(self):
        from revision_successor import verified_parent_science
        with tempfile.TemporaryDirectory() as directory:
            parent,_,_,_=self.parent(Path(directory))
            verified_parent_science(parent)
            h=parent.state['revision_targets']['expansion']['history'][-1]
            response=parent.directory/'responses'/(h['binding']+'.json')
            raw=read(response);verdict=json.loads(raw['text']);verdict['units'][0]['accepted']=False
            raw['text']=json.dumps(verdict)
            from incremental_revision import sha
            raw['text_sha256']=sha(raw['text']);atomic_json(response,raw)
            with self.assertRaisesRegex(ValueError,'actual|raw|independent'):
                verified_parent_science(parent)

    def test_legacy_abstract_owner_does_not_limit_an_inline_introduction_target(self):
        from incremental_revision import target_is_abstract
        body='A concise abstract.\n\\section{Introduction}Detailed introduction and mechanisms.'
        owner={'heading':'Abstract','body':body}
        self.assertTrue(target_is_abstract(owner,{'before':'A concise abstract.'}))
        self.assertFalse(target_is_abstract(owner,{'before':'Detailed introduction and mechanisms.'}))
        self.assertFalse(target_is_abstract(owner,{'before':body}))

    def test_formal_job_dispatches_only_explicit_substantive_authorization(self):
        from incremental_workflow import prepare_scope_for_job
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);parent,delivery,fake,evidence=self.parent(root)
            with patch('revision_delivery.RevisionDelivery',return_value=fake),patch('revision_successor.verify_parent_translation',return_value=True):
                auth,plan=self.inputs(root,parent,delivery,evidence)
                scope=prepare_scope_for_job(parent.manifest['parent_run'],auth,plan,evidence)
                self.assertEqual(scope.manifest['revision_kind'],'substantive_successor')
                with self.assertRaisesRegex(ValueError,'original run'):
                    prepare_scope_for_job(root/'wrong-run',auth,plan,evidence)

    def test_rejected_parent_candidate_cannot_be_reintroduced_as_new_text(self):
        from revision_successor import rejected_parent_passages
        with tempfile.TemporaryDirectory() as directory:
            parent,_,_,_=self.parent(Path(directory))
            key='earlier-rejection';text='Rejected unsupported mechanistic result.'
            atomic_json(parent.directory/'requests'/(key+'.json'),{'payload':{'units':[{'id':'expansion','candidate':text}]}})
            parent.state['revision_targets']['expansion']['history'].insert(0,{
                'binding':key,'accepted':False,'protocol_error':False,'candidate_sha256':__import__('hashlib').sha256(text.encode()).hexdigest()})
            found=rejected_parent_passages(parent,(parent.directory/'output/review_en.tex').read_text(encoding='utf-8'))
            self.assertIn(text,found)


if __name__=='__main__':unittest.main()
