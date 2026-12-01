import copy
import unittest

from translation_workflow import sha, source_contract


class LocalRepairTests(unittest.TestCase):
    def fixture(self):
        unit = {'id': 'abc', 'source': 'A model predicts biomass.', 'saved': []}
        context = 'fermentation'
        record = {'source_sha256': source_contract(unit), 'accepted': False,
                  'candidate': '旧译文', 'drafts': ['d1', 'd2'], 'reviews': ['r1'],
                  'history': [{'review': 'r1', 'accepted': False}],
                  'rejected_candidate_sha256': sha('旧译文')}
        state = {'binding': 'bound', 'units': {'abc': record}, 'requests': {'r1': {'status': 'RETURNED'}}}
        proposal = {'context_sha256': sha(context), 'workflow_binding': 'bound',
                    'provenance': {'kind': 'app_local_correction', 'author': 'Codex',
                                   'reason': 'Correct actual source-bound translation defect'},
                    'units': {'abc': {'source_sha256': source_contract(unit),
                                     'before_sha256': sha('旧译文'),
                                     'candidate': '模型预测生物量。',
                                     'candidate_sha256': sha('模型预测生物量。')}}}
        return unit, context, state, proposal

    def test_stage_keeps_counters_and_negatives_requires_real_review(self):
        from translation_local_repair import stage_candidates
        unit, context, state, proposal = self.fixture()
        original = copy.deepcopy(state)
        result, audit = stage_candidates([unit], state, context, proposal)
        self.assertEqual(state, original)
        row = result['units']['abc']
        self.assertFalse(row['accepted'])
        self.assertTrue(row['needs_review'])
        self.assertEqual(row['drafts'], ['d1', 'd2'])
        self.assertEqual(row['reviews'], ['r1'])
        self.assertEqual(row['history'][0], original['units']['abc']['history'][0])
        self.assertEqual(row['rejected_candidate_sha256'], sha('旧译文'))
        self.assertNotIn('receipt', row)
        self.assertEqual(audit['new_api_calls'], 0)

    def test_exhausted_review_remains_blocked(self):
        from translation_local_repair import stage_candidates
        unit, context, state, proposal = self.fixture()
        state['units']['abc']['reviews'].append('r2')
        result, audit = stage_candidates([unit], state, context, proposal)
        self.assertFalse(result['units']['abc']['accepted'])
        self.assertFalse(result['units']['abc']['needs_review'])
        self.assertEqual(audit['blocked_review_budget'], ['abc'])

    def test_changed_source_old_candidate_or_passed_unit_refuses(self):
        from translation_local_repair import stage_candidates
        for change in ('source', 'candidate', 'accepted'):
            unit, context, state, proposal = self.fixture()
            if change == 'source': unit['source'] += ' Changed.'
            elif change == 'candidate': state['units']['abc']['candidate'] = 'changed'
            else: state['units']['abc']['accepted'] = True
            with self.assertRaises(ValueError):
                stage_candidates([unit], state, context, proposal)

    def test_structural_omission_or_same_rejected_candidate_refuses(self):
        from translation_local_repair import stage_candidates
        for value in ('This is untranslated.', '旧译文'):
            unit, context, state, proposal = self.fixture()
            proposal['units']['abc'].update(candidate=value, candidate_sha256=sha(value))
            with self.assertRaises(ValueError):
                stage_candidates([unit], state, context, proposal)


if __name__ == '__main__': unittest.main()
