import json
import tempfile
import unittest
from pathlib import Path

from translation_pipeline import TOKEN, mask_tex
from translation_workflow import budget_used, run_units, sha


class SourceTransitionTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.directory = Path(self.folder.name) / 'workflow'
        self.context = 'Original scientific scope'

    def unit(self, text='Growth increases.', identifier='a', offset=0):
        source, saved = mask_tex(text)
        source = TOKEN.sub(lambda m: 'RFPROTECT%06dTOKEN' %
                           (int(m.group()[9:15]) + offset), source)
        return {'id': identifier, 'source': source, 'saved': ['unused'] * offset + saved}

    def state(self):
        return json.loads((self.directory / 'workflow.json').read_text(encoding='utf-8'))

    def interrupted(self, units, historical=None):
        def pre_http_failure(*args):
            raise OSError('Guard stopped before HTTP; reservation remains spent')
        with self.assertRaises(OSError):
            run_units(units, pre_http_failure, self.directory, self.context, historical=historical)
        return (self.directory / 'workflow.json').read_bytes()

    def transition(self, previous, current, context=None, historical=None):
        def forbidden(*args):
            self.fail('Offline source transition attempted an API call')
        with self.assertRaisesRegex(ValueError, 'deadline|unresolved'):
            run_units(current, forbidden, self.directory, context or self.context,
                      historical=historical, deadline=0,
                      recovery={'source_transition': {'previous_units': previous,
                                                      'previous_context': self.context}})
        return self.state()

    def test_explicit_revision_archives_and_charges_pre_http_reservation(self):
        old = self.unit()
        original = self.interrupted([old])
        new = self.unit('Growth decreases.', 'b')
        state = self.transition([old], [new])
        record = state['units']['b']
        self.assertEqual(budget_used(record, 'writer'), 1)
        self.assertEqual(budget_used(record, 'reviewer'), 0)
        self.assertFalse(record['accepted'])
        self.assertNotIn('candidate', record)
        self.assertEqual(len(state['requests']), 1)
        self.assertEqual(next(iter(state['requests'].values()))['status'], 'RESERVED')
        archive = Path(state['source_transition']['archive'])
        self.assertEqual((archive / 'workflow.json').read_bytes(), original)
        self.assertEqual(len(list((archive / 'requests').glob('*.json'))), 1)
        self.assertTrue((archive / 'source_manifest.json').is_file())

        seen = []
        def invalid(system, payload, role):
            seen.append(payload)
            return 'invalid'
        with self.assertRaisesRegex(ValueError, 'unresolved'):
            run_units([new], invalid, self.directory, self.context)
        self.assertEqual(len(seen), 1)
        self.assertEqual(budget_used(self.state()['units']['b'], 'writer'), 2)
        self.assertEqual(seen[0]['source_revision_binding'], state['binding'])

    def test_same_failed_unit_in_new_document_uses_only_its_remaining_attempt(self):
        old = self.unit()
        self.interrupted([old])
        added = self.unit('Product increases.', 'b')
        self.transition([old], [old, added])
        seen = []
        with self.assertRaisesRegex(ValueError, 'unresolved'):
            run_units([old, added], lambda s, p, r: seen.append(r) or 'invalid',
                      self.directory, self.context)
        self.assertEqual(seen, ['writer'])
        for record in self.state()['units'].values():
            self.assertEqual(budget_used(record, 'writer'), 2)

    def test_reservation_missing_from_counter_is_charged_above_numeric_history(self):
        old = self.unit()
        self.interrupted([old], historical={'a': {'drafts': 1}})
        state = self.state()
        state['units']['a']['drafts'] = []
        (self.directory / 'workflow.json').write_text(json.dumps(state), encoding='utf-8')
        changed = self.unit('Growth decreases.', 'b')
        state = self.transition([old], [changed])
        self.assertEqual(budget_used(state['units']['b'], 'writer'), 2)

    def test_missing_or_tampered_old_source_cannot_change_existing_state(self):
        old = self.unit()
        original = self.interrupted([old])
        new = self.unit('Growth decreases.', 'b')
        for recovery in [None, {'source_transition': {'previous_units': [new],
                                                      'previous_context': self.context}}]:
            with self.subTest(recovery=recovery), self.assertRaises(ValueError):
                run_units([new], lambda *a: self.fail('Invalid transition sent'),
                          self.directory, self.context, recovery=recovery)
            self.assertEqual((self.directory / 'workflow.json').read_bytes(), original)
        self.assertFalse((self.directory / 'source_archives').exists())

    def test_split_merge_and_later_revision_keep_ordinary_and_recovery_history(self):
        old = self.unit()
        self.interrupted([old], historical={'a': {'reviews': 1, 'recovery_drafts': 1}})
        left = self.unit('Growth decreases.', 'b')
        right = self.unit('Product increases.', 'c')
        state = self.transition([old], [left, right])
        for record in state['units'].values():
            self.assertEqual(budget_used(record, 'writer'), 2)
            self.assertEqual(budget_used(record, 'reviewer'), 1)
        merged = self.unit('Growth decreases and product increases.', 'd')
        state = self.transition([left, right], [merged])
        self.assertGreaterEqual(budget_used(state['units']['d'], 'writer'), 2)
        self.assertGreaterEqual(budget_used(state['units']['d'], 'reviewer'), 1)
        self.assertEqual(len(list((self.directory / 'source_archives').iterdir())), 2)

    def test_merge_deduplicates_one_shared_batch_but_keeps_independent_calls(self):
        left = self.unit(identifier='a')
        right = self.unit('Product increases.', 'b')
        self.interrupted([left, right])
        merged = self.unit('Growth and product decrease.', 'c')
        state = self.transition([left, right], [merged])
        self.assertEqual(budget_used(state['units']['c'], 'writer'), 1)
        split = [self.unit('Growth falls.', 'd'), self.unit('Product falls.', 'e')]
        self.transition([merged], split)
        state = self.transition(split, [self.unit('Both outcomes fall.', 'f')])
        self.assertEqual(budget_used(state['units']['f'], 'writer'), 1)

        self.directory = Path(self.folder.name) / 'independent'
        self.interrupted([left, right])
        state = self.state()
        original_key = next(iter(state['requests']))
        original_request = json.loads((self.directory / 'requests' / (original_key + '.json')).read_text(encoding='utf-8'))
        request = dict(original_request, payload=dict(original_request['payload'], diagnostic='independent try'), ids=['b'])
        key = sha(json.dumps([request['system'], request['payload'], request['role']], ensure_ascii=False, sort_keys=True))
        request['binding'] = key
        (self.directory / 'requests' / (key + '.json')).write_text(json.dumps(request), encoding='utf-8')
        state['requests'][key] = dict(state['requests'][original_key], ids=['b'])
        state['units']['b']['drafts'] = [key]
        # Keep the first reservation with its original pair as additional real
        # expenditure: there are two distinct bindings, regardless of batching.
        (self.directory / 'workflow.json').write_text(json.dumps(state), encoding='utf-8')
        state = self.transition([left, right], [merged])
        self.assertEqual(budget_used(state['units']['c'], 'writer'), 2)

    def test_native_pass_survives_only_exact_source_values_and_context(self):
        old = self.unit('Growth $x=1$ increases.')
        def good(system, payload, role):
            if role == 'writer':
                return ''.join('<u id="' + u['id'] + '">' +
                               u['text'].replace('Growth', '生长').replace('increases.', '增加。') +
                               '</u>' for u in payload['units'])
            return '\n'.join(u['id'] + ' 1111 -' for u in payload['units'])
        run_units([old], good, self.directory, self.context)
        moved = self.unit('Growth $x=1$ increases.', 'b', offset=8)
        result = run_units([moved], lambda *a: self.fail('Exact native pass resent'),
                           self.directory, self.context,
                           recovery={'source_transition': {'previous_units': [old],
                                                          'previous_context': self.context}})
        self.assertEqual(result['b'], moved['source'].replace('Growth', '生长').replace('increases.', '增加。'))
        self.assertEqual(budget_used(self.state()['units']['b'], 'writer'), 1)
        changed = self.unit('Growth $x=2$ increases.', 'c', offset=11)
        state = self.transition([moved], [changed], context='Changed scientific scope')
        self.assertFalse(state['units']['c']['accepted'])
        self.assertNotIn('receipt', state['units']['c'])
        self.assertEqual(budget_used(state['units']['c'], 'writer'), 1)
        self.assertEqual(budget_used(state['units']['c'], 'reviewer'), 1)

    def test_accepted_flag_without_native_evidence_is_not_carried(self):
        old = self.unit()
        self.interrupted([old])
        path = self.directory / 'workflow.json'
        state = self.state()
        state['units']['a'].update(accepted=True, candidate='生长增加。',
                                  receipt={'checks': '1111', 'receipt_sha256': sha('fake')})
        path.write_text(json.dumps(state), encoding='utf-8')
        moved = self.unit(identifier='b')
        state = self.transition([old], [moved])
        self.assertFalse(state['units']['b']['accepted'])
        self.assertNotIn('candidate', state['units']['b'])


if __name__ == '__main__':
    unittest.main()
