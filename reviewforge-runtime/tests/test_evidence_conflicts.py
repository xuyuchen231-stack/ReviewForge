import tempfile
from pathlib import Path
import unittest

from evidence_conflicts import evidence_records, inspect_text, scoped_records
from study_registry import empty_registry, ingest_card, record_fact_review


def reviewed_registry():
    registry = empty_registry()
    packet = {'citekey': 'paper', 'source_sha256': 'primary',
              'evidence_spans': [{'id': 't1', 'locator': 'Table 1',
                                  'text': 'DS1 fit RMSE 0.1243. One independent 8000 L batch.'}]}
    fields = {
        'quantitative_results': {'outcomes': [{'metric': 'RMSE', 'value': 0.1243, 'unit': 'g/L',
                                                'dataset': 'DS1', 'role': 'fit'}]},
        'sample_size': {'cohorts': [{'cohort_id': 'industrial-run', 'dataset': '8000 L',
                                    'independent_batches': 1}]},
    }
    row = ingest_card(registry, packet, {'fields': {
        key: {'status': 'reported', 'value': value, 'evidence_ids': ['t1']} for key, value in fields.items()}})
    record_fact_review(registry, 'paper', {'facts': [
        {'fact_id': fact_id, 'status': 'pass', 'reason': 'Checked Table 1'}
        for values in row['observations'].values() for fact_id in values]})
    return registry


class EvidenceConflictTests(unittest.TestCase):
    def test_prose_table_and_translation_share_source_records(self):
        records = evidence_records(reviewed_registry())
        text = (r'DS1 fit RMSE 0.1243 \cite{paper}.' + '\n\n'
                + r'Paper \cite{paper} & DS1 fit & RMSE 0.1243 & One independent 8000\,L batch. \\'
                + '\n\n' + r'DS1 拟合 RMSE 为 0.1243。8000\,L 仅一个独立批次 \cite{paper}。')
        report = inspect_text(text, records)
        self.assertFalse(report['conflicts'])
        self.assertEqual(len(report['matched_record_ids']), 2)
        self.assertEqual(len(scoped_records(text, records)), 2)
        self.assertTrue(all(row['locators'] == ['Table 1'] for row in records))

    def test_explicit_conflicts_and_repetition(self):
        records = evidence_records(reviewed_registry())
        for text, kind in [
            (r'DS1 fit MSE 0.1243 \cite{paper}.', 'metric'),
            (r'DS1 独立验证的均方根误差为 0.1243 \cite{paper}。', 'evaluation_role'),
            (r'Four independent 8000\,L batches \cite{paper}.', 'independent_batches'),
        ]:
            with self.subTest(kind=kind):
                self.assertIn(kind, {row['kind'] for row in inspect_text(text, records)['conflicts']})
        repeated = r'One independent 8000 L batch \cite{paper}.'
        report = inspect_text(repeated + '\n\n' + repeated, records)
        self.assertFalse(report['conflicts'])
        self.assertEqual(report['distinct_cohorts'], 1)

    def test_single_dataset_table_can_split_type_and_score_across_columns(self):
        records = evidence_records(reviewed_registry())
        for row, expected in [
            (r'Paper \cite{paper} & DS1 fit & MSE & 0.1243 \\', 'metric'),
            (r'Paper \cite{paper} & DS1 独立验证 & RMSE & 0.1243 \\', 'evaluation_role'),
        ]:
            with self.subTest(expected=expected):
                report = inspect_text(row, records)
                self.assertEqual({issue['kind'] for issue in report['conflicts']}, {expected})

    def test_unattributed_generic_numbers_do_not_match(self):
        records = evidence_records(reviewed_registry())
        self.assertFalse(inspect_text(r'DS1 MSE 0.1243 \cite{other}.', records)['matched_record_ids'])
        self.assertFalse(inspect_text('DS1 MSE 0.1243', records)['conflicts'])


    def test_english_preflight_stops_before_review_calls(self):
        from scientific_quality import review_manuscript
        with tempfile.TemporaryDirectory() as directory:
            result = review_manuscript(r'DS1 fit MSE 0.1243 \cite{paper}.', reviewed_registry(),
                                       lambda *args: self.fail('local conflict requested a reviewer'),
                                       directory)
            self.assertEqual(result['status'], 'NEEDS_REVISION')
            self.assertTrue((Path(directory) / 'evidence_conflicts.json').exists())

    def test_translation_uses_scoped_evidence_and_reuses_approved_receipt(self):
        from translation_pipeline import mask_tex
        from translation_workflow import run_units

        source, saved = mask_tex(r'DS1 fit RMSE 0.1243 \cite{paper}.')
        unit = {'id': 'a', 'source': source, 'saved': saved}
        records = evidence_records(reviewed_registry())
        seen = []

        def call(system, payload, role):
            seen.append(role)
            self.assertEqual([r['metric'] for r in payload['read_only_verified_evidence']], ['RMSE'])
            if role == 'reviewer':
                return 'a 1111 -'
            text = payload['units'][0]['text'].replace('fit', '拟合').replace('.', '。')
            return '<u id="a">' + text + '</u>'

        with tempfile.TemporaryDirectory() as directory:
            run_units([unit], call, directory, 'test', evidence=records)
            self.assertEqual(seen, ['writer', 'reviewer'])
            before = (Path(directory) / 'workflow.json').read_bytes()
            run_units([unit], lambda *args: self.fail('accepted unit was resent'),
                      directory, 'test', evidence=records)
            import json
            previous, current = json.loads(before), json.loads((Path(directory) / 'workflow.json').read_bytes())
            self.assertEqual(previous['requests'], current['requests'])
            self.assertEqual(previous['units']['a']['receipt'], current['units']['a']['receipt'])


if __name__ == '__main__':
    unittest.main()
