import copy
import json
import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scoped_coherence_delta as delta
from reviewforge import atomic_json
from synthesis_pipeline import CRITERIA, review_passage_options


class ScopedDeltaTests(unittest.TestCase):
    def prepared(self):
        candidate = '\\section{Conclusions}\nThe studies support supervised control with bounded evidence.'
        abstract = '\\section{Abstract}\nHybrid models support conditional process decisions.'
        issues = ['global:negative:scope', 'global:negative:autonomy']
        prepared = {'binding_sha256': 'bound', 'candidate': candidate,
                    'manifest': {'candidate_sha256': delta._text_sha(candidate), 'issue_ids': issues},
                    'payload': {'abstract': {'text': abstract, 'candidate_sha256': delta._text_sha(abstract)},
                                'coverage_inventory': [{'unit_id': 'unit_001'}, {'unit_id': 'unit_011'}],
                                'exact_replacements': [{'id': 'change_1'}, {'id': 'change_2'}],
                                'source_evidence': [{'id': 'source_1', 'text': 'Actual source quotation.'}]}}
        q = review_passage_options(candidate)[0]['passage']
        aq = review_passage_options(abstract)[0]['passage']
        verdict = {'accept': True, 'issues': [], 'binding_sha256': 'bound',
                   'candidate_sha256': delta._text_sha(candidate),
                   'criteria': {k: {'status': 'pass', 'explanation': 'Checked actual conclusion.', 'passages': [q]} for k in CRITERIA},
                   'resolved_issue_ids': issues,
                   'resolutions': [{'issue_id': k, 'explanation': 'Changed exact finding.', 'passages': [q]} for k in issues],
                   'source_checks': [{'source_id': 'source_1', 'status': 'pass', 'explanation': 'Actual quotation supports changed claim.',
                                      'candidate_passages': [q], 'source_passages': ['Actual source quotation.']}],
                   'coverage_check': {'status': 'pass', 'unit_ids': ['unit_001', 'unit_011'],
                                      'checked_changed_span_ids': ['change_1', 'change_2'], 'explanation': 'Reviewed full new conclusion and inherited unchanged context.'},
                   'abstract_consistency': {'status': 'pass', 'abstract_sha256': delta._text_sha(abstract),
                                            'abstract_passages': [aq], 'conclusion_passages': [q], 'explanation': 'Unchanged Abstract remains consistent.'}}
        return prepared, verdict

    def test_actual_pass_requires_every_major_five_criteria_sources_coverage_and_abstract(self):
        prepared, verdict = self.prepared()
        self.assertTrue(delta.validate_response(verdict, prepared, require_pass=True))
        changes = [lambda v: v.update(resolved_issue_ids=v['resolved_issue_ids'][:1]),
                   lambda v: v['criteria']['evidence_scope'].update(status='fail'),
                   lambda v: v['source_checks'][0].update(status='fail'),
                   lambda v: v['coverage_check'].update(checked_changed_span_ids=['change_1']),
                   lambda v: v['abstract_consistency'].update(status='fail'),
                   lambda v: v['abstract_consistency'].update(abstract_passages=['invented']),
                   lambda v: v.update(candidate_sha256='changed')]
        for change in changes:
            broken = copy.deepcopy(verdict)
            change(broken)
            with self.subTest(change=change), self.assertRaises(ValueError):
                delta.validate_response(broken, prepared, require_pass=True)

    def test_scientific_negative_is_valid_protocol_but_never_clearance(self):
        prepared, verdict = self.prepared()
        verdict.update(accept=False, resolved_issue_ids=[], resolutions=[])
        verdict['criteria']['evidence_scope']['status'] = 'fail'
        verdict['source_checks'][0]['status'] = 'fail'
        self.assertTrue(delta.validate_response(verdict, prepared))
        with self.assertRaises(ValueError): delta.validate_response(verdict, prepared, require_pass=True)

    def test_exact_replacements_allow_existing_body_citations_but_no_new_numbers_or_other_edits(self):
        old = 'A statement \\cite{a}. A second statement.'
        changes = [{'before': 'A statement \\cite{a}.', 'after': 'Supported statement \\cite{a,b}.', 'issue_id': 'scope'}]
        new = 'Supported statement \\cite{a,b}. A second statement.'
        self.assertEqual(delta.apply_exact_replacements(old, new, changes, {'a', 'b'}), new)
        for changed in [new + ' Extra.', new.replace('Supported', 'Supported 95'), new.replace('{a,b}', '{a,z}')]:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                delta.apply_exact_replacements(old, changed, changes, {'a', 'b'})

    def test_one_checkpoint_call_and_persisted_negative_do_not_retry(self):
        prepared, verdict = self.prepared()
        verdict.update(accept=False, resolved_issue_ids=[], resolutions=[])
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            prepared['state_guard'] = {}
            state = {}
            response = run / 'api_responses/raw.txt'
            atomic_json(response, verdict)
            state['last_response_file'] = str(response.relative_to(run))
            with patch.object(delta, '_validate_prepared'), patch.object(delta, '_build_result', return_value={'verdict': verdict}), patch.object(delta, 'validate_saved_delta', return_value={}), patch('autonomous_review.checkpoint_call', return_value=json.dumps(verdict)) as call:
                with self.assertRaises(ValueError): delta.review_scoped_delta(run, state, object(), prepared)
                self.assertEqual(call.call_count, 1)
                with self.assertRaises(ValueError): delta.review_scoped_delta(run, state, object(), prepared)
                self.assertEqual(call.call_count, 1)

    def test_source_and_abstract_passage_ids_materialize_exact_supplied_evidence(self):
        prepared, verdict = self.prepared()
        candidate_id = review_passage_options(prepared['candidate'])[0]['id']
        abstract_id = review_passage_options(prepared['payload']['abstract']['text'])[0]['id']
        row = verdict['source_checks'][0]
        row.pop('candidate_passages'); row.pop('source_passages')
        row.update(candidate_passage_ids=[candidate_id], source_passage_ids=['source_1'])
        abstract = verdict['abstract_consistency']
        abstract.pop('abstract_passages'); abstract.pop('conclusion_passages')
        abstract.update(abstract_passage_ids=[abstract_id], conclusion_passage_ids=[candidate_id])
        self.assertTrue(delta.validate_response(verdict, prepared, require_pass=True))
        self.assertEqual(row['source_passages'], ['Actual source quotation.'])

    def test_truncated_completion_never_builds_acceptance_proof(self):
        prepared, verdict = self.prepared()
        with patch.object(delta, '_proof') as proof:
            result = delta._build_result(Path('.'), prepared, {'path': 'raw', 'sha256': 'x'}, verdict, 'length')
        self.assertEqual(result['status'], 'TRUNCATED_REVIEW_NOT_ACCEPTED')
        proof.assert_not_called()

    def test_durable_raw_response_recovery_has_no_second_checkpoint(self):
        prepared, verdict = self.prepared()
        prepared['state_guard'] = {}
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            raw = run / 'api_responses/new.txt'
            atomic_json(raw, verdict)
            request_binding = delta._request_binding(prepared)
            atomic_json(delta._dir(run, prepared) / 'attempt.json', {'binding_sha256': prepared['binding_sha256'], 'request_binding': request_binding})
            state = {'last_request_binding': request_binding, 'last_request_role': 'reviewer', 'last_response_file': str(raw.relative_to(run))}
            result = {'status': 'ACTUAL_SCOPED_DELTA_PASS', 'fixture': True}
            with patch.object(delta, '_validate_prepared'), patch.object(delta, '_build_result', return_value=result), patch('autonomous_review.checkpoint_call') as checkpoint:
                self.assertEqual(delta.recover_actual_delta_result(run, state, prepared), result)
            checkpoint.assert_not_called()

    def test_crash_at_each_transaction_write_replays_without_models_or_history_loss(self):
        for crash_at in range(1, 8):
            with self.subTest(crash_at=crash_at), tempfile.TemporaryDirectory() as folder:
                run = Path(folder)
                manifest = {'version': 1, 'fixture': True}
                binding = delta._canonical(manifest)
                original = b'{"status":"incomplete","negative_history":["actual"]}'
                report = run / 'reports/coherence_02.json'
                report.parent.mkdir(parents=True)
                report.write_bytes(original)
                prepared = {'binding_sha256': binding, 'manifest': {**manifest, 'original_report': {'path': 'reports/coherence_02.json', 'sha256': delta.hashlib.sha256(original).hexdigest()}}}
                # The journal locator uses canonical manifest, just as production.
                prepared['binding_sha256'] = delta._canonical(prepared['manifest'])
                binding = prepared['binding_sha256']
                proof = {'actual': True}
                result = {'fixture': 'actual result'}
                result_path = delta._dir(run, prepared) / 'result.json'
                atomic_json(result_path, result)
                state = {'tasks': {'unit_003': {'status': 'retry', 'visits': 2}, 'unit_011': {'status': 'retry', 'visits': 1}},
                         'calls': 70, 'requests_attempted': 85, 'coherence_rounds': 2, 'deadline': 99,
                         'strict_resume_budget': {'reservations': [{'sequence': 1}]}}
                atomic_json(run / 'autonomous_state.json', state)
                new_files = {'synthesis_candidates/unit_011.tex': b'new exact conclusion',
                             'reports/coherence_delta_context.json': b'actual abstract proof',
                             'reports/coherence_02.json': b'{"status":"complete","actual":true}'}
                real_json, real_bytes = delta.atomic_json, delta._atomic_bytes
                count = 0
                def fault_write(path, value):
                    nonlocal count
                    if isinstance(value, bytes): real_bytes(path, value)
                    else: real_json(path, value)
                    count += 1
                    if count == crash_at: raise OSError('synthetic power loss')
                with patch.object(delta, '_validate_prepared'), patch.object(delta, 'validate_saved_delta', return_value=proof), patch.object(delta, '_new_files', return_value=new_files), patch.object(delta, '_verify_native_snapshot'):
                    with patch.object(delta, 'atomic_json', side_effect=fault_write), patch.object(delta, '_atomic_bytes', side_effect=fault_write), self.assertRaises(OSError):
                        delta.prepare_and_apply_delta(run, state, prepared, result)
                    self.assertTrue(delta.recover_delta(run, state, prepared['manifest']))
                    self.assertTrue(delta.recover_delta(run, state, prepared['manifest']))
                self.assertEqual(state['calls'], 70)
                self.assertEqual(state['requests_attempted'], 85)
                self.assertEqual(state['coherence_rounds'], 2)
                self.assertEqual(state['tasks']['unit_003']['visits'], 2)
                self.assertEqual(state['tasks']['unit_011']['visits'], 1)
                self.assertEqual((delta._dir(run, prepared) / 'coherence_02_pre_delta.json').read_bytes(), original)


if __name__ == '__main__': unittest.main()
