import json
import tempfile
import unittest
from pathlib import Path

from incremental_revision import prepare_revision,read,file_sha
from reviewforge import atomic_json
from tests import test_incremental_revision as fixture_module


class RevisionAbstractContextTests(unittest.TestCase):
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
                        context=payload['units'][0]['current_accepted_body_context']
                        self.assertIn('Improved validation',context['text'])
                        self.assertNotIn(body,context['text'])
                        self.assertEqual(len(context['actual_changed_body_review_receipts']),1)
                return fixture.review(system,payload,role)
            result=scope.run(call)
            self.assertEqual(result['status'],'model_review_passed')
            self.assertEqual(seen,['body_delta','abstract_delta'])
            self.assertEqual(scope.used('body_delta','reviewer'),1)
            self.assertEqual(scope.used('abstract_delta','reviewer'),1)


if __name__=='__main__':unittest.main()
