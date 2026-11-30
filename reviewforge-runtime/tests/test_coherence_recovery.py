import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from autonomous_review import apply_coherence_findings
from reviewforge import atomic_json
from synthesis_pipeline import revise_unit
from tests.test_synthesis_pipeline import SynthesisTests

try:
    import coherence_recovery as recovery
except ImportError:
    recovery = None


class CoherenceRecoveryTests(unittest.TestCase):
    def fixture(self, folder):
        self.assertIsNotNone(recovery, 'Explicit scoped coherence recovery is missing')
        fixture = SynthesisTests()
        run = fixture.workspace(folder)
        unit = fixture.prepared(run)
        result = revise_unit(run, unit['id'], fixture.passing_chat, max_rounds=1)
        candidate = (run / 'synthesis_candidates/accepted' / (unit['id'] + '.tex')).read_text(encoding='utf-8')
        response = run / 'api_responses/prior.txt'
        atomic_json(response, result['history'][-1]['review'])
        key = 'a' * 64
        issue = {'unit_id': unit['id'], 'id': 'missing-placement', 'severity': 'major',
                 'passage': candidate[:80], 'reason': 'Missing figure in partial batch',
                 'required_change': 'Verify complete figure placement'}
        cache = run / 'reports/coherence_cache' / (key + '.json')
        atomic_json(cache, {'input_sha256': key, 'verdict': {'issues': [issue]}})
        state = {'tasks': {unit['id']: {'status': 'completed', 'visits': 2}}}
        apply_coherence_findings(run, state, [issue], [], key[:12])
        record_path = run / 'synthesis_candidates/accepted' / (unit['id'] + '.json')
        record = json.loads(record_path.read_text(encoding='utf-8'))
        manifest = {'version': 1, 'unit_id': unit['id'], 'issue_id': 'global:' + key[:12] + ':missing-placement',
                    'negative_input_sha256': key, 'negative_cache_sha256': hashlib.sha256(cache.read_bytes()).hexdigest(),
                    'accepted_record_sha256': hashlib.sha256(record_path.read_bytes()).hexdigest(),
                    'prior_review_response': {'path': 'api_responses/prior.txt',
                                              'sha256': hashlib.sha256(response.read_bytes()).hexdigest()}}
        manifest.update({k: record[k] for k in ['candidate_sha256', 'source_sha256', 'unit_source_sha256', 'contract_sha256']})
        return run, manifest, record

    def test_prepare_keeps_negative_and_exposes_only_pending_packet(self):
        with tempfile.TemporaryDirectory() as folder:
            run, manifest, old = self.fixture(folder)
            prepared = recovery.prepare_revalidation(run, manifest)
            self.assertEqual(prepared['packet']['review_status'], 'prior_unit_pass_pending_global_revalidation')
            current = json.loads((run / 'synthesis_candidates/accepted' / (manifest['unit_id'] + '.json')).read_text(encoding='utf-8'))
            self.assertEqual(current, old)
            self.assertEqual(current['status'], 'needs_revision')
            self.assertEqual(len(current['history']), 2)

    def test_ungrounded_or_retained_issue_cannot_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            run, manifest, old = self.fixture(folder)
            prepared = recovery.prepare_revalidation(run, manifest)
            placements = [{'figure_id': 'validation', 'figure_environment': 'Exact complete figure environment',
                           'reference_passages': [{'passage': 'Exact reference to the figure.'}]}]
            verdict = {'issues': [], 'revalidation_sha256': prepared['binding_sha256'],
                       'figure_checks': [{'figure_id': 'validation', 'status': 'pass', 'issues': []}],
                       'resolved_global_issue_ids': [manifest['issue_id']],
                       'global_resolutions': [{'issue_id': manifest['issue_id'], 'explanation': 'Found in complete placement',
                                               'placement_figure_ids': ['validation'],
                                               'passages': ['Exact complete figure environment']}]}
            self.assertTrue(recovery.validate_revalidation(verdict, prepared, placements))
            for change in [{'resolved_global_issue_ids': []}, {'issues': [{'severity': 'major'}]},
                           {'global_resolutions': [{**verdict['global_resolutions'][0], 'passages': ['Invented passage']}]}]:
                with self.subTest(change=change), self.assertRaises(ValueError):
                    recovery.validate_revalidation({**verdict, **change}, prepared, placements, require_withdrawal=True)

    def test_scientific_negatives_are_valid_protocol_without_a_retry(self):
        from autonomous_review import structured_call
        prepared = {'binding_sha256': 'bound', 'manifest': {'issue_id': 'open'}, 'failed_figure_ids': ['validation']}
        placements = [{'figure_id': 'validation', 'figure_environment': 'Actual placed figure', 'reference_passages': []}]
        resolved = {'issues': [], 'revalidation_sha256': 'bound', 'resolved_global_issue_ids': ['open'],
                    'global_resolutions': [{'issue_id': 'open', 'explanation': 'Located',
                        'placement_figure_ids': ['validation'], 'placement_passage_ids': ['validation:environment']}],
                    'figure_checks': [{'figure_id': 'validation', 'status': 'pass', 'issues': []}]}
        negatives = [
            {**resolved, 'resolved_global_issue_ids': [], 'retained_global_issue_ids': ['open'], 'global_resolutions': []},
            {**resolved, 'issues': [{'severity': 'major'}]},
            {**resolved, 'issues': [{'severity': 'major'}], 'resolved_global_issue_ids': [], 'global_resolutions': []},
            {**resolved, 'resolved_global_issue_ids': [], 'global_resolutions': [],
                'figure_checks': [{'figure_id': 'validation', 'status': 'fail', 'issues': ['Integration remains unsupported']}]},
        ]
        for negative in negatives:
            with self.subTest(negative=negative):
                with patch('autonomous_review.checkpoint_call', return_value=json.dumps(negative)) as call:
                    result = structured_call(Mock(last_finish_reason='stop', max_tokens=4000), {}, Path('unused'), '', {}, 'issues',
                        role='reviewer', validator=lambda v: recovery.validate_revalidation(v, prepared, placements))
                    self.assertEqual(result['resolved_global_issue_ids'], negative['resolved_global_issue_ids'])
                    call.assert_called_once()
                with self.assertRaises(ValueError):
                    recovery.validate_revalidation(negative, prepared, placements, require_withdrawal=True)

    @patch('autonomous_review.coherence_batches', return_value=[{}, {}, {}, {}])
    def test_commit_requires_actual_bound_response_and_complete_round_preserving_negative(self, mocked_batches):
        with tempfile.TemporaryDirectory() as folder:
            run, manifest, old = self.fixture(folder)
            prepared = recovery.prepare_revalidation(run, manifest)
            placements = [{'figure_id': 'validation', 'figure_environment': 'Actual placed figure', 'reference_passages': []}]
            verdict = {'issues': [], 'revalidation_sha256': prepared['binding_sha256'],
                       'figure_checks': [{'figure_id': 'validation', 'status': 'pass', 'issues': []}],
                       'resolved_global_issue_ids': [manifest['issue_id']],
                       'global_resolutions': [{'issue_id': manifest['issue_id'], 'explanation': 'Located in complete inventory',
                                               'placement_figure_ids': ['validation'], 'passages': ['Actual placed figure']}]}
            response = run / 'api_responses/new.txt'
            atomic_json(response, verdict)
            key = 'b' * 64
            cache = run / 'reports/coherence_cache' / (key + '.json')
            atomic_json(cache, {'input_sha256': key, 'verdict': verdict, 'response_file': 'api_responses/new.txt',
                               'response_sha256': hashlib.sha256(response.read_bytes()).hexdigest(),
                               'revalidation_sha256': prepared['binding_sha256'], 'revalidation_placements': placements})
            report = run / 'reports/complete.json'
            completed = {'status': 'complete', 'completed_batches': 4, 'total_batches': 4,
                         'batches': [{'input_sha256': key}] + [{'input_sha256': str(i) * 64} for i in range(3)],
                         'manuscript_snapshot_sha256': recovery.expected_revalidation_snapshot(run, prepared),
                         'verdict': {'issues': []}}
            for row in completed['batches'][1:]:
                atomic_json(run / 'reports/coherence_cache' / (row['input_sha256'] + '.json'),
                            {'input_sha256': row['input_sha256'], 'verdict': {'issues': []}})
            atomic_json(report, completed)
            updates = recovery.commit_revalidation(run, prepared, cache, report)
            restored = updates['accepted_record']
            self.assertEqual(restored['status'], 'model_review_passed')
            self.assertEqual(restored['history'][:2], old['history'])
            self.assertEqual(restored['history'][-1]['stage'], 'coherence_resolution')
            self.assertEqual(restored['candidate_sha256'], old['candidate_sha256'])
            self.assertEqual(restored['contract_sha256'], old['contract_sha256'])
            self.assertNotIn('visits', updates['task_update'])
            self.assertEqual(updates['resolution_record']['first_cache']['path'], str(cache.relative_to(run)))
            self.assertEqual(updates['resolution_record']['complete_report']['path'], str(report.relative_to(run)))
            self.assertEqual(json.loads((run / 'synthesis_candidates/accepted' / (manifest['unit_id'] + '.json')).read_text(encoding='utf-8')), old)
            accepted_path = run / 'synthesis_candidates/accepted' / (manifest['unit_id'] + '.json')
            atomic_json(accepted_path, restored)
            self.assertEqual(recovery.validate_revalidation_evidence(run, prepared, cache, report), updates['resolution_record'])
            with self.assertRaises(ValueError):
                recovery.commit_revalidation(run, prepared, cache, report)
            atomic_json(accepted_path, old)
            atomic_json(report, {**completed, 'completed_batches': 1})
            with self.assertRaises(ValueError):
                recovery.commit_revalidation(run, prepared, cache, report)
            atomic_json(report, completed)
            with patch('autonomous_review.coherence_batches', return_value=[{}]):
                with self.assertRaises(ValueError):
                    recovery.commit_revalidation(run, prepared, cache, report)
            later_cache = run / 'reports/coherence_cache' / (completed['batches'][-1]['input_sha256'] + '.json')
            later_cache.unlink()
            with self.assertRaises((ValueError, OSError)):
                recovery.commit_revalidation(run, prepared, cache, report)
            atomic_json(later_cache, {'input_sha256': completed['batches'][-1]['input_sha256'],
                                     'verdict': {'issues': [{'severity': 'major'}]}})
            with self.assertRaises(ValueError):
                recovery.commit_revalidation(run, prepared, cache, report)
            atomic_json(later_cache, {'input_sha256': completed['batches'][-1]['input_sha256'], 'verdict': {'issues': []}})
            atomic_json(report, {**completed, 'manuscript_snapshot_sha256': 'wrong'})
            with self.assertRaises(ValueError):
                recovery.commit_revalidation(run, prepared, cache, report)
            duplicate = copy.deepcopy(completed)
            duplicate['batches'][-1] = duplicate['batches'][0]
            atomic_json(report, duplicate)
            with self.assertRaises(ValueError):
                recovery.commit_revalidation(run, prepared, cache, report)
            atomic_json(report, completed)
            response.write_text('{}', encoding='utf-8')
            with self.assertRaises(ValueError):
                recovery.commit_revalidation(run, prepared, cache, report)

    def test_placement_ids_resolve_exact_evidence_without_retyping(self):
        prepared={'binding_sha256':'bound','manifest':{'issue_id':'open'},'failed_figure_ids':['second']}
        placements=[{'figure_id':'second','figure_environment':'Exact long LaTeX environment','reference_passages':[]}]
        verdict={'issues':[],'revalidation_sha256':'bound','resolved_global_issue_ids':['open'],
                 'global_resolutions':[{'issue_id':'open','explanation':'Located after the partial window',
                    'placement_figure_ids':['second'],'placement_passage_ids':['second:environment']}],
                 'figure_checks':[{'figure_id':'second','status':'pass','issues':[]}]}
        recovery.validate_revalidation(verdict,prepared,placements)
        self.assertEqual(verdict['global_resolutions'][0]['passages'],['Exact long LaTeX environment'])
        broken=copy.deepcopy(verdict);broken['global_resolutions'][0]['placement_passage_ids']=['invented']
        with self.assertRaises(ValueError):recovery.validate_revalidation(broken,prepared,placements)

    def test_empty_figure_checks_cannot_withdraw_a_figure_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            run, manifest, old = self.fixture(folder)
            prepared = recovery.prepare_revalidation(run, manifest)
            verdict = {'issues': [], 'figure_checks': [], 'revalidation_sha256': prepared['binding_sha256'],
                       'resolved_global_issue_ids': [manifest['issue_id']],
                       'global_resolutions': [{'issue_id': manifest['issue_id'], 'explanation': 'Placement found',
                                               'placement_figure_ids': ['validation'], 'passages': ['Actual placed figure']}]}
            with self.assertRaises(ValueError):
                recovery.validate_revalidation(verdict, prepared, [{'figure_id': 'validation', 'figure_environment': 'Actual placed figure'}])

    def test_changed_candidate_or_native_major_inventory_blocks_prepare(self):
        with tempfile.TemporaryDirectory() as folder:
            run, manifest, old = self.fixture(folder)
            path = run / 'synthesis_candidates/accepted' / (manifest['unit_id'] + '.tex')
            path.write_text(path.read_text(encoding='utf-8') + '\nChanged prose.', encoding='utf-8')
            with self.assertRaises(ValueError):
                recovery.prepare_revalidation(run, manifest)


if __name__ == '__main__':
    unittest.main()
