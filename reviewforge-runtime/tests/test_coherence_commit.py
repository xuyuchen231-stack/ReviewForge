import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import coherence_commit as transaction
import coherence_recovery
from reviewforge import atomic_json
import tests.test_coherence_recovery as fixtures


class CoherenceCommitTests(unittest.TestCase):
    def fixture(self, folder):
        run, manifest, old = fixtures.CoherenceRecoveryTests().fixture(folder)
        prepared = coherence_recovery.prepare_revalidation(run, manifest)
        state = {'tasks': {manifest['unit_id']: {'status': 'retry', 'visits': 2,
                 'open_major_issues': [manifest['issue_id']], 'last_result': 'needs_revision'}},
                 'deadline': 20, 'work_deadline': 10, 'session_started': 1,
                 'calls': 4, 'requests_attempted': 7, 'coherence_rounds': 2,
                 'strict_resume_budget': {'units': {'x': {'writer': 2, 'reviewer': 4}},
                                          'reservations': [{'sequence': 1}]}}
        atomic_json(run / 'autonomous_state.json', state)
        first = run / 'reports/coherence_cache' / ('b' * 64 + '.json')
        atomic_json(first, {'input_sha256': 'b' * 64})
        pre = run / 'reports/coherence_02_pre_resolution.json'
        atomic_json(pre, {'status': 'complete', 'completed_batches': 4, 'total_batches': 4})
        proof = {'resolved_issue_id': manifest['issue_id'], 'revalidation_sha256': prepared['binding_sha256'],
                 'actual_coherence_input_sha256': 'b' * 64, 'complete_report_path': str(pre.relative_to(run)),
                 'complete_report_sha256': hashlib.sha256(pre.read_bytes()).hexdigest(),
                 'coherence_cache_sha256': hashlib.sha256(first.read_bytes()).hexdigest()}
        record = copy.deepcopy(old)
        record['history'].append({'stage': 'coherence_resolution', 'resolved_issue_ids': [manifest['issue_id']], 'evidence': proof})
        record.update(status='model_review_passed', open_major_issues=[], coherence_resolution=proof)
        restoration = {'candidate_record': record, 'accepted_record': copy.deepcopy(record),
                       'task_update': {'status': 'completed', 'open_major_issues': [], 'last_result': 'model_review_passed'},
                       'resolution_record': proof}
        final = {'status': 'complete', 'manuscript_snapshot_sha256': 'native', 'revalidation': proof}
        target = run / 'reports/coherence_02.json'
        atomic_json(target, {'status': 'complete', 'pre': True})
        return run, manifest, state, prepared, restoration, final, target, proof

    def test_crash_after_every_durable_write_replays_without_refund_or_history_loss(self):
        for crash_at in range(1, 8):
            with self.subTest(crash_at=crash_at), tempfile.TemporaryDirectory() as folder:
                run, manifest, state, prepared, restoration, final, target, proof = self.fixture(folder)
                original = copy.deepcopy(state)
                real_write = transaction.atomic_json
                count = 0
                def interrupted(path, value):
                    nonlocal count
                    real_write(path, value)
                    count += 1
                    if count == crash_at:
                        raise OSError('synthetic power loss')
                with patch.object(transaction, '_snapshot', return_value='native'), patch.object(coherence_recovery, 'validate_revalidation_evidence', return_value=proof):
                    with patch.object(transaction, 'atomic_json', side_effect=interrupted), self.assertRaises(OSError):
                        transaction.prepare_and_apply_commit(run, state, prepared, restoration, final, target)
                    state = json.loads((run / 'autonomous_state.json').read_text(encoding='utf-8'))
                    state['calls'] += 1
                    state['strict_resume_budget']['reservations'].append({'sequence': 2})
                    self.assertTrue(transaction.check_commit(run, state, manifest)['exists'])
                    self.assertTrue(transaction.recover_commit(run, state, manifest))
                    self.assertTrue(transaction.recover_commit(run, state, manifest))
                record = json.loads((run / 'synthesis_candidates/accepted' / (manifest['unit_id'] + '.json')).read_text(encoding='utf-8'))
                self.assertEqual(record, restoration['accepted_record'])
                self.assertEqual(record['history'][:-1], prepared['record']['history'])
                self.assertEqual(state['tasks'][manifest['unit_id']]['visits'], 2)
                self.assertEqual(state['deadline'], original['deadline'])
                self.assertEqual(state['calls'], 5)
                self.assertEqual(len(state['strict_resume_budget']['reservations']), 2)
                self.assertEqual(json.loads(target.read_text(encoding='utf-8')), final)
                self.assertEqual(hashlib.sha256((run / proof['complete_report_path']).read_bytes()).hexdigest(), proof['complete_report_sha256'])

    def test_unknown_record_edit_and_forged_restoration_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            run, manifest, state, prepared, restoration, final, target, proof = self.fixture(folder)
            with patch.object(transaction, '_snapshot', return_value='native'), patch.object(coherence_recovery, 'validate_revalidation_evidence', return_value=proof):
                forged = copy.deepcopy(restoration)
                forged['accepted_record']['history'] = []
                with self.assertRaises(ValueError):
                    transaction.prepare_and_apply_commit(run, state, prepared, forged, final, target)
                real_write = transaction.atomic_json
                def stop_after_journal(path, value):
                    real_write(path, value)
                    raise OSError('stop')
                with patch.object(transaction, 'atomic_json', side_effect=stop_after_journal), self.assertRaises(OSError):
                    transaction.prepare_and_apply_commit(run, state, prepared, restoration, final, target)
                path = run / 'synthesis_candidates' / (manifest['unit_id'] + '.json')
                atomic_json(path, {'manual': 'edit'})
                with self.assertRaises(ValueError):
                    transaction.recover_commit(run, state, manifest)
                self.assertEqual(json.loads(path.read_text(encoding='utf-8')), {'manual': 'edit'})

    @patch('autonomous_review.coherence_batches', return_value=[{}, {}, {}, {}])
    def test_real_evidence_gate_and_native_snapshot_survive_partial_acceptance(self, batches):
        with tempfile.TemporaryDirectory() as folder:
            run, manifest, state, prepared, _, _, target, _ = self.fixture(folder)
            placements = [{'figure_id': 'validation', 'figure_environment': 'Actually placed figure', 'reference_passages': []}]
            verdict = {'issues': [], 'revalidation_sha256': prepared['binding_sha256'],
                       'figure_checks': [{'figure_id': 'validation', 'status': 'pass', 'issues': []}],
                       'resolved_global_issue_ids': [manifest['issue_id']],
                       'global_resolutions': [{'issue_id': manifest['issue_id'], 'explanation': 'Located in complete inventory',
                                               'placement_figure_ids': ['validation'], 'passages': ['Actually placed figure']}]}
            response = run / 'api_responses/actual.txt'
            atomic_json(response, verdict)
            first = run / 'reports/coherence_cache' / ('b' * 64 + '.json')
            atomic_json(first, {'input_sha256': 'b' * 64, 'verdict': verdict, 'response_file': str(response.relative_to(run)),
                               'response_sha256': hashlib.sha256(response.read_bytes()).hexdigest(),
                               'revalidation_sha256': prepared['binding_sha256'], 'revalidation_placements': placements})
            pre = run / 'reports/coherence_02_pre_resolution.json'
            report = {'status': 'complete', 'completed_batches': 4, 'total_batches': 4,
                      'batches': [{'input_sha256': 'b' * 64}] + [{'input_sha256': str(i) * 64} for i in range(3)],
                      'manuscript_snapshot_sha256': coherence_recovery.expected_revalidation_snapshot(run, prepared),
                      'verdict': {'issues': []}}
            for row in report['batches'][1:]:
                atomic_json(run / 'reports/coherence_cache' / (row['input_sha256'] + '.json'),
                            {'input_sha256': row['input_sha256'], 'verdict': {'issues': []}})
            atomic_json(pre, report)
            restoration = coherence_recovery.commit_revalidation(run, prepared, first, pre)
            final = {**report, 'revalidation': restoration['resolution_record'],
                     'manuscript_snapshot_sha256': transaction._snapshot(run, prepared, restoration)}
            real_write = transaction.atomic_json
            def stop_after_acceptance(path, value):
                real_write(path, value)
                if Path(path) == run / 'synthesis_candidates/accepted' / (manifest['unit_id'] + '.json'):
                    raise OSError('power loss after acceptance')
            with patch.object(transaction, 'atomic_json', side_effect=stop_after_acceptance), self.assertRaises(OSError):
                transaction.prepare_and_apply_commit(run, state, prepared, restoration, final, target)
            self.assertTrue(transaction.recover_commit(run, state, manifest))
            self.assertEqual(transaction.check_commit(run, state, manifest)['status'], 'committed')
            self.assertEqual(transaction._snapshot(run, prepared, restoration, native=True), final['manuscript_snapshot_sha256'])

    def test_clock_budget_counter_and_source_changes_block_replay(self):
        for change in ('clock', 'budget', 'counter', 'source'):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as folder:
                run, manifest, state, prepared, restoration, final, target, proof = self.fixture(folder)
                with patch.object(transaction, '_snapshot', return_value='native'), patch.object(coherence_recovery, 'validate_revalidation_evidence', return_value=proof):
                    real_write = transaction.atomic_json
                    def stop_after_journal(path, value):
                        real_write(path, value)
                        raise OSError('stop')
                    with patch.object(transaction, 'atomic_json', side_effect=stop_after_journal), self.assertRaises(OSError):
                        transaction.prepare_and_apply_commit(run, state, prepared, restoration, final, target)
                    if change == 'clock': state['deadline'] += 1
                    if change == 'budget': state['strict_resume_budget']['reservations'] = []
                    if change == 'counter': state['calls'] -= 1
                    if change == 'source': (run / 'review_en.tex').write_text('changed', encoding='utf-8')
                    with self.assertRaises(ValueError):
                        transaction.recover_commit(run, state, manifest)


if __name__ == '__main__': unittest.main()
