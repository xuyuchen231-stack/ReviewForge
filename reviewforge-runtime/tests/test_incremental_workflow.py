import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

class IncrementalWorkflowTests(unittest.TestCase):
    def test_free_primary_configuration_never_probes_or_constructs_backups(self):
        from incremental_workflow import configure_free_api
        env={'USERPROFILE':str(Path.home()),'RF_API_KEY':'unit-test-placeholder','RF_BASE_URL':'https://tokenharbor.ai/api/v1',
             'RF_WRITER_MODEL':'deepseek-v4.1-flash:free','RF_REVIEWER_MODEL':'deepseek-v4.1-flash:free',
             'RF_FALLBACK_MODEL':'deepseek-v4.1-flash:free'}
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,env,clear=True), \
             patch('incremental_workflow.load_env'),patch('urllib.request.urlopen',side_effect=AssertionError('No probe')):
            api=configure_free_api(Path(tmp)/'unused.env',Path(tmp)/'physical')
            self.assertEqual(api.providers,[])
            self.assertEqual(api.transport_retry_cap,24)
            self.assertEqual(api.transport_retry_root,Path(tmp)/'physical')

    def test_paid_model_is_refused_before_network(self):
        from incremental_workflow import configure_free_api
        env={'USERPROFILE':str(Path.home()),'RF_API_KEY':'unit-test-placeholder','RF_BASE_URL':'https://tokenharbor.ai/api/v1',
             'RF_WRITER_MODEL':'paid-test','RF_REVIEWER_MODEL':'deepseek-v4.1-flash:free',
             'RF_FALLBACK_MODEL':'deepseek-v4.1-flash:free'}
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,env,clear=True), \
             patch('incremental_workflow.load_env'),patch('urllib.request.urlopen',side_effect=AssertionError('No probe')):
            with self.assertRaisesRegex(ValueError,'free models'):
                configure_free_api(Path(tmp)/'unused.env',Path(tmp)/'physical')

    def test_runtime_fingerprint_changes_when_code_changes(self):
        from incremental_workflow import runtime_fingerprint
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);script=root/'worker.py';script.write_text('a=1')
            first=runtime_fingerprint(root);script.write_text('a=2')
            self.assertNotEqual(first,runtime_fingerprint(root))

if __name__=='__main__':unittest.main()
