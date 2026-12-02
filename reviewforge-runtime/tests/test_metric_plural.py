import unittest

from translation_recovery import metric_guard, metric_kind, repair_metric_terms


class MetricPluralTests(unittest.TestCase):
    def test_mixed_fit_rmse_and_training_mse_are_never_globally_rewritten(self):
        source='The figure reports fitted-data RMSEs for four states. MSE is the training objective.'
        candidate='图中给出四个状态的均方根误差（RMSE）；训练目标使用均方误差（MSE）。'
        self.assertIsNone(metric_kind(source))
        self.assertEqual(repair_metric_terms(source,candidate),(candidate,[]))
        self.assertEqual(metric_guard(source,candidate),(True,''))

    def test_plural_full_names_keep_root_and_nonroot_distinct(self):
        self.assertEqual(metric_kind('root mean square errors are reported'),'RMSE')
        self.assertEqual(metric_kind('mean squared errors are reported'),'MSE')
        self.assertIsNone(metric_kind('root mean square errors and mean squared errors'))

    def test_plural_rmse_is_not_detected_as_mse(self):
        self.assertEqual(metric_kind('RMSEs for the states'),'RMSE')
        self.assertFalse(metric_guard('RMSEs for the states','各状态的MSEs')[0])

    def test_unambiguous_plural_wrong_term_is_corrected_before_review(self):
        source='MSEs are reported.'
        candidate='报告均方根误差（RMSEs）。'
        self.assertFalse(metric_guard(source,candidate)[0])
        corrected,edits=repair_metric_terms(source,candidate)
        self.assertEqual(corrected,'报告均方误差（MSEs）。')
        self.assertTrue(edits)


if __name__=='__main__':unittest.main()
