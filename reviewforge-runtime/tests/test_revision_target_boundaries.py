import unittest
from incremental_revision import _targets


class RevisionTargetBoundaryTests(unittest.TestCase):
    def targets(self, baseline, rows):
        plan = {'version': 1, 'targets': [dict(row, id='edit_'+str(i), unit_id='unit_001',
                scope_reason='Substantive supported revision.', new_evidence_keys=['a'])
                for i, row in enumerate(rows)]}
        return _targets(plan, baseline, {'unit_001': {'body': baseline}},
                        {'studies': [{'citekey': 'a'}]}, [], require_new_citations=False)

    def test_adjacent_paragraphs_do_not_share_blank_separator_as_scientific_text(self):
        before = 'Alpha finding.\n\nBeta finding.\n\n'
        result = self.targets(before, [
            {'before': 'Alpha finding.\n\n', 'after': 'Revised alpha finding.\n\n'},
            {'before': 'Beta finding.\n\n', 'after': 'Revised beta finding.\n\n'}])
        self.assertEqual(len(result), 2)
        self.assertLessEqual(result[0]['source_region'][1], result[1]['source_region'][0])
        assembled = before
        for row in reversed(result):
            assembled = assembled[:row['start']] + row['after'] + assembled[row['end']:]
        self.assertEqual(assembled, 'Revised alpha finding.\n\nRevised beta finding.\n\n')

    def test_subspans_in_one_parent_paragraph_cannot_receive_separate_allowances(self):
        with self.assertRaisesRegex(ValueError, 'share a parent paragraph'):
            self.targets('Alpha finding and beta finding.\n\n', [
                {'before': 'Alpha finding', 'after': 'Revised alpha finding'},
                {'before': 'beta finding', 'after': 'revised beta finding'}])

    def test_insertion_at_paragraph_end_shares_its_original_budget_region(self):
        with self.assertRaisesRegex(ValueError, 'share a parent paragraph'):
            self.targets('Alpha finding.\n\nBeta finding.\n', [
                {'before': 'Alpha', 'after': 'Revised alpha'},
                {'before': '', 'insert_after': 'Alpha finding.', 'after': ' Extra sentence.'}])


if __name__ == '__main__':
    unittest.main()
