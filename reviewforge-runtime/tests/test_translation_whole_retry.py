import json
import tempfile
import unittest
from pathlib import Path

from translation_pipeline import mask_tex
from translation_workflow import (
    SLOT_SYSTEM, WRITE_SYSTEM, WHOLE_WRITE_SYSTEM, ORDERED_REPAIR_SYSTEM, assemble_slots, budget_used, pack_unit,
    read_slot_segments, repair_slots, run_units, sha, source_contract,
)


class WholeRetryTests(unittest.TestCase):
    def fixture(self):
        source, saved = mask_tex(
            'The battery uses $a=1$ and $b=2$; losses are $c=3$ while $d=4$ remains fixed.')
        unit = {'id': 'a', 'source': source, 'saved': saved}
        packed = pack_unit(source, saved)
        slots = repair_slots(packed)
        translated = ['该电池使用', '以及', '；损耗为', '，而', '保持不变。']
        rows = [{'id': key, 'text': text} for key, text in zip(slots['editable'], translated)]
        return unit, packed, slots, rows

    def whole(self, packed):
        return ('<u id="a">该电池使用[[0]]以及[[1]]；损耗为[[2]]，而[[3]]保持不变。</u>')

    def test_failed_slot_attempt_uses_complete_ordered_window_second_allowance(self):
        unit, packed, slots, rows = self.fixture()
        seen = []
        def call(system, payload, role):
            seen.append((system, payload, role))
            if role == 'reviewer':
                self.assertEqual(payload['units'][0]['zh'], '该电池使用 $a=1$ 以及 $b=2$；损耗为 $c=3$ ，而 $d=4$ 保持不变。')
                return 'a 1111 -'
            if len([row for row in seen if row[2] == 'writer']) == 1:
                return json.dumps({'segments': rows[:-1]})
            self.assertEqual(system, ORDERED_REPAIR_SYSTEM)
            self.assertNotIn('sequence', payload)
            self.assertEqual(payload['units'][0]['text'], packed['text'])
            self.assertEqual(payload['units'][0]['ordered_sequence'],slots['sequence'])
            self.assertEqual(payload['units'][0]['ordered_editable_spans'],slots['editable'])
            self.assertEqual(payload['units'][0]['requested_ids'],list(slots['editable']))
            return json.dumps({'id':'a','segments':rows})
        with tempfile.TemporaryDirectory() as tmp:
            run_units([unit], call, Path(tmp), 'battery')
            state = json.loads((Path(tmp) / 'workflow.json').read_text(encoding='utf-8'))
            record = state['units']['a']
            self.assertEqual(budget_used(record, 'writer'), 2)
            self.assertEqual(budget_used(record, 'reviewer'), 1)
            self.assertEqual([row[0] for row in seen if row[2] == 'writer'], [WHOLE_WRITE_SYSTEM, ORDERED_REPAIR_SYSTEM])
            run_units([unit], lambda *args: self.fail('accepted unit resent'), Path(tmp), 'battery')

    def test_unknown_slot_does_not_discard_valid_requested_spans(self):
        unit, packed, slots, rows = self.fixture()
        ignored=[]
        good = read_slot_segments(slots, {'segments': rows + [{'id': 's999', 'text': '多余文字'}]},ignored=ignored)
        self.assertEqual(good, {row['id']: row['text'] for row in rows})
        self.assertEqual(ignored,['s999'])

    def test_existing_unapplied_second_slot_cache_keeps_original_envelope(self):
        from translation_source_transition import source_binding, source_snapshot
        unit, packed, slots, rows = self.fixture()
        context = 'battery'
        retained = {row['id']: row['text'] for row in rows[:-1]}
        old_payload = {'context': context, 'sequence': slots['sequence'],
            'requested_ids': [rows[-1]['id']], 'retained_segments': retained,
            'fault_hint': 'Fixed-slot recovery defect: Incomplete editable segment set'}
        key = sha(json.dumps([SLOT_SYSTEM, old_payload, 'writer'], ensure_ascii=False, sort_keys=True))
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / 'requests').mkdir(); (directory / 'responses').mkdir()
            request = {'binding': key, 'system': SLOT_SYSTEM, 'payload': old_payload,
                'role': 'writer', 'ids': ['a'], 'epoch': 1}
            (directory / 'requests' / (key + '.json')).write_text(json.dumps(request), encoding='utf-8')
            (directory / 'responses' / (key + '.json')).write_text(json.dumps({
                'binding': key, 'text': json.dumps({'segments': rows[-1:]+[{'id':'s999','text':'多余文字'}]}), 'finish_reason': None}), encoding='utf-8')
            state = {'binding': source_binding([unit], context), 'source_manifest': source_snapshot([unit], context),
                'started_epoch': 1, 'requests': {key: {'role': 'writer', 'ids': ['a'],
                'status': 'RETURNED', 'applied': False, 'epoch': 1}}, 'units': {'a': {
                'source_sha256': source_contract(unit), 'historical': {}, 'drafts': [], 'reviews': [],
                'recovery_drafts': ['prior-applied-slot', key], 'recovery_reviews': [],
                'accepted': False, 'history': [], 'fixed_slot_recovery': True,
                'partial_slots': retained, 'partial_slots_source_sha256': source_contract(unit),
                'reason': old_payload['fault_hint']}}}
            (directory / 'workflow.json').write_text(json.dumps(state), encoding='utf-8')
            seen = []
            def call(system, payload, role):
                seen.append(role)
                self.assertEqual(role, 'reviewer')
                return 'a 1111 -'
            run_units([unit], call, directory, context)
            after = json.loads((directory / 'workflow.json').read_text(encoding='utf-8'))
            self.assertEqual(seen, ['reviewer'])
            self.assertEqual(after['units']['a']['recovery_drafts'], ['prior-applied-slot', key])
            self.assertEqual(after['units']['a']['history'][0]['ignored_segment_ids'],['s999'])
            self.assertEqual(json.loads((directory / 'requests' / (key + '.json')).read_text(encoding='utf-8')), request)

    def test_whole_fallback_cannot_reorder_atoms_or_add_third_draft(self):
        unit, packed, slots, rows = self.fixture()
        seen = []
        def call(system, payload, role):
            seen.append(role)
            if len(seen) == 1: return json.dumps({'segments': rows[:-1]})
            return self.whole(packed).replace('[[0]]', '[[999]]')
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'unresolved'):
                run_units([unit], call, Path(tmp), 'battery')
            self.assertEqual(seen, ['writer', 'writer'])
            state = json.loads((Path(tmp) / 'workflow.json').read_text(encoding='utf-8'))
            self.assertEqual(budget_used(state['units']['a'], 'writer'), 2)
            with self.assertRaisesRegex(ValueError, 'unresolved'):
                run_units([unit], lambda *args: self.fail('exhausted draft resent'), Path(tmp), 'battery')

    def test_lone_article_can_be_translated_without_renumbering_cached_slots(self):
        source, saved = mask_tex(r'Models $a=1$ and $b=2$ gave $c=3$, a 94.4\% reduction and $d=4$ remained stable.')
        unit = {'id': 'a', 'source': source, 'saved': saved}
        packed = pack_unit(source, saved); slots = repair_slots(packed)
        # A legacy fixed span contains the article. Its sIDs remain unchanged;
        # a full-unit correction can remove the English article naturally.
        self.assertTrue(any('a ' in row.get('literal', '') for row in slots['sequence']))
        events = []
        def call(system, payload, role):
            events.append(role)
            if role == 'reviewer':
                self.assertNotIn(', a ', payload['units'][0]['zh'])
                return 'a 1111 -'
            if system == SLOT_SYSTEM: return '{"segments":[]}'
            return '<u id="a">模型[[0]]和[[1]]得到[[2]]，降低了[[3]][[4]]，而[[5]]保持稳定。</u>'
        with tempfile.TemporaryDirectory() as tmp:
            run_units([unit], call, Path(tmp), 'models')
            state = json.loads((Path(tmp) / 'workflow.json').read_text(encoding='utf-8'))
            self.assertEqual(budget_used(state['units']['a'], 'writer'), 1)
            self.assertEqual(events, ['writer', 'reviewer'])

    def test_exhausted_review_budget_does_not_spend_remaining_writer(self):
        unit, packed, slots, rows = self.fixture()
        seen = []
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'unresolved'):
                run_units([unit], lambda *args: seen.append('called') or 'invalid', Path(tmp), 'battery',
                    historical={'a': {'drafts': 1, 'reviews': 2}})
            self.assertEqual(seen, [])
            state = json.loads((Path(tmp) / 'workflow.json').read_text(encoding='utf-8'))
            self.assertEqual(budget_used(state['units']['a'], 'writer'), 1)
            self.assertEqual(budget_used(state['units']['a'], 'reviewer'), 2)

    def test_negative_full_pair_review_does_not_grant_another_draft(self):
        unit, packed, slots, rows = self.fixture()
        seen = []
        def call(system, payload, role):
            seen.append(role)
            if role == 'reviewer': return 'a 0111 wrong attribution'
            if system == SLOT_SYSTEM: return json.dumps({'segments': rows[:-1]})
            return self.whole(packed)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'unresolved'):
                run_units([unit], call, Path(tmp), 'battery')
            self.assertEqual(seen, ['writer', 'reviewer', 'writer'])
            state = json.loads((Path(tmp) / 'workflow.json').read_text(encoding='utf-8'))
            self.assertFalse(state['units']['a']['accepted'])
            self.assertIn('Same candidate previously rejected',state['units']['a']['reason'])
            self.assertEqual(budget_used(state['units']['a'],'reviewer'),1)
            self.assertTrue(any(r.get('reason')=='wrong attribution' for r in state['units']['a']['history']))


if __name__ == '__main__': unittest.main()
