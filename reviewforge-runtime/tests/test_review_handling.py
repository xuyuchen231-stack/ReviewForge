"""Generic offline review and rhetorical-contract regression fixtures."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import synthesis_pipeline as synthesis
import autonomous_review as autonomous


def verdict(quote, accept=False):
    return {'accept': accept,
            'criteria': {key: {'status': 'fail' if not accept else 'pass',
                              'explanation': 'Bounded offline fixture.', 'passages': [quote]}
                         for key in synthesis.CRITERIA},
            'issues': [] if accept else [{'id': 'major-existing', 'severity': 'major',
                                         'locator': 'Fixture sentence', 'reason': 'Needs a scientific correction.',
                                         'required_evidence_or_change': 'Read the existing primary evidence.'}],
            'resolved_issue_ids': [], 'resolutions': []}


class NegativeQuoteRecovery(unittest.TestCase):
    def test_negative_rejections_recover_exact_fragments_without_acceptance(self):
        candidate = 'The first exact scientific claim. The second exact scientific qualification.'
        for name in ('ascii_ellipsis', 'unicode_ellipsis'):
            with self.subTest(name=name):
                result = verdict('The first exact scientific claim' + ('...' if name == 'ascii_ellipsis' else '\u2026') + 'The second exact scientific qualification')
                original = copy.deepcopy(result)
                self.assertTrue(synthesis.validate_review_response(result, candidate))
                self.assertFalse(result['accept'])
                self.assertEqual(result['issues'], original['issues'])
                self.assertEqual(result['resolved_issue_ids'], original['resolved_issue_ids'])
                self.assertEqual(result['resolutions'], original['resolutions'])
                for key in synthesis.CRITERIA:
                    self.assertEqual(result['criteria'][key]['status'], original['criteria'][key]['status'])
                    self.assertTrue(all(quote in candidate for quote in result['criteria'][key]['passages']))
                self.assertFalse(synthesis.review_verdict(result, candidate)[0])
                self.assertTrue(result['_negative_quote_recovery'])

    def test_positive_review_never_recovers_a_spliced_quote(self):
        candidate = 'The first actual scientific clause. The second actual scientific clause.'
        result = verdict('The first actual scientific clause...The second actual scientific clause', True)
        original = copy.deepcopy(result)
        with self.assertRaises(ValueError):
            synthesis.validate_review_response(result, candidate)
        self.assertEqual(result, original)

    def test_ambiguous_out_of_order_overlapping_and_short_fragments_reject(self):
        cases = [
            ('Unique scientific first. Unique scientific second. Unique scientific first.',
             'Unique scientific first...Unique scientific second'),
            ('Unique scientific first. Unique scientific second.',
             'Unique scientific second...Unique scientific first'),
            ('abcdefghijklmnopqrstuvwxyz0123456789', 'abcdefghijklmnopqrst...klmnopqrstuvwxyz0123'),
            ('Short first. Unique scientific second.', 'Short...Unique scientific second'),
            ('Unique scientific first. Unique scientific second.',
             'Unique scientific first...A fabricated second assertion')]
        for candidate, quote in cases:
            with self.subTest(quote=quote):
                result = verdict(quote)
                original = copy.deepcopy(result)
                with self.assertRaises(ValueError):
                    synthesis.validate_review_response(result, candidate)
                self.assertEqual(result, original)

    def test_exact_negative_response_does_not_change(self):
        candidate = 'A directly located scientific sentence with an unresolved limitation.'
        result = verdict(candidate)
        original = copy.deepcopy(result)
        self.assertTrue(synthesis.validate_review_response(result, candidate))
        self.assertEqual(result, original)


class ReviewProtocolRouting(unittest.TestCase):
    def test_two_invalid_review_answers_raise_specific_protocol_error(self):
        state = {'last_response_file': None}
        calls = []
        def answer(*args, **kwargs):
            calls.append(1)
            state['last_response_file'] = 'api_responses/%06d.txt' % len(calls)
            return '{"accept":false,"criteria":'
        api = type('OfflineAPI', (), {'max_tokens': 2500, 'last_finish_reason': 'stop'})()
        with patch.object(autonomous, 'checkpoint_call', answer):
            with self.assertRaises(autonomous.ReviewProtocolError) as caught:
                autonomous.structured_call(api, state, Path('unused.json'), 'system', {}, 'accept', role='reviewer')
        self.assertEqual(len(calls), 2)
        self.assertNotIn('API attempts failed:', str(caught.exception))
        self.assertEqual(caught.exception.response_files, ['api_responses/000001.txt', 'api_responses/000002.txt'])

    def test_recovered_negative_needs_one_answer_and_remains_negative(self):
        candidate = 'The first exact scientific claim. The second exact scientific qualification.'
        raw = json.dumps(verdict('The first exact scientific claim...The second exact scientific qualification'))
        calls = []
        def answer(*args, **kwargs):
            calls.append(1)
            return raw
        api = type('OfflineAPI', (), {'max_tokens': 2500, 'last_finish_reason': 'stop'})()
        with patch.object(autonomous, 'checkpoint_call', answer):
            result = autonomous.structured_call(api, {}, Path('unused.json'), 'system', {}, 'accept',
                role='reviewer', validator=lambda value: synthesis.validate_review_response(value, candidate))
        self.assertEqual(len(calls), 1)
        self.assertFalse(result['accept'])

    def test_protocol_block_retains_visit_provider_counter_and_raw_references(self):
        with tempfile.TemporaryDirectory() as directory:
            state = {'tasks': {'unit_001': {'status': 'retry', 'visits': 1, 'service_failures': 0,
                                           'in_flight': True},
                               'unit_002': {'status': 'pending', 'visits': 0}},
                     'consecutive_provider_failures': 2}
            error = autonomous.ReviewProtocolError('invalid quotation', ['api_responses/000001.txt'], True)
            autonomous.block_review_protocol(Path(directory), state, 'unit_001', error)
            task = state['tasks']['unit_001']
            self.assertEqual(task['status'], 'blocked_protocol')
            self.assertEqual(task['visits'], 1)
            self.assertEqual(task['service_failures'], 0)
            self.assertEqual(state['consecutive_provider_failures'], 2)
            self.assertFalse(task['in_flight'])
            self.assertTrue(task['negative_review_returned'])
            self.assertEqual(task['protocol_response_files'], ['api_responses/000001.txt'])
            self.assertEqual(autonomous.choose_task(state, 2), 'unit_002')


class AbstractRole(unittest.TestCase):
    def test_invalidated_abstract_does_not_refund_visit_or_coherence_round(self):
        with tempfile.TemporaryDirectory() as directory:
            ws = Path(directory)
            (ws / 'review_en.tex').write_text('\\section*{Abstract}\nOriginal summary.\n'
                                             '\\section{Rates}\nOriginal rates.\n', encoding='utf-8')
            state = {'tasks': {'unit_001': {'status': 'completed', 'visits': 2},
                               'unit_002': {'status': 'pending', 'visits': 0}}, 'coherence_rounds': 2}
            with patch.object(autonomous, 'current_accepted_candidate', lambda *args: None):
                autonomous.reconcile_completed_tasks(ws, state, 2)
            self.assertEqual(state['tasks']['unit_001']['status'], 'blocked_context')
            self.assertEqual(state['tasks']['unit_001']['visits'], 2)
            self.assertEqual(state['coherence_rounds'], 2)

    def test_body_work_precedes_abstract_and_incomplete_body_blocks_summary(self):
        state = {'tasks': {'unit_001': {'status': 'pending', 'visits': 0, 'priority': 0,
                                       'rhetorical_role': 'abstract'},
                           'unit_002': {'status': 'pending', 'visits': 0, 'priority': 4,
                                       'rhetorical_role': 'body'}}}
        self.assertEqual(autonomous.choose_task(state, 2), 'unit_002')
        state['tasks']['unit_002'].update(status='blocked_protocol', visits=1)
        self.assertIsNone(autonomous.choose_task(state, 2))
        state['tasks']['unit_002']['status'] = 'completed'
        self.assertEqual(autonomous.choose_task(state, 2), 'unit_001')

    def test_summary_context_is_bounded_current_body_and_hash_bound(self):
        with tempfile.TemporaryDirectory() as directory:
            ws = Path(directory)
            source = ('\\section*{Abstract}\nOriginal summary.\n'
                      '\\section{Rates}\nOriginal rates.\n'
                      '\\section{Validation}\nOriginal validation.\n')
            (ws / 'review_en.tex').write_text(source, encoding='utf-8')
            accepted = ws / 'synthesis_candidates/accepted'
            accepted.mkdir(parents=True)
            for key in ('unit_002', 'unit_003'):
                (accepted / (key + '.json')).write_text('{"offline_fixture":true}', encoding='utf-8')
            bodies = {'unit_002': 'Accepted rate evidence. ' * 120,
                      'unit_003': 'Accepted validation evidence. ' * 120}
            def body(run, unit, original):
                return bodies.get(unit['id'])
            with patch.object(autonomous, 'current_accepted_candidate', body):
                first = synthesis.accepted_body_context(ws, budget=240)
                self.assertTrue(first['ready'])
                self.assertEqual(first['unaccepted_body_units'], [])
                self.assertTrue(all(unit['unit_id'] != 'unit_001' for unit in first['units']))
                self.assertLessEqual(sum(len(span['text']) for unit in first['units'] for span in unit['excerpts']), 240)
                self.assertEqual(first['coverage'], 'bounded accepted-body context; not a new primary-source review')
                before = synthesis.digest(json.dumps(first, sort_keys=True))
                bodies['unit_003'] += 'A changed conclusion.'
                second = synthesis.accepted_body_context(ws, budget=240)
                self.assertNotEqual(before, synthesis.digest(json.dumps(second, sort_keys=True)))
                bodies.pop('unit_003')
                self.assertFalse(synthesis.accepted_body_context(ws)['ready'])

    def test_abstract_has_summary_contract_and_body_keeps_original_depth(self):
        rows = [{'source_type': 'full_text_excerpt'}] * 3
        abstract = synthesis.depth_contract('\\section*{Abstract}\nA supported overview.',
                                            {'kind': 'core', 'heading': '\\section*{Abstract}'}, rows)
        self.assertEqual(abstract['rhetorical_role'], 'abstract')
        self.assertEqual(abstract['suggested_english_words'], [120, 160])
        self.assertFalse(abstract['length_is_acceptance_gate'])
        self.assertEqual(set(abstract['summary_functions']), {'question', 'scope', 'evidence', 'conclusions'})
        normal = synthesis.depth_contract('\\section{Rate learning}\nA supported argument.',
                                          {'kind': 'core', 'heading': '\\section{Rate learning}'}, rows)
        self.assertEqual(normal['suggested_english_words'], [600, 1000])

    def test_abstract_prompts_retain_science_and_exact_review_evidence(self):
        writer, reviewer = synthesis.role_prompts('\\section*{Abstract}')
        self.assertIn('120', writer)
        self.assertIn('160', writer)
        self.assertIn('180', writer)
        self.assertIn('ONE coherent prose paragraph', writer)
        self.assertIn('actual supplied evidence', writer)
        self.assertIn('preserve', writer.lower())
        self.assertIn('passage_ids', reviewer)
        self.assertIn('major', reviewer)
        self.assertNotEqual(writer, synthesis.WRITER)
        self.assertNotEqual(reviewer, synthesis.REVIEWER)
        self.assertEqual(synthesis.role_prompts('\\section{Methods}'), (synthesis.WRITER, synthesis.REVIEWER))


if __name__ == '__main__':
    unittest.main()
