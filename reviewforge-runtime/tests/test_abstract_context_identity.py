import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import coherence_recovery as recovery
import coherence_commit
from autonomous_review import current_accepted_candidate, apply_coherence_findings
from reviewforge import atomic_json
from synthesis_pipeline import accepted_body_context, revise_unit, units
from tests.test_synthesis_pipeline import SynthesisTests


class AbstractContextIdentityTests(unittest.TestCase):
    def fixture(self, folder):
        fixture = SynthesisTests()
        run = fixture.workspace(folder)
        source = run / 'review_en.tex'
        source.write_text(source.read_text(encoding='utf-8').replace('\\section{Models}', '\\section*{Abstract}\nA bounded summary.\n\\section{Models}'), encoding='utf-8')
        body = fixture.prepared(run)
        revise_unit(run, body['id'], fixture.passing_chat, max_rounds=1)
        plan = json.loads((run / 'synthesis_plan.json').read_text(encoding='utf-8'))
        abstract = plan['units'][0]
        abstract.update({k: copy.deepcopy(body[k]) for k in ('question', 'thesis', 'comparison_axes', 'study_keys', 'paragraph_plan', 'synthesis_claim', 'limitations', 'open_question')})
        atomic_json(run / 'synthesis_plan.json', plan)
        revise_unit(run, abstract['id'], fixture.passing_chat, max_rounds=1, require_calibration=False)
        original = source.read_text(encoding='utf-8')
        abstract = units(original)[0]
        expected = current_accepted_candidate(run, abstract, original)
        self.assertIsNotNone(expected)
        body_path = run / 'synthesis_candidates/accepted' / (body['id'] + '.json')
        local = json.loads(body_path.read_text(encoding='utf-8'))
        before_context = accepted_body_context(run)
        response = run / 'api_responses/prior.txt'
        atomic_json(response, local['history'][-1]['review'])
        key = 'a' * 64
        issue = {'unit_id': body['id'], 'id': 'missing-placement', 'severity': 'major', 'passage': 'A conditional comparison', 'reason': 'Missing figure in partial batch', 'required_change': 'Verify complete placement'}
        cache = run / 'reports/coherence_cache' / (key + '.json')
        atomic_json(cache, {'input_sha256': key, 'verdict': {'issues': [issue]}})
        apply_coherence_findings(run, {'tasks': {body['id']: {'status': 'completed'}}}, [issue], [], key[:12])
        old = json.loads(body_path.read_text(encoding='utf-8'))
        manifest = {'version': 1, 'unit_id': body['id'], 'issue_id': 'global:' + key[:12] + ':missing-placement', 'negative_input_sha256': key, 'negative_cache_sha256': hashlib.sha256(cache.read_bytes()).hexdigest(), 'accepted_record_sha256': hashlib.sha256(body_path.read_bytes()).hexdigest(), 'prior_review_response': {'path': 'api_responses/prior.txt', 'sha256': hashlib.sha256(response.read_bytes()).hexdigest()}}
        manifest.update({k: old[k] for k in ('candidate_sha256', 'source_sha256', 'unit_source_sha256', 'contract_sha256')})
        return run, abstract, original, expected, body_path, old, before_context, recovery.prepare_revalidation(run, manifest)

    def test_append_only_global_metadata_preserves_accepted_abstract_context(self):
        with tempfile.TemporaryDirectory() as folder:
            run, abstract, source, expected, path, old, context, prepared = self.fixture(folder)
            restored = copy.deepcopy(old)
            restored['history'].append({'stage': 'coherence_resolution', 'resolved_issue_ids': [prepared['manifest']['issue_id']], 'evidence': {'actual_response': 'bound'}})
            restored.update(status='model_review_passed', open_major_issues=[], coherence_resolution={'actual_response': 'bound'})
            atomic_json(path, restored)
            before = path.read_bytes()
            self.assertEqual(current_accepted_candidate(run, abstract, source), expected)
            self.assertEqual(accepted_body_context(run), context)
            self.assertEqual(path.read_bytes(), before)
            path.with_suffix('.tex').write_text('Changed candidate.', encoding='utf-8')
            self.assertIsNone(current_accepted_candidate(run, abstract, source))

    def test_pending_abstract_packet_uses_prior_validated_complete_body_without_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            run, abstract, source, expected, path, old, context, prepared = self.fixture(folder)
            before = path.read_bytes()
            helper = getattr(recovery, 'pending_revalidation_candidate', lambda *args: None)
            self.assertEqual(helper(run, abstract, source, prepared), expected)
            packet = next(p for p in recovery._expected_revalidation_packets(run, prepared) if p['unit_id'] == abstract['id'])
            self.assertEqual(packet['text'], expected)
            self.assertEqual(packet['review_status'], 'prior_unit_pass_pending_global_revalidation')
            expected_snapshot = coherence_commit._snapshot(run, prepared, {})
            with self.assertRaises(ValueError):
                coherence_commit._snapshot(run, prepared, {}, native=True)
            self.assertEqual(path.read_bytes(), before)
            self.assertIsNone(current_accepted_candidate(run, abstract, source))
            restored = copy.deepcopy(old)
            proof = {'actual_response': 'bound', 'revalidation_sha256': prepared['binding_sha256']}
            restored['history'].append({'stage': 'coherence_resolution', 'resolved_issue_ids': [prepared['manifest']['issue_id']], 'evidence': proof})
            restored.update(status='model_review_passed', open_major_issues=[], coherence_resolution=proof)
            working = run / 'synthesis_candidates' / path.name
            atomic_json(working, restored)
            self.assertEqual(helper(run, abstract, source, prepared), expected)
            self.assertEqual(expected_snapshot, coherence_commit._snapshot(run, prepared, {}))
            altered = copy.deepcopy(restored)
            altered['history'].append({'stage': 'local_review', 'accepted': False})
            atomic_json(working, altered)
            self.assertIsNone(helper(run, abstract, source, prepared))
            atomic_json(working, restored)
            atomic_json(path, restored)
            self.assertEqual(expected_snapshot, coherence_commit._snapshot(run, prepared, {}, native=True))
            abstract_path = run / 'synthesis_candidates/accepted' / (abstract['id'] + '.tex')
            abstract_path.write_text(expected + '\nChanged abstract.', encoding='utf-8')
            self.assertIsNone(helper(run, abstract, source, prepared))


if __name__ == '__main__':
    unittest.main()
