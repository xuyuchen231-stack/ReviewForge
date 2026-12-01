import copy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import abstract_source_repair as repair
from synthesis_pipeline import CRITERIA, review_passage_options


class AbstractSourceRepairTests(unittest.TestCase):
    def test_pending_source_finding_vetoes_export_before_compilation(self):
        from autonomous_delivery import deliver_outputs
        with TemporaryDirectory() as folder:
            run=Path(folder);(run/'reports').mkdir()
            (run/'reports/abstract_source_repair.json').write_text('{}',encoding='utf-8')
            with patch.object(repair,'require_actual_source_clearance',side_effect=ValueError('actual source finding open')),patch('reviewforge_v4.compile_tex') as compile_pdf:
                with self.assertRaisesRegex(ValueError,'actual source finding open'):
                    deliver_outputs(run,{}, {'accepted_units':11},None)
                compile_pdf.assert_not_called()

    def fixture(self):
        candidate = '\\section{Abstract}\nThe controller required manual biomass-profile adjustments during model retraining after offline samples became available.'
        conclusion = '\\section{Conclusions}\nLater biomass overestimation required manual corrections during model retraining using offline samples.'
        issue = 'source:unit_001:biomass_methanol_attribution'
        prepared = {'binding_sha256': 'bound', 'candidate': candidate, 'conclusion': conclusion,
                    'issue_id': issue, 'after': 'manual biomass-profile adjustments during model retraining after offline samples became available',
                    'binding': {'candidate_sha256': repair.sha_text(candidate)},
                    'context': {'exact_primary_quotes': [{'id': 'actual-biomass-source'}]}}
        ids = [p['id'] for p in review_passage_options(candidate)]
        cids = [p['id'] for p in review_passage_options(conclusion)]
        verdict = {'accept': True, 'issues': [], 'criteria': {key: {'status': 'pass', 'explanation': 'Actual assessment.', 'passage_ids': ids} for key in CRITERIA},
                   'resolved_issue_ids': [issue], 'resolutions': [{'issue_id': issue, 'explanation': 'Biomass correction grounded.', 'passage_ids': ids}],
                   'source_correction_check': {'status': 'pass', 'issue_id': issue, 'explanation': 'Biomass, not methanol, was overestimated.',
                       'source_quote_ids': ['actual-biomass-source'], 'candidate_passage_ids': ids, 'conclusion_passage_ids': cids}}
        return prepared, verdict

    def test_actual_source_resolution_requires_all_existing_scientific_gates(self):
        prepared, verdict = self.fixture()
        self.assertTrue(repair.validate_abstract_review(verdict, prepared, require_pass=True))
        for change in ('source', 'criteria', 'major', 'identity', 'conclusion'):
            bad = copy.deepcopy(verdict)
            if change == 'source': bad['source_correction_check']['status'] = 'fail'
            if change == 'criteria': bad['criteria']['evidence_scope']['status'] = 'fail'
            if change == 'major': bad['resolved_issue_ids'] = []
            if change == 'identity': bad['source_correction_check']['source_quote_ids'] = ['invented']
            if change == 'conclusion': bad['source_correction_check']['conclusion_passage_ids'] = ['invented']
            with self.subTest(change=change), self.assertRaises(ValueError):
                repair.validate_abstract_review(bad, prepared, require_pass=True)

    def test_mixed_resolution_ids_retain_actual_cross_unit_evidence(self):
        prepared, verdict = self.fixture()
        conclusion_id=review_passage_options(prepared['conclusion'])[0]['id']
        candidate_ids=list(verdict['resolutions'][0]['passage_ids'])
        verdict['resolutions'][0]['passage_ids']=candidate_ids+[conclusion_id]
        self.assertTrue(repair.validate_abstract_review(verdict,prepared,require_pass=True))
        resolution=verdict['resolutions'][0]
        self.assertEqual(resolution['passage_ids'],candidate_ids)
        self.assertEqual(resolution['conclusion_passage_ids'],[conclusion_id])
        self.assertEqual(resolution['conclusion_passages'],[review_passage_options(prepared['conclusion'])[0]['passage']])
        self.assertTrue(repair.validate_abstract_review(verdict,prepared,require_pass=True))

    def test_cross_unit_resolution_rejects_unknown_conflict_and_no_candidate(self):
        prepared, verdict=self.fixture()
        conclusion_id=review_passage_options(prepared['conclusion'])[0]['id']
        for case in ('unknown','all_conclusion','conflict'):
            bad=copy.deepcopy(verdict)
            row=bad['resolutions'][0]
            row['passage_ids']=list(row['passage_ids'])+[conclusion_id]
            if case=='unknown':row['passage_ids'].append('invented')
            if case=='all_conclusion':row['passage_ids']=[conclusion_id]
            if case=='conflict':row['conclusion_passages']=['not the actual conclusion quotation']
            with self.subTest(case=case),self.assertRaises(ValueError):
                repair.validate_abstract_review(bad,prepared,require_pass=True)

    def test_resolution_candidate_quote_must_cover_the_actual_correction(self):
        prepared,verdict=self.fixture()
        prepared['candidate']='\\section{Abstract}\n'+('Unchanged background statement. '*50)+'\n\n'+prepared['after']+'.'
        ids=[row['id'] for row in review_passage_options(prepared['candidate'])]
        self.assertGreater(len(ids),1)
        for row in verdict['criteria'].values():row['passage_ids']=list(ids)
        verdict['source_correction_check']['candidate_passage_ids']=list(ids)
        verdict['resolutions'][0]['passage_ids']=[ids[0]]
        with self.assertRaises(ValueError):repair.validate_abstract_review(verdict,prepared,require_pass=True)

    def test_scientific_negative_never_grants_acceptance(self):
        prepared, verdict = self.fixture()
        verdict.update(accept=False, resolved_issue_ids=[], resolutions=[])
        verdict['source_correction_check']['status'] = 'fail'
        self.assertTrue(repair.validate_abstract_review(verdict, prepared))
        with self.assertRaises(ValueError): repair.validate_abstract_review(verdict, prepared, require_pass=True)


if __name__ == '__main__': unittest.main()
