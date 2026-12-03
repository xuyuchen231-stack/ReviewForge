import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from incremental_revision import pack_shared_studies,prepare_revision,read,file_sha
from revision_abstract_context import current_body_context
from reviewforge import atomic_json
from tests import test_incremental_revision as fixture_module


class RevisionAbstractContextTests(unittest.TestCase):
    def test_shared_study_wire_compaction_round_trips_every_card_field(self):
        scope='Primary excerpts were checked in the bound target review; integration context only.'
        cards={
            'study_a':{'citekey':'study_a','doi':'10.1/a','qualified_findings':[{'finding':'exact'}],
                       'full_evidence_sha256':'a'*64,'scope':scope},
            'study_b':{'citekey':'study_b','doi':'10.1/b','facts':[{'excerpt':'verbatim','locator':'p. 3'}],
                       'interface':{'type':'fed-batch'},'full_evidence_sha256':'b'*64,'scope':scope},
        }

        packed=pack_shared_studies(cards)

        self.assertEqual(packed['shared_study_scope'],scope)
        self.assertEqual(len(packed['shared_study_schemas']),2)
        restored={}
        for citekey,schema_index,*values in packed['shared_studies']:
            restored[citekey]={'citekey':citekey,'scope':scope}
            restored[citekey].update(zip(packed['shared_study_schemas'][schema_index],values))
        self.assertEqual(restored,cards)

    def test_same_request_introduction_is_bound_but_not_duplicated_in_body_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            old='\\section{Abstract}\nOld abstract.\n\n\\section{Introduction}\nOld introduction.\n\n'
            candidate='\\section{Abstract}\nCurrent abstract.\n\n'
            candidate_intro='\\section{Introduction}\nCurrent introduction candidate.\n\n'
            candidate+=candidate_intro
            baseline='\\begin{document}\n'+old+'\\section{Results}\nRetained result context.\n'
            start=baseline.index(old)
            target={'id':'quality_001','unit_id':'unit_001','before':old,
                    'start':start,'end':start+len(old)}
            manifest={'targets':[target],
                      'accepted_units':{'unit_001':{'heading':'Abstract','body':old}},
                      'baseline_source_sha256':'baseline-source'}
            state={'revision_targets':{'quality_001':{'candidate':candidate}}}
            (root/'baseline.tex').write_text(baseline,encoding='utf-8')
            scope=SimpleNamespace(manifest=manifest,state=state,directory=root)

            context=current_body_context(scope,'quality_001')

            self.assertNotIn(candidate_intro,context['text'])
            self.assertEqual(context['same_request_nonabstract_sha256'],
                             hashlib.sha256(candidate_intro.encode()).hexdigest())
            self.assertIn('Retained result context.',context['text'])
            self.assertIn('Current introduction candidate.',candidate)
            self.assertIn('review it independently',context['instruction'].lower())

    def test_abstract_is_reviewed_last_against_current_actually_passed_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture=fixture_module.IncrementalRevisionTests()
            run,auth,plan,evidence=fixture.fixture(root,abstract=True)
            source=(run/'output/review_en.tex').read_text(encoding='utf-8')
            from synthesis_pipeline import units
            abstract=units(source)[0]['body']
            body='Accepted validation retains independent batches, measured inputs and an explicit operating domain.'
            atomic_json(plan,{'version':1,'targets':[
                {'id':'abstract_delta','unit_id':'unit_001','before':abstract,
                 'after':'\\section{Abstract}\nCurrent concise synthesis \\cite{old}.\n\n','scope_reason':'Current abstract synthesis.','new_evidence_keys':['new']},
                {'id':'body_delta','unit_id':'unit_002','before':body,
                 'after':'Improved validation compares separate cultures \\cite{new}.','scope_reason':'New primary comparison.','new_evidence_keys':['new']}]})
            a=read(auth);a['plan_sha256']=file_sha(plan);atomic_json(auth,a)
            scope=prepare_revision(run,auth,plan,evidence);seen=[]
            def call(system,payload,role):
                if 'units' in payload:
                    ids=[r['id'] for r in payload['units']];seen.extend(ids)
                    if 'abstract_delta' in ids:
                        row=payload['units'][0]
                        self.assertNotIn('accepted_predecessor',row)
                        self.assertEqual(row['accepted_predecessor_sha256'],
                            scope.manifest['targets'][0]['before_sha256'])
                        context=payload['units'][0]['current_accepted_body_context']
                        self.assertIn('Improved validation',context['text'])
                        self.assertNotIn(body,context['text'])
                        self.assertEqual(context['receipt_fields'],
                            ['target_id','candidate_sha256','request_binding','response_sha256'])
                        self.assertEqual(len(context['actual_changed_body_review_receipts']),1)
                        self.assertEqual(len(context['actual_changed_body_review_receipts'][0]),4)
                return fixture.review(system,payload,role)
            result=scope.run(call)
            self.assertEqual(result['status'],'model_review_passed')
            self.assertEqual(seen,['body_delta','abstract_delta'])
            self.assertEqual(scope.used('body_delta','reviewer'),1)
            self.assertEqual(scope.used('abstract_delta','reviewer'),1)


if __name__=='__main__':unittest.main()
