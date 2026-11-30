import copy
import hashlib
import json
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

import coherence_delta_context as context
import tests.test_abstract_context_identity as fixtures
from autonomous_review import current_accepted_candidate
from reviewforge import atomic_json
from synthesis_pipeline import _local_acceptance_record_sha256, accepted_body_context, digest


class DeltaContextTests(unittest.TestCase):
    def fixture(self, folder):
        result = fixtures.AbstractContextIdentityTests().fixture(folder)
        run, abstract, source, old_abstract, body_record, old_record, old_context, prepared = result
        old_body = prepared['packet']['text']
        new_body = old_body + '\nA bounded interpretation preserves the reported evidence.'
        stable = 'd' * 64
        overrides = {prepared['manifest']['unit_id']: {'candidate': new_body, 'review_record_sha256': stable}}
        binding = context.abstract_context_binding(run, overrides)
        proof = {'abstract_context': binding}
        delta = types.SimpleNamespace(validate_saved_delta=Mock(return_value=proof),
                                      delta_acceptance_receipt_sha=Mock(return_value=stable))
        new_record = copy.deepcopy(old_record)
        new_record.update(status='model_review_passed', open_major_issues=[], candidate_sha256=digest(new_body),
                          scoped_coherence_delta=proof)
        new_record['history'].append({'stage': 'scoped_coherence_delta', 'candidate_sha256': digest(new_body), 'evidence': proof})
        atomic_json(body_record, new_record)
        body_record.with_suffix('.tex').write_text(new_body, encoding='utf-8')
        abstract_path = run / 'synthesis_candidates/accepted' / (abstract['id'] + '.json')
        abstract_bytes = abstract_path.read_bytes(), abstract_path.with_suffix('.tex').read_bytes()
        receipt_path = run / 'reports/delta_receipt.json'
        atomic_json(receipt_path, {'actual': 'independent response'})
        receipt = {'path': str(receipt_path.relative_to(run)), 'sha256': hashlib.sha256(receipt_path.read_bytes()).hexdigest()}
        sidecar = {'delta_receipt': receipt, 'binding': binding}
        atomic_json(run / 'reports/coherence_delta_context.json', sidecar)
        return result, delta, sidecar, abstract_bytes, new_body

    def test_virtual_context_matches_native_context_and_does_not_write(self):
        with tempfile.TemporaryDirectory() as folder:
            result = fixtures.AbstractContextIdentityTests().fixture(folder)
            run, abstract, source, old_abstract, body_record, old_record, old_context, prepared = result
            before = {str(p): p.read_bytes() for p in run.rglob('*') if p.is_file()}
            local_sha = _local_acceptance_record_sha256(body_record, prepared['packet']['text'])
            overrides = {prepared['manifest']['unit_id']: {'candidate': prepared['packet']['text'], 'review_record_sha256': local_sha}}
            self.assertEqual(context.virtual_body_context(run, overrides), old_context)
            self.assertEqual(before, {str(p): p.read_bytes() for p in run.rglob('*') if p.is_file()})

    def test_actual_delta_context_sidecar_preserves_abstract_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            result, delta, sidecar, before, new_body = self.fixture(folder)
            run, abstract, source, old_abstract, body_record, old_record, old_context, prepared = result
            with patch.dict(sys.modules, {'scoped_coherence_delta': delta}):
                self.assertEqual(_local_acceptance_record_sha256(body_record, new_body), 'd' * 64)
                self.assertEqual(current_accepted_candidate(run, abstract, source), old_abstract)
                self.assertEqual(context.canonical_sha(accepted_body_context(run)), sidecar['binding']['new_body_context_sha256'])
                delta.validate_saved_delta.assert_called()
            abstract_path = run / 'synthesis_candidates/accepted' / (abstract['id'] + '.json')
            self.assertEqual((abstract_path.read_bytes(), abstract_path.with_suffix('.tex').read_bytes()), before)

    def test_missing_actual_clearance_or_changed_abstract_body_or_receipt_blocks(self):
        for change in ('review', 'abstract', 'body', 'receipt', 'binding'):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as folder:
                result, delta, sidecar, before, new_body = self.fixture(folder)
                run, abstract, source, old_abstract, body_record, old_record, old_context, prepared = result
                if change == 'review': delta.validate_saved_delta.side_effect = ValueError('Actual reviewer retained an issue')
                if change == 'abstract': (run / 'synthesis_candidates/accepted' / (abstract['id'] + '.tex')).write_text(old_abstract + '\nChanged abstract.', encoding='utf-8')
                if change == 'body': body_record.with_suffix('.tex').write_text(new_body + '\nChanged body.', encoding='utf-8')
                if change == 'receipt': (run / sidecar['delta_receipt']['path']).write_text('{}', encoding='utf-8')
                if change == 'binding':
                    sidecar['binding']['new_contract_sha256'] = 'forged'
                    atomic_json(run / 'reports/coherence_delta_context.json', sidecar)
                with patch.dict(sys.modules, {'scoped_coherence_delta': delta}):
                    self.assertIsNone(current_accepted_candidate(run, abstract, source))


if __name__ == '__main__': unittest.main()
