import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

class LiteraturePolicyTests(unittest.TestCase):
    def test_formal_discovery_calls_scoped_reference_chaining(self):
        from reviewforge_v4 import collect_literature
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'literature_discovery.json').write_text(json.dumps({'seed_dois':['10.1234/review']}),encoding='utf-8')
            with patch('literature_expansion.expand',return_value={'status':'CANDIDATE_BANK_ONLY'}) as expand,patch('reviewforge_v4.discover',return_value=[]):
                collect_literature(root,target=2,max_queries=1)
            expand.assert_called_once_with(root,['10.1234/review'],180)
            gate=json.loads((root/'reports/literature_gate.json').read_text(encoding='utf-8'))
            self.assertFalse(gate['scientific_coverage_passed'])

    def test_registry_cooldown_preserves_candidates_and_stops_sends(self):
        from literature_expansion import expand
        import time
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'literature_candidates.json').write_text(json.dumps([{'doi':'10.1234/old','already_in_manuscript_catalogue':False}]),encoding='utf-8')
            (root/'metadata_wait.json').write_text(json.dumps({'retry_not_before_epoch':time.time()+600}),encoding='utf-8')
            result=expand(root,['10.1234/new'],fetch=lambda doi:self.fail('Cooldown probed'))
            self.assertEqual(result['registered_candidates'],1)
            self.assertEqual(result['metadata_network_calls'],0)

    def test_explicit_reference_requirement_blocks_publication_before_export(self):
        from autonomous_delivery import _compact_publication
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'review_en.tex').write_text(r'\cite{a}',encoding='utf-8')
            (root/'reference_policy.json').write_text(json.dumps({'minimum_cited':40,'enforce':True}),encoding='utf-8')
            with patch('result_retention.publish_latest',side_effect=AssertionError('Shortfall published')):
                report=_compact_publication(root,root,{})
            self.assertFalse(report['publication_acceptance']['reference_coverage_ready'])
            self.assertEqual(report['reference_coverage']['citation_shortfall'],39)

if __name__=='__main__':unittest.main()
