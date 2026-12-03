import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fresh_launcher as launcher


class FreshLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.lit=self.root/'papers.txt';self.lit.write_text('10.1234/source',encoding='utf-8')
        self.env=self.root/'local.env';self.env.write_text('PRIVATE_CONFIG=do-not-copy',encoding='utf-8')
    def tearDown(self):self.temp.cleanup()
    def prepare(self):return launcher.prepare(self.root/'job','Hybrid fermentation',[self.lit],env_file=self.env)
    def test_freezes_code_and_worker_without_network_or_secrets(self):
        result=self.prepare()
        self.assertEqual(result['status'],'PREPARED')
        worker=Path(result['worker_script']);self.assertTrue(worker.is_file())
        self.assertTrue((worker.parent/'source/reviewforge-runtime/fresh_preparation.py').is_file())
        self.assertTrue((worker.parent/'source/reviewforge-runtime/resources/portable_fonts_manifest.json').is_file())
        self.assertEqual(list(worker.parent.rglob('*.env')),[])
        self.assertEqual(result['network_calls'],0)
    def test_resume_reuses_exact_worker_and_preserves_budget(self):
        first=self.prepare();budget=Path(first['launch_directory'])/'budget.txt';budget.write_text('used=7')
        self.assertEqual(first,self.prepare());self.assertEqual(budget.read_text(),'used=7')
    def test_changed_input_or_topic_is_rejected_not_reset(self):
        self.prepare();self.lit.write_text('changed')
        with self.assertRaisesRegex(ValueError,'input.*changed'):self.prepare()
    def test_running_worker_not_duplicated(self):
        result=self.prepare()
        with patch.object(launcher,'worker_is_active',return_value=True):
            self.assertEqual(self.prepare()['status'],'RUNNING')
    def test_completed_native_result_is_verified_before_returning_outputs_without_worker(self):
        prepared=self.prepare();launch=Path(prepared['launch_directory'])
        (launch/'status.json').write_text(json.dumps({'final_delivery_complete':True}),encoding='utf-8')
        verified={'final_delivery_complete':True,'delivery':{'files':{'Review_EN_Final.pdf':{'path':'verified-en'},
                  'Review_ZH_Final.pdf':{'path':'verified-zh'},'Overleaf_EN_ZH_Final.zip':{'path':'verified-source'}}}}
        with patch('fresh_review.status',return_value=verified) as check:
            result=self.prepare()
        self.assertEqual(result['status'],'COMPLETED')
        self.assertEqual(result['outputs']['Review_EN_Final.pdf'],'verified-en');check.assert_called_once()
    def test_genuine_fresh_run_calls_research_then_native_controller(self):
        prepared=self.prepare();ws=Path(prepared['launch_directory'])/'workspace';ws.mkdir()
        with patch('fresh_preparation.prepare',return_value={'status':'PREPARED_UNACCEPTED','workspace':str(ws)}) as research, \
             patch.dict('sys.modules',{'fresh_review':type('Fake',(),{'run':staticmethod(lambda *a,**k:{'status':'completed'})})}):
            result=launcher.run_prepared(prepared['launch_directory'])
        self.assertEqual(result['status'],'completed');self.assertEqual(research.call_count,1)
    def test_evidence_blocker_does_not_construct_provider_or_write_fake_completion(self):
        prepared=self.prepare()
        with patch('fresh_preparation.prepare',return_value={'status':'BLOCKED_EVIDENCE_COVERAGE','workspace':'missing'}):
            result=launcher.run_prepared(prepared['launch_directory'])
        self.assertEqual(result['status'],'BLOCKED_EVIDENCE_COVERAGE')
        self.assertFalse((Path(prepared['launch_directory'])/'final_delivery_record.json').exists())
    def test_research_cooldown_waits_in_same_worker_before_original_checkpoint_resume(self):
        from research_wait import ResearchCooldown
        prepared=self.prepare();ws=Path(prepared['launch_directory'])/'workspace';ws.mkdir()
        with patch('fresh_preparation.prepare',side_effect=[ResearchCooldown(1000),{'status':'PREPARED_UNACCEPTED','workspace':str(ws)}]) as research, \
             patch('research_wait.wait_until') as wait, \
             patch.dict('sys.modules',{'fresh_review':type('Fake',(),{'run':staticmethod(lambda *a,**k:{'status':'completed'})})}):
            result=launcher.run_prepared(prepared['launch_directory'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(research.call_count,2);wait.assert_called_once()


if __name__=='__main__':unittest.main()
