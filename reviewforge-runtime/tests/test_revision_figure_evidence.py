import json
import tempfile
import unittest
from pathlib import Path

import fitz
from incremental_revision import prepare_revision,read,file_sha
from reviewforge import atomic_json
from tests import test_incremental_revision as fixture_module


class RevisionFigureEvidenceTests(unittest.TestCase):
    def test_current_rendered_drawing_description_enters_existing_changed_target_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run,auth,plan,evidence=fixture_module.IncrementalRevisionTests().fixture(root)
            image=root/'diagram.pdf'
            with fitz.open() as pdf:
                page=pdf.new_page();page.insert_text((30,40),'Observed state -> kinetic rate -> balances')
                pdf.save(image)
            p=read(plan);p['targets'][0]['after']+='\n\\includegraphics{figures/diagram.pdf}'
            atomic_json(plan,p)
            e=read(evidence);e['scientific_figures']=[{'path':'figures/diagram.pdf','file':str(image),
                'sha256':file_sha(image),'scientific_description':'Observed state drives the learned kinetic rate, then reactor balances.',
                'source_keys':['new'],'panels':[{'id':'a','source_keys':['new'],'meaning':'A source-bound kinetic interface.'}]}]
            atomic_json(evidence,e);a=read(auth);a.update(plan_sha256=file_sha(plan),evidence_sha256=file_sha(evidence));atomic_json(auth,a)
            scope=prepare_revision(run,auth,plan,evidence)
            rows=scope._review_payload(['expansion'])['units']
            self.assertEqual(rows[0]['scientific_figures'][0]['sha256'],file_sha(image))
            self.assertIn('Observed state',rows[0]['scientific_figures'][0]['rendered_text'])
            self.assertFalse(rows[0]['scientific_figures'][0]['visual_inspection_claimed'])
            self.assertEqual(scope.used('expansion','reviewer'),0)
            image.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'figure.*changed'):scope._review_payload(['expansion'])


if __name__=='__main__':unittest.main()
