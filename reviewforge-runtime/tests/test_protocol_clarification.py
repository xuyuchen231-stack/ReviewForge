import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from incremental_revision import CHECKS, RevisionScope, file_sha, prepare_revision, sha
from reviewforge import atomic_json
from tests.test_incremental_revision import IncrementalRevisionTests
from protocol_clarification import (Clarification, prepare_clarification,
                                    validate_checkpoint_protocol)


class ProtocolClarificationTests(unittest.TestCase):
    def fixture(self, root):
        helper = IncrementalRevisionTests()
        run, auth, plan, evidence = helper.fixture(root)
        quote = 'Carbon C and nitrogen N are equivalent nutrient concentrations in g/L.'
        (run / 'primary.txt').write_text(quote, encoding='utf-8')
        spec = json.loads(plan.read_text())
        spec['targets'][0]['id'] = 'compact_rate_closure'
        spec['targets'][0]['after'] = 'Expanded comparison \\cite{old,new}. Reactor inputs are specified.'
        atomic_json(plan, spec)
        original_auth = json.loads(auth.read_text())
        original_auth['plan_sha256'] = file_sha(plan)
        atomic_json(auth, original_auth)
        scope = prepare_revision(run, auth, plan, evidence)

        def review(system, payload, role):
            if payload.get('review_kind') == 'delta_consistency':
                return json.dumps({'accepted': False, 'checks': {key: True for key in CHECKS},
                                   'issues': ['No blocking issue.'], 'repair_targets': []})
            return helper.review(system, payload, role)
        scope.run(review, repair=False)
        global_record = scope.state['revision_targets']['delta_consistency']
        last = global_record['history'][-1]
        response = json.loads((scope.directory / 'responses' / (last['binding'] + '.json')).read_text())
        proposal = {'prior_review_binding': last['binding'],
                    'prior_candidate_sha256': last['candidate_sha256'],
                    'prior_review': json.loads(response['text']),
                    'caption_target_id': 'compact_rate_closure',
                    'caption_proposal': {'before': 'Reactor inputs',
                        'after': 'Here $C,N$ denote nutrient equivalents. Reactor inputs',
                        'reason': 'Restore the source variable definitions.'},
                    'caption_primary_source': {'path': 'primary.txt', 'sha256': file_sha(run / 'primary.txt'),
                        'quote': quote, 'quote_sha256': sha(quote), 'locator': 'Source state definitions'}}
        proposal_path = root / 'proposal.json'
        atomic_json(proposal_path, proposal)
        authorization = {'version': 1, 'authorization': 'explicit_user_single_protocol_clarification',
                         'user_instruction': 'Append exactly this one clarification; retain old budgets and rejections.',
                         'maximum_new_requests': 1, 'scope_manifest_sha256': file_sha(scope.directory / 'manifest.json'),
                         'proposal_sha256': file_sha(proposal_path)}
        authorization_path = root / 'clarification-authorization.json'
        atomic_json(authorization_path, authorization)
        return scope, authorization_path, proposal_path

    def accepted(self, system, payload, role):
        self.assertEqual(role, 'reviewer')
        return json.dumps({'accepted': True, 'issues': [], 'checks': {key: True for key in CHECKS},
                           'prior_review_binding': payload['prior_review_binding'],
                           'prior_response_sha256': payload['prior_response_sha256'],
                           'candidate_sha256': payload['candidate_sha256'],
                           'caption_check': {'accepted': True, 'source_consistent': True,
                                             'explanation': 'The exact primary excerpt defines both nutrient equivalents.'},
                           'explanation': 'The earlier false flag contradicted its stated nonblocking findings.'})

    def test_actual_pass_appends_one_without_resetting_or_rereviewing(self):
        with tempfile.TemporaryDirectory() as temp:
            scope, auth, proposal = self.fixture(Path(temp))
            original = copy.deepcopy(scope.state)
            old_response = {p.name: p.read_bytes() for p in (scope.directory / 'responses').glob('*.json')}
            grant = prepare_clarification(scope.directory, auth, proposal)
            seen = []
            def call(system, payload, role):
                seen.append(payload)
                self.assertTrue(validate_checkpoint_protocol(grant.scope.state, grant.scope.path,
                    payload, role, grant.scope.manifest['transport_root']))
                return self.accepted(system, payload, role)
            result = grant.run(call)
            self.assertEqual(result['status'], 'model_review_passed')
            self.assertEqual(result['additional_protocol_reviewer_requests'], 1)
            self.assertEqual(len(seen), 1)
            current = RevisionScope(scope.directory)
            self.assertEqual(current.used('delta_consistency', 'reviewer'), 2)
            self.assertEqual(current.state['revision_targets']['delta_consistency']['history'][:-1],
                             original['revision_targets']['delta_consistency']['history'])
            self.assertEqual(current.state['calls'], original['calls'])
            self.assertEqual(current.state['requests_attempted'], original['requests_attempted'])
            self.assertIn('Here $C,N$', Path(result['english']).read_text())
            self.assertTrue(all((scope.directory / 'responses' / name).read_bytes() == raw
                                for name, raw in old_response.items()))
            replay = Clarification(grant.directory).run(lambda *args: self.fail('Completed grant was resent'))
            self.assertEqual(replay, result)

    def test_old_true_checks_never_create_approval_and_false_new_is_spent(self):
        with tempfile.TemporaryDirectory() as temp:
            scope, auth, proposal = self.fixture(Path(temp))
            original = copy.deepcopy(scope.state['revision_targets'])
            grant = prepare_clarification(scope.directory, auth, proposal)
            self.assertFalse(scope.state['revision_targets']['delta_consistency']['accepted'])
            def reject(system, payload, role):
                response = json.loads(self.accepted(system, payload, role))
                response['accepted'] = False
                return json.dumps(response)
            result = grant.run(reject)
            self.assertEqual(result['status'], 'needs_attention')
            self.assertEqual(RevisionScope(scope.directory).state['revision_targets'], original)
            Clarification(grant.directory).run(lambda *args: self.fail('Spent rejection was resent'))

    def test_no_blind_retry_after_unknown_return(self):
        with tempfile.TemporaryDirectory() as temp:
            scope, auth, proposal = self.fixture(Path(temp))
            grant = prepare_clarification(scope.directory, auth, proposal)
            def disconnect(*args):
                raise ConnectionError('connection lost after send')
            with self.assertRaises(ConnectionError):
                grant.run(disconnect)
            with self.assertRaisesRegex(ValueError, 'no blind resend'):
                Clarification(grant.directory).run(lambda *args: self.fail('Unknown request was resent'))

    def test_native_durable_return_recovers_without_another_request(self):
        with tempfile.TemporaryDirectory() as temp:
            scope, auth, proposal = self.fixture(Path(temp))
            grant = prepare_clarification(scope.directory, auth, proposal)
            def lost_return(system, payload, role):
                raw = self.accepted(system, payload, role)
                response = grant.scope.directory / 'api_responses/000205.txt'
                response.parent.mkdir(exist_ok=True)
                response.write_text(raw, encoding='utf-8')
                grant.scope.state['calls'] += 1
                grant.scope.state['requests_attempted'] += 1
                grant.scope.state['last_revision_response'] = {'request_binding': payload['revision_request_binding'],
                    'file': 'api_responses/000205.txt', 'sha256': sha(raw), 'finish_reason': 'stop'}
                grant.scope.save()
                raise ConnectionError('native response was persisted before connection closed')
            result = grant.run(lost_return)
            self.assertEqual(result['status'], 'model_review_passed')
            self.assertEqual(result['cumulative_calls'], scope.state['calls'] + 1)
            self.assertEqual(result['cumulative_requests_attempted'], scope.state['requests_attempted'] + 1)
            Clarification(grant.directory).run(lambda *args: self.fail('Recovered return was resent'))

    def test_windows_translated_native_multiline_response_is_recovered_by_text_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            scope, auth, proposal = self.fixture(Path(temp))
            grant = prepare_clarification(scope.directory, auth, proposal)
            def lost_return(system, payload, role):
                raw = json.dumps(json.loads(self.accepted(system, payload, role)), indent=2)
                response = grant.scope.directory / 'api_responses/000205.txt'
                response.parent.mkdir(exist_ok=True)
                response.write_bytes(raw.replace('\n', '\r\n').encode('utf-8'))
                grant.scope.state['last_revision_response'] = {'request_binding': payload['revision_request_binding'],
                    'file': 'api_responses/000205.txt', 'sha256': sha(raw), 'finish_reason': 'stop'}
                grant.scope.save()
                raise ConnectionError('native multiline response already saved')
            result = grant.run(lost_return)
            self.assertEqual(result['status'], 'model_review_passed')
            saved = json.loads((grant.directory / 'response.json').read_text())
            self.assertEqual(saved['text_sha256'], sha(saved['text']))
            self.assertIn('recovered_native_file_sha256', saved)

    def test_missing_binding_or_caption_verdict_never_passes(self):
        for mutation in ('binding', 'caption', 'truncated', 'invalid_json'):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as temp:
                scope, auth, proposal = self.fixture(Path(temp))
                grant = prepare_clarification(scope.directory, auth, proposal)
                def bad(system, payload, role):
                    value = json.loads(self.accepted(system, payload, role))
                    if mutation == 'binding': value['candidate_sha256'] = '0' * 64
                    if mutation == 'caption': value['caption_check']['source_consistent'] = False
                    if mutation == 'invalid_json': return 'not JSON'
                    return {'text': json.dumps(value), 'finish_reason': 'length' if mutation == 'truncated' else 'stop'}
                self.assertEqual(grant.run(bad)['status'], 'needs_attention')
                self.assertFalse(RevisionScope(scope.directory).state['revision_targets']['delta_consistency']['accepted'])

    def test_authorization_and_one_grant_are_immutable(self):
        with tempfile.TemporaryDirectory() as temp:
            scope, auth, proposal = self.fixture(Path(temp))
            value = json.loads(auth.read_text())
            value['maximum_new_requests'] = 2
            atomic_json(auth, value)
            with self.assertRaisesRegex(ValueError, 'exactly one'):
                prepare_clarification(scope.directory, auth, proposal)
            value['maximum_new_requests'] = 1
            atomic_json(auth, value)
            grant = prepare_clarification(scope.directory, auth, proposal)
            self.assertEqual(prepare_clarification(scope.directory, auth, proposal).directory, grant.directory)
            value['user_instruction'] += ' changed'
            atomic_json(auth, value)
            with self.assertRaisesRegex(ValueError, 'already granted'):
                prepare_clarification(scope.directory, auth, proposal)

    def test_changed_accepted_candidate_blocks_send(self):
        with tempfile.TemporaryDirectory() as temp:
            scope, auth, proposal = self.fixture(Path(temp))
            grant = prepare_clarification(scope.directory, auth, proposal)
            current = RevisionScope(scope.directory)
            target = current.state['revision_targets']['compact_rate_closure']
            target['candidate'] += ' An unreviewed sentence.'
            target['candidate_sha256'] = sha(target['candidate'])
            current.save()
            with self.assertRaisesRegex(ValueError, 'accepted target changed'):
                Clarification(grant.directory).run(lambda *args: self.fail('Changed candidate was sent'))

    def test_native_sender_uses_current_reserved_state_and_dispatch_hook(self):
        from incremental_revision import validate_checkpoint_scope
        with tempfile.TemporaryDirectory() as temp:
            scope, auth, proposal = self.fixture(Path(temp))
            grant = prepare_clarification(scope.directory, auth, proposal)
            class API:
                transport_retry_root = scope.manifest['transport_root']
                last_finish_reason = 'stop'
            def checkpoint(api, state, path, system, payload, role):
                self.assertIs(state, grant.scope.state)
                self.assertTrue(validate_checkpoint_scope(state, path, payload, role, api.transport_retry_root))
                return self.accepted(system, payload, role)
            callback = grant.checkpoint_sender(API())
            with patch('autonomous_review.checkpoint_call', checkpoint):
                result = grant.run(callback)
            self.assertEqual(result['status'], 'model_review_passed')

    def test_appended_receipt_cannot_be_changed_after_actual_pass(self):
        with tempfile.TemporaryDirectory() as temp:
            scope, auth, proposal = self.fixture(Path(temp))
            grant = prepare_clarification(scope.directory, auth, proposal)
            grant.run(self.accepted)
            current = RevisionScope(scope.directory)
            current.state['revision_targets']['delta_consistency']['history'][-1]['review']['explanation'] = 'tampered'
            current.save()
            with self.assertRaisesRegex(ValueError, 'authorized receipt'):
                Clarification(grant.directory)

    def test_durable_grant_result_restores_delivery_entry_point_without_api(self):
        with tempfile.TemporaryDirectory() as temp:
            scope, auth, proposal = self.fixture(Path(temp))
            grant = prepare_clarification(scope.directory, auth, proposal)
            result = grant.run(self.accepted)
            (scope.directory / 'result.json').unlink()
            resumed = Clarification(grant.directory).run(lambda *args: self.fail('Saved pass was resent'))
            self.assertEqual(resumed, result)
            self.assertEqual(json.loads((scope.directory / 'result.json').read_text()), result)
            altered = dict(result, source_sha256='0' * 64)
            atomic_json(scope.directory / 'result.json', altered)
            with self.assertRaisesRegex(ValueError, 'scope result differs'):
                Clarification(grant.directory).run(lambda *args: self.fail('Conflicting result was resent'))


if __name__ == '__main__':
    unittest.main()
