import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from translation_pipeline import TOKEN, mask_tex
from translation_workflow import sha, source_contract

try:
    import translation_receipts
except ImportError:
    translation_receipts = None


class NativeReceiptTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(translation_receipts, 'Native verified receipt archive is missing')
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.directory = Path(self.folder.name) / 'original' / 'archive'
        self.context = 'A synthetic interdisciplinary methods review'

    def unit(self, text='The orbit reaches $r=2$ after 3 hours.', identifier='a', offset=0):
        source, values = mask_tex(text)
        source = TOKEN.sub(lambda m: 'RFPROTECT%06dTOKEN' % (int(m.group()[9:15]) + offset), source)
        return {'id': identifier, 'key': sha(self.context + '\0' + source),
                'source': source, 'saved': ['unused'] * offset + values}

    def candidate(self, unit):
        return (unit['source'].replace('The orbit reaches ', '轨道达到')
                .replace(' after ', '，经过').replace(' hours.', '小时。')
                .replace('The catalyst reaches ', '催化剂达到').replace(' after mixing.', '，混合后。')
                .replace('The estimator has MSE ', '估计器的均方误差为').replace(' under noise.', '，存在噪声时。'))

    @staticmethod
    def restore(unit, text):
        return TOKEN.sub(lambda m: unit['saved'][int(m.group()[9:15])], text)

    @staticmethod
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')

    def event(self, unit, candidate, raw=None, epoch=1, system='Independent review',
              finish='stop', pair_overrides=None):
        pair = {'id': unit['id'], 'en': self.restore(unit, unit['source']),
                'zh': self.restore(unit, candidate)}
        pair.update(pair_overrides or {})
        request = {'system': system, 'payload': {'context': self.context, 'units': [pair]},
                   'role': 'reviewer', 'ids': [pair['id']], 'epoch': epoch}
        binding = sha(json.dumps([request['system'], request['payload'], request['role']],
                                 ensure_ascii=False, sort_keys=True))
        request['binding'] = binding
        self.write(self.directory / 'requests' / (binding + '.json'), request)
        response = {'binding': binding, 'text': raw if raw is not None else pair['id'] + '\t1111\t-',
                    'finish_reason': finish}
        self.write(self.directory / 'responses' / (binding + '.json'), response)
        return binding

    def state(self, unit, candidate, binding):
        proof = {'source_sha256': source_contract(unit), 'context_sha256': sha(self.context),
                 'candidate_sha256': sha(candidate), 'checks': '1111', 'issues': [],
                 'receipt_sha256': binding}
        return {'units': {unit['id']: {'accepted': True, 'source_sha256': source_contract(unit),
                                      'candidate': candidate, 'candidate_sha256': sha(candidate),
                                      'receipt': proof}}, 'requests': {}}

    def export(self, unit=None, raw=None, **event_options):
        unit = unit or self.unit()
        candidate = self.candidate(unit)
        binding = self.event(unit, candidate, raw=raw, **event_options)
        state = self.state(unit, candidate, binding)
        translation_receipts.publish([unit], state, self.context, self.directory)
        return unit, candidate, binding

    def index(self):
        return json.loads((self.directory / 'approved_units.json').read_text(encoding='utf-8'))

    def test_export_and_copy_reuse_exact_science_with_new_token_numbers_and_ids(self):
        examples = [
            ('The orbit reaches $r=2$ after 3 hours.', 'astronomy'),
            ('The catalyst reaches $k=0.4$ after mixing.', 'chemistry'),
            ('The estimator has MSE 0.03 under noise.', 'statistics'),
        ]
        units = [self.unit(text, identifier) for text, identifier in examples]
        state = {'units': {}, 'requests': {}}
        for unit in units:
            candidate = self.candidate(unit)
            binding = self.event(unit, candidate)
            state['units'].update(self.state(unit, candidate, binding)['units'])
        proofs = translation_receipts.publish(units, state, self.context, self.directory)
        self.assertEqual(set(proofs), {'astronomy', 'chemistry', 'statistics'})
        self.assertFalse((self.directory / 'strict_final_audit.json').exists())
        entry = self.index()['units']['astronomy']
        self.assertEqual(entry['en'], 'The orbit reaches $r=2$ after 3 hours.')
        self.assertEqual(entry['zh'], '轨道达到$r=2$，经过3小时。')
        self.assertTrue((self.directory / entry['evidence']['request']).is_file())
        self.assertTrue((self.directory / entry['evidence']['response']).is_file())
        copied = Path(self.folder.name) / 'new-workspace' / 'archive'
        shutil.copytree(self.directory, copied)
        moved = [self.unit(text, 'new' + identifier, offset=17) for text, identifier in examples]
        loaded = translation_receipts.load(moved, self.context, copied)
        self.assertEqual(set(loaded), {'newastronomy', 'newchemistry', 'newstatistics'})
        for unit in moved:
            proof = loaded[unit['id']]
            self.assertEqual(proof['candidate'], self.candidate(unit))
            self.assertEqual(proof['source_sha256'], source_contract(unit))
            self.assertEqual(proof['candidate_sha256'], sha(proof['candidate']))

    def test_workflow_automatically_exports_and_reuses_across_three_workspaces(self):
        from translation_workflow import run_units
        unit = self.unit()
        def call(system, payload, role):
            if role == 'writer':
                return ''.join('<u id="' + row['id'] + '">' +
                               self.candidate({'source': row['text']}) + '</u>'
                               for row in payload['units'])
            return '\n'.join(row['id'] + ' 1111 -' for row in payload['units'])
        first = run_units([unit], call, self.directory, self.context)
        self.assertEqual(first['a'], self.candidate(unit))
        self.assertTrue((self.directory / 'approved_units.json').is_file())
        receiving = Path(self.folder.name) / 'receiving' / 'workflow'
        imported = self.unit(identifier='b', offset=11)
        forbidden = lambda *args: self.fail('Verified translation made a new API request')
        second = run_units([imported], forbidden, receiving, self.context,
                           recovery={'native_archives': [str(self.directory)]})
        self.assertEqual(second['b'], self.candidate(imported))
        third_unit = self.unit(identifier='c', offset=24)
        third = run_units([third_unit], forbidden, Path(self.folder.name) / 'third' / 'workflow',
                          self.context, recovery={'native_archives': [str(receiving)]})
        self.assertEqual(third['c'], self.candidate(third_unit))

    def test_changed_quantity_or_context_has_no_matching_proof(self):
        unit, _, _ = self.export()
        changed = self.unit('The orbit reaches $r=20$ after 3 hours.')
        self.assertEqual(translation_receipts.load([changed], self.context, self.directory), {})
        self.assertEqual(translation_receipts.load([unit], 'another context', self.directory), {})

    def test_accepted_flag_and_legacy_receipt_cannot_fabricate_native_pass(self):
        unit = self.unit()
        state = self.state(unit, self.candidate(unit), 'legacy-audit')
        self.assertEqual(translation_receipts.publish([unit], state, self.context, self.directory), {})
        self.assertEqual(self.index()['units'], {})

    def test_old_native_request_without_bound_context_is_omitted(self):
        unit = self.unit()
        candidate = self.candidate(unit)
        binding = self.event(unit, candidate)
        path = self.directory / 'requests' / (binding + '.json')
        request = json.loads(path.read_text(encoding='utf-8'))
        request['payload'].pop('context')
        old_binding = sha(json.dumps([request['system'], request['payload'], request['role']],
                                     ensure_ascii=False, sort_keys=True))
        request['binding'] = old_binding
        path.unlink()
        self.write(path.with_name(old_binding + '.json'), request)
        self.write(self.directory / 'responses' / (old_binding + '.json'),
                   {'binding': old_binding, 'text': 'a 1111 -', 'finish_reason': 'stop'})
        result = translation_receipts.publish([unit], self.state(unit, candidate, old_binding),
                                             self.context, self.directory)
        self.assertEqual(result, {})
        self.assertEqual(self.index()['units'], {})

    def test_negative_missing_conflicting_and_truncated_reviews_are_never_published(self):
        for raw, finish in [('a 1011 lost scope', 'stop'), ('a 111 -', 'stop'),
                            ('a 1111 -\na 0000 changed meaning', 'stop'),
                            ('a 1111 -', 'length')]:
            with self.subTest(raw=raw, finish=finish):
                unit = self.unit()
                candidate = self.candidate(unit)
                binding = self.event(unit, candidate, raw=raw, finish=finish)
                with self.assertRaises(ValueError):
                    translation_receipts.publish([unit], self.state(unit, candidate, binding),
                                                 self.context, self.directory)

    def test_json_four_boolean_checks_are_reparsed_from_saved_response(self):
        row = {'id': 'a', 'meaning_preserved': True, 'no_omissions': True,
               'quantities_preserved': True, 'uncertainty_preserved': True, 'issues': []}
        unit, _, _ = self.export(raw=json.dumps({'units': [row]}))
        self.assertIn('a', translation_receipts.load([unit], self.context, self.directory))

    def test_request_source_and_candidate_must_match_exactly(self):
        for overrides in [{'en': 'Unrelated approved English.'}, {'zh': '另一译文。'}]:
            with self.subTest(overrides=overrides):
                unit = self.unit()
                candidate = self.candidate(unit)
                binding = self.event(unit, candidate, pair_overrides=overrides)
                with self.assertRaises(ValueError):
                    translation_receipts.publish([unit], self.state(unit, candidate, binding),
                                                 self.context, self.directory)

    def test_archive_candidate_and_protected_values_cannot_be_tampered(self):
        unit, _, _ = self.export()
        original = self.index()
        for mutate in [lambda row: row.update(candidate='伪造译文。'),
                       lambda row: row.update(zh='另一译文。'),
                       lambda row: row['protected_values'][0].update(value='$r=200$')]:
            with self.subTest(mutation=mutate):
                changed = copy.deepcopy(original)
                mutate(changed['units']['a'])
                self.write(self.directory / 'approved_units.json', changed)
                with self.assertRaises(ValueError):
                    translation_receipts.load([unit], self.context, self.directory)
        self.write(self.directory / 'approved_units.json', original)

    def test_saved_request_response_and_binding_tampering_is_rejected(self):
        unit, _, binding = self.export()
        for kind in ['requests', 'responses']:
            path = self.directory / kind / (binding + '.json')
            original = path.read_bytes()
            changed = json.loads(original)
            changed['binding'] = '0' * 64
            self.write(path, changed)
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                translation_receipts.load([unit], self.context, self.directory)
            path.write_bytes(original)

    def test_response_text_and_index_context_cannot_relabel_an_approval(self):
        unit, _, binding = self.export()
        path = self.directory / 'responses' / (binding + '.json')
        response = json.loads(path.read_text(encoding='utf-8'))
        response['text'] = 'a 1110 omitted limitation'
        self.write(path, response)
        with self.assertRaises(ValueError):
            translation_receipts.load([unit], self.context, self.directory)
        self.export()
        archive = self.index()
        archive['context'] = 'relabeled context'
        archive['context_sha256'] = sha(archive['context'])
        archive['units']['a']['context_sha256'] = sha(archive['context'])
        self.write(self.directory / 'approved_units.json', archive)
        with self.assertRaises(ValueError):
            translation_receipts.load([unit], archive['context'], self.directory)

    def test_later_same_pair_negative_even_with_new_id_blocks_reuse(self):
        unit, candidate, _ = self.export()
        later = dict(unit, id='later')
        self.event(later, candidate, raw='later 1101 lost quantity', epoch=2, system='Second review')
        with self.assertRaises(ValueError):
            translation_receipts.load([unit], self.context, self.directory)

    def test_receiving_workspace_later_negative_blocks_archive_positive(self):
        unit, candidate, _ = self.export()
        archive = self.directory
        current = Path(self.folder.name) / 'receiving' / 'workflow'
        self.directory = current
        self.event(unit, candidate, raw='a 1110 lost qualification', epoch=2)
        self.directory = archive
        with self.assertRaises(ValueError):
            translation_receipts.load([unit], self.context, archive, current_directory=current)
        self.directory = current
        self.event(unit, candidate, epoch=3)
        self.directory = archive
        self.assertIn('a', translation_receipts.load([unit], self.context, archive,
                                                   current_directory=current))

    def test_context_tampering_cannot_hide_later_negative_review(self):
        unit, candidate, _ = self.export()
        binding = self.event(unit, candidate, raw='a 1110 lost scope', epoch=2, system='Later negative')
        path = self.directory / 'requests' / (binding + '.json')
        request = json.loads(path.read_text(encoding='utf-8'))
        request['payload']['context'] = 'tampered context'
        self.write(path, request)
        with self.assertRaises(ValueError):
            translation_receipts.load([unit], self.context, self.directory)

    def test_one_review_batch_can_approve_identical_pairs_with_distinct_ids(self):
        first = self.unit()
        second = self.unit(identifier='b', offset=12)
        candidate = self.candidate(first)
        binding = self.event(first, candidate)
        path = self.directory / 'requests' / (binding + '.json')
        request = json.loads(path.read_text(encoding='utf-8'))
        request['payload']['units'].append({'id': 'b', 'en': self.restore(second, second['source']),
                                            'zh': self.restore(second, self.candidate(second))})
        request['ids'].append('b')
        new_binding = sha(json.dumps([request['system'], request['payload'], request['role']],
                                     ensure_ascii=False, sort_keys=True))
        request['binding'] = new_binding
        path.unlink()
        self.write(path.with_name(new_binding + '.json'), request)
        self.write(self.directory / 'responses' / (new_binding + '.json'),
                   {'binding': new_binding, 'text': 'a 1111 -\nb 1111 -', 'finish_reason': 'stop'})
        state = self.state(first, candidate, new_binding)
        state['units'].update(self.state(second, self.candidate(second), new_binding)['units'])
        self.assertEqual(set(translation_receipts.publish([first, second], state, self.context,
                                                         self.directory)), {'a', 'b'})

    def test_verified_evidence_can_be_republished_through_another_workspace(self):
        original, _, _ = self.export()
        imported = self.unit(identifier='b', offset=11)
        proof = translation_receipts.load([imported], self.context, self.directory)['b']
        receiving = Path(self.folder.name) / 'receiving' / 'workflow'
        copied = translation_receipts.copy_evidence(proof, receiving)
        state = self.state(imported, proof['candidate'], proof['receipt_sha256'])
        state['units']['b']['receipt'] = copied
        translation_receipts.publish([imported], state, self.context, receiving)
        final = self.unit(identifier='c', offset=24)
        loaded = translation_receipts.load([final], self.context, receiving)
        self.assertEqual(loaded['c']['candidate'], self.candidate(final))
        self.assertEqual(loaded['c']['source_sha256'], source_contract(final))
        request = Path(loaded['c']['evidence']['request'])
        self.assertEqual(request.parent.parent, receiving)
        self.assertEqual(json.loads(request.read_text(encoding='utf-8'))['epoch'], 1)
        self.assertEqual(self.restore(original, self.candidate(original)),
                         self.restore(final, loaded['c']['candidate']))

    def test_evidence_copy_rejects_changed_source_files_and_conflicting_target(self):
        unit, _, binding = self.export()
        proof = translation_receipts.load([unit], self.context, self.directory)['a']
        receiving = Path(self.folder.name) / 'receiving'
        translation_receipts.copy_evidence(proof, receiving)
        target = receiving / 'responses' / (binding + '.json')
        target.write_text('{}', encoding='utf-8')
        with self.assertRaises(ValueError):
            translation_receipts.copy_evidence(proof, receiving)
        source = Path(proof['evidence']['response'])
        source.write_text('{}', encoding='utf-8')
        with self.assertRaises(ValueError):
            translation_receipts.copy_evidence(proof, Path(self.folder.name) / 'other')

    def test_new_approved_candidate_can_replace_an_obsolete_rejected_index_entry(self):
        unit, candidate, _ = self.export()
        self.event(unit, candidate, raw='a 1110 lost qualification', epoch=2, system='Old pair rejected')
        replacement = candidate.replace('轨道达到', '轨道半径达到')
        binding = self.event(unit, replacement, epoch=3, system='Replacement approved')
        proofs = translation_receipts.publish([unit], self.state(unit, replacement, binding),
                                             self.context, self.directory)
        self.assertEqual(proofs['a']['candidate'], replacement)

    def test_later_unresolved_or_conflicting_review_blocks_reuse(self):
        unit, candidate, _ = self.export()
        for raw in ['unparseable decision', 'a 1111 -\na 1110 lost qualification']:
            with self.subTest(raw=raw):
                self.event(unit, candidate, raw=raw, epoch=2, system='Later unresolved review')
                with self.assertRaises(ValueError):
                    translation_receipts.load([unit], self.context, self.directory)

    def test_pending_later_response_and_simultaneous_negative_are_not_passes(self):
        unit, candidate, _ = self.export()
        binding = self.event(unit, candidate, epoch=2, system='Pending review')
        (self.directory / 'responses' / (binding + '.json')).unlink()
        with self.assertRaises(ValueError):
            translation_receipts.load([unit], self.context, self.directory)
        self.write(self.directory / 'responses' / (binding + '.json'),
                   {'binding': binding, 'text': 'a 1111 -', 'finish_reason': 'stop'})
        self.event(unit, candidate, raw='a 1101 quantity changed', epoch=2,
                   system='Simultaneous negative review')
        with self.assertRaises(ValueError):
            translation_receipts.load([unit], self.context, self.directory)

    def test_earlier_negative_and_different_pair_negative_do_not_block(self):
        unit, candidate, _ = self.export()
        self.event(unit, candidate, raw='a 1110 lost qualification', epoch=0.5, system='Earlier review')
        self.event(unit, candidate, raw='a 0000 wrong candidate', epoch=2,
                   system='Other pair review', pair_overrides={'zh': '另一译文。'})
        self.assertIn('a', translation_receipts.load([unit], self.context, self.directory))

    def test_missing_archive_returns_no_proofs(self):
        self.assertEqual(translation_receipts.load([self.unit()], self.context, self.directory), {})


    def test_later_negative_in_another_registered_archive_blocks_reuse(self):
        from translation_workflow import run_units
        unit,candidate,_=self.export();first=self.directory
        self.directory=Path(self.folder.name)/'later';self.event(unit,candidate,raw='a 1110 lost scope',epoch=2,system='Later review')
        later=self.directory;self.directory=first
        with self.assertRaises(ValueError):
            run_units([unit],lambda *args:self.fail('Negative archive ignored'),Path(self.folder.name)/'target',self.context,recovery={'native_archives':[str(first),str(later)]})

    def test_explicit_rejection_revokes_existing_same_candidate_approval(self):
        from translation_workflow import run_units
        unit,candidate,_=self.export();proof=translation_receipts.load([unit],self.context,self.directory)[unit['id']]
        unit['prior']=proof;target=Path(self.folder.name)/'target'
        run_units([unit],lambda *args:self.fail('Prior approval resent'),target,self.context,historical={unit['id']:{'drafts':2,'reviews':2}})
        unit['rejected']={'candidate':candidate,'reason':'Known omitted scope','receipt_sha256':'authoritative-negative'}
        with self.assertRaises(ValueError):run_units([unit],lambda *args:self.fail('New grant after rejection'),target,self.context,recovery={'native_archives':[str(self.directory)]})
        state=json.loads((target/'workflow.json').read_text(encoding='utf-8'));self.assertFalse(state['units'][unit['id']]['accepted'])

if __name__ == '__main__':
    unittest.main()
