import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path




class TranslationTransportRecoveryTests(unittest.TestCase):
    def fixture(self, root):
        from translation_transport_recovery import translation_wire_binding
        directory = root / 'workflow'
        (directory / 'requests').mkdir(parents=True)
        payload = {'units': [{'id': 'u1', 'text': 'Biomass'}]}
        system, role = 'Translate faithfully', 'writer'
        key = hashlib.sha256(json.dumps([system, payload, role], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        request = {'binding': key, 'system': system, 'payload': payload, 'role': role, 'ids': ['u1'], 'epoch': 1}
        path = directory / 'requests' / (key + '.json')
        path.write_text(json.dumps(request), encoding='utf-8')
        wire = translation_wire_binding(system, payload, role)
        journal_root = root / 'physical'
        (journal_root / 'transport_attempts').mkdir(parents=True)
        rows = []
        for scope in ('logical', 'transport'):
            base = {'request_id': scope, 'scope': scope, 'binding': wire, 'role': role}
            rows += [{**base, 'status': 'STARTED'}, {**base, 'status': 'FAILED',
                'error_type': 'TimeoutError' if scope == 'transport' else 'ProviderCooldown',
                'charge_unknown': True, 'usage': {}, 'provider': 'primary', 'model': 'test:free'}]
        raw = ''.join(json.dumps(row) + '\n' for row in rows).encode()
        (journal_root / 'requests.jsonl').write_bytes(raw)
        (journal_root / 'transport_attempts' / (wire + '.json')).write_text(json.dumps({'total': 1, 'chargeable_or_unknown': 1}))
        state = {'binding': 'source', 'requests': {key: {'status': 'RESERVED', 'applied': False, 'role': role, 'ids': ['u1'], 'epoch': 1}},
            'units': {'u1': {'accepted': False, 'drafts': [key]}}}
        config = {'pending_transport': {'workflow_binding': 'source', 'journal_root': str(journal_root),
            'journal_prefix_bytes': len(raw), 'journal_prefix_sha256': hashlib.sha256(raw).hexdigest(),
            'requests': {key: {'wire_binding': wire, 'request_sha256': hashlib.sha256(path.read_bytes()).hexdigest()}}}}
        return directory, state, key, system, payload, role, ['u1'], config

    def test_only_bound_unknown_transport_can_continue_without_new_reservation(self):
        from translation_transport_recovery import validate_reserved_transport
        with tempfile.TemporaryDirectory() as tmp:
            args = self.fixture(Path(tmp))
            before = json.dumps(args[1], sort_keys=True)
            self.assertTrue(validate_reserved_transport(*args))
            self.assertEqual(json.dumps(args[1], sort_keys=True), before)
            self.assertFalse(validate_reserved_transport(*args[:-1], {}))

    def test_accepted_content_and_exhausted_physical_budget_cannot_resume(self):
        from translation_transport_recovery import validate_reserved_transport
        with tempfile.TemporaryDirectory() as tmp:
            args = self.fixture(Path(tmp))
            args[1]['units']['u1']['accepted'] = True
            with self.assertRaises(ValueError): validate_reserved_transport(*args)
            args[1]['units']['u1']['accepted'] = False
            cfg = args[-1]['pending_transport']; wire = cfg['requests'][args[2]]['wire_binding']
            (Path(cfg['journal_root']) / 'transport_attempts' / (wire + '.json')).write_text(json.dumps({'total': 3, 'chargeable_or_unknown': 3}))
            with self.assertRaises(ValueError): validate_reserved_transport(*args)

    def test_returned_or_changed_request_is_not_resent(self):
        from translation_transport_recovery import validate_reserved_transport
        with tempfile.TemporaryDirectory() as tmp:
            args = list(self.fixture(Path(tmp)))
            args[4] = {'changed': True}
            with self.assertRaises(ValueError): validate_reserved_transport(*args)
        with tempfile.TemporaryDirectory() as tmp:
            args = self.fixture(Path(tmp))
            cfg = args[-1]['pending_transport']; path = Path(cfg['journal_root']) / 'requests.jsonl'
            wire = cfg['requests'][args[2]]['wire_binding']
            base = {'request_id': 'later', 'scope': 'transport', 'binding': wire, 'role': 'writer'}
            with path.open('a') as stream:
                stream.write(json.dumps({**base, 'status': 'STARTED'}) + '\n')
                stream.write(json.dumps({**base, 'status': 'RETURNED', 'usage': {'total_tokens': 4}, 'charge_unknown': False}) + '\n')
            with self.assertRaisesRegex(ValueError, 'returned/charged'): validate_reserved_transport(*args)

    def test_network_cooldown_wait_is_explicit_and_does_not_refund_dispatches(self):
        from provider_errors import ProviderCooldown
        from provider_wait import call_with_provider_wait
        now = [100.0]; calls = []; state = {'rate_limit_dispatches': 2}
        def operation():
            calls.append(now[0])
            if len(calls) == 1: raise ProviderCooldown(125, category='network', dispatch_count=0)
            return 'ok'
        self.assertEqual(call_with_provider_wait(operation, deadline=200, on_wait=lambda row: None,
            retry_state=state, allow_network_wait=True, clock=lambda: now[0],
            sleep=lambda delay: now.__setitem__(0, now[0] + delay)), 'ok')
        self.assertEqual(calls, [100, 125]); self.assertEqual(state['rate_limit_dispatches'], 2)

    def test_account_admission_wait_retains_original_dispatch_budget(self):
        from provider_errors import ProviderCooldown
        from provider_wait import call_with_provider_wait
        now = [100.0]; calls = []; state = {'rate_limit_dispatches': 2}
        def operation():
            calls.append(now[0])
            if len(calls) == 1: raise ProviderCooldown(110, category='account', dispatch_count=0)
            return 'ok'
        self.assertEqual(call_with_provider_wait(operation, deadline=200, on_wait=lambda row: None,
            retry_state=state, allow_network_wait=True, clock=lambda: now[0],
            sleep=lambda delay: now.__setitem__(0, now[0] + delay)), 'ok')
        self.assertEqual(calls, [100, 110]); self.assertEqual(state['rate_limit_dispatches'], 2)


if __name__ == '__main__': unittest.main()
