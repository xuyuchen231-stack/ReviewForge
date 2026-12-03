import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from reviewforge import atomic_json


class StandaloneLauncherTests(unittest.TestCase):
    def fixture(self,folder,complete=False):
        root=Path(folder);job=root/'prepared';job.mkdir();scope=root/'scope';scope.mkdir()
        (scope/'output').mkdir();(scope/'manifest.json').write_text('{}');(scope/'result.json').write_text('{}')
        (scope/'output/review_en.tex').write_text('approved science')
        (scope/'autonomous_state.json').write_text('{}')
        delivery=root/'delivery';(delivery/'publication').mkdir(parents=True);(delivery/'reports/bilingual_workflow').mkdir(parents=True)
        (delivery/'manifest.json').write_text('{}');(delivery/'publication_english.tex').write_text('English')
        (delivery/'publication/review_zh.tex').write_text('中文',encoding='utf-8')
        atomic_json(delivery/'reports/bilingual_workflow/workflow.json',{'status':'PASS','unresolved':[],'units':{'a':{'accepted':True}}})
        manifest={'version':1,'scope_directory':str(scope),'scope_binding':'scope-binding',
                  'scope_manifest_sha256':self.sha(scope/'manifest.json'),'inputs':{},'env_file':str(root/'private.env'),
                  'runtime_files':{'old.py':'old'},'parent_modified':False,'paid_models':False,'shutdown':False,'email':False}
        atomic_json(job/'job.json',manifest)
        fake_scope=type('Scope',(),{})();fake_scope.directory=scope;fake_scope.manifest={'scope_binding':'scope-binding'}
        fake_scope.state={'status':'model_review_passed'}
        fake_delivery=type('Delivery',(),{})();fake_delivery.directory=delivery
        fake_delivery.manifest={'scope_directory':str(scope),'scope_binding':'scope-binding'}
        fake_delivery.verify=lambda:fake_scope
        profile={'version':1,'prepared_job':str(job),'delivery_directory':str(delivery)}
        if complete:
            import fitz
            files={}
            for lang in ['en','zh']:
                path=root/f'Review_{lang.upper()}_Final.pdf';pdf=fitz.open();pdf.new_page();pdf.save(path);pdf.close()
                files[path.name]={'path':str(path),'sha256':self.sha(path)}
            path=root/'Overleaf_EN_ZH_Final.zip'
            with zipfile.ZipFile(path,'w') as z:z.writestr('review_en.tex','en');z.writestr('review_zh.tex','zh')
            files[path.name]={'path':str(path),'sha256':self.sha(path)}
            record=root/'final_delivery_record.json'
            export_binding='c'*64
            atomic_json(record,{'status':'FINAL_ARTIFACTS_VERIFIED','scope_binding':'scope-binding','files':files,'export_binding':export_binding,
                'pdf_pages':{'en':1,'zh':1},'translation':{'units':1,'accepted':1,'unresolved':[]},
                'scientific_scope':{'all_actual_gates_passed':True},'visual_inspection':{'status':'PASS'}})
            packing=delivery/'portable_exports'/export_binding[:24]/'packaging_verification.json'
            atomic_json(packing,{'binding':export_binding,'native_source_sha256':{
                'en':self.sha(delivery/'publication_english.tex'),'zh':self.sha(delivery/'publication/review_zh.tex')},
                'clean_builds':{lang:{'status':'CLEAN_COMPILE_PASS','pdf_sha256':files[f'Review_{lang.upper()}_Final.pdf']['sha256']} for lang in ['en','zh']},
                'archive_sha256':files['Overleaf_EN_ZH_Final.zip']['sha256']})
            paths=[delivery/'manifest.json',delivery/'publication_english.tex',delivery/'publication/review_zh.tex',
                delivery/'reports/bilingual_workflow/workflow.json',scope/'manifest.json',scope/'result.json',
                scope/'output/review_en.tex',scope/'autonomous_state.json',packing]
            profile['completion']={'record_path':str(record),'record_sha256':self.sha(record),
                'bindings':{str(p):self.sha(p) for p in paths}}
        atomic_json(root/'reviewforge_entry.json',profile)
        return root,job,scope,delivery,fake_scope,fake_delivery

    @staticmethod
    def sha(path):
        import hashlib
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def test_completed_task_returns_files_without_provider_or_preparation(self):
        import standalone_launcher as launcher
        with tempfile.TemporaryDirectory() as folder:
            root,job,scope,delivery,sc,de=self.fixture(folder,True)
            with patch.object(launcher,'RevisionScope',return_value=sc),patch.object(launcher,'RevisionDelivery',return_value=de),\
                 patch('incremental_workflow.configure_free_api',side_effect=AssertionError('No API construction')):
                result=launcher.prepare(root)
            self.assertEqual(result['status'],'COMPLETED');self.assertEqual(result['network_calls'],0)
            self.assertEqual(len(result['outputs']),3);self.assertFalse((root/'standalone_runs').exists())

    def test_stale_current_source_cannot_reuse_an_old_final_record(self):
        import standalone_launcher as launcher
        with tempfile.TemporaryDirectory() as folder:
            root,job,scope,delivery,sc,de=self.fixture(folder,True)
            (delivery/'publication/review_zh.tex').write_text('Changed',encoding='utf-8')
            with patch.object(launcher,'RevisionScope',return_value=sc),patch.object(launcher,'RevisionDelivery',return_value=de):
                with self.assertRaisesRegex(ValueError,'binding'):launcher.plan(root)

    def test_preparation_freezes_public_code_and_reuses_original_delivery_and_lock(self):
        import standalone_launcher as launcher
        with tempfile.TemporaryDirectory() as folder:
            root,job,scope,delivery,sc,de=self.fixture(folder)
            runtime=root/'code/reviewforge-runtime';runtime.mkdir(parents=True)
            (runtime/'resources').mkdir();(runtime/'resources/portable_fonts_manifest.json').write_text('{}')
            (runtime/'standalone_launcher.py').write_text('pass');(runtime/'worker.py').write_text('pass')
            (runtime/'.env').write_text('SECRET_DO_NOT_COPY');(runtime/'workspace').mkdir();(runtime/'workspace/private.txt').write_text('private')
            companion=runtime.parent/'reviewforge/scripts';companion.mkdir(parents=True)
            for name in ['campaign_state.py','evidence_packet.py']:(companion/name).write_text('pass')
            old=(job/'job.json').read_bytes()
            with patch.object(launcher,'ROOT',runtime),patch.object(launcher,'RevisionScope',return_value=sc),patch.object(launcher,'RevisionDelivery',return_value=de):
                first=launcher.prepare(root);second=launcher.prepare(root)
            self.assertEqual(first['launch_directory'],second['launch_directory'])
            launch=Path(first['launch_directory']);native=json.loads((launch/'job.json').read_text())
            self.assertEqual(native['existing_delivery_directory'],str(delivery))
            self.assertEqual(native['worker_lock_path'],str(job.parent/'literature_revision_worker.lock'))
            self.assertEqual(native['continuation_of']['sha256'],self.sha(job/'job.json'))
            self.assertEqual((job/'job.json').read_bytes(),old)
            self.assertFalse(list((launch/'source').rglob('.env')));self.assertFalse(list((launch/'source').rglob('private.txt')))

    def test_running_parent_lock_prevents_another_worker_preparation(self):
        import standalone_launcher as launcher
        from autonomous_review import RunLock
        with tempfile.TemporaryDirectory() as folder:
            root,job,*_=self.fixture(folder)
            with RunLock(root/'literature_revision_worker.lock'):
                self.assertEqual(launcher.prepare(root)['status'],'RUNNING')
            self.assertFalse((root/'standalone_runs').exists())

    def test_missing_prepared_inputs_never_selects_a_legacy_route(self):
        import standalone_launcher as launcher
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError,'prepared'):launcher.prepare(folder)

    def test_rebound_current_chinese_cannot_claim_old_compiled_pdfs(self):
        import standalone_launcher as launcher
        with tempfile.TemporaryDirectory() as folder:
            root,job,scope,delivery,sc,de=self.fixture(folder,True)
            chinese=delivery/'publication/review_zh.tex';chinese.write_text('New approved Chinese',encoding='utf-8')
            profile=json.loads((root/'reviewforge_entry.json').read_text())
            profile['completion']['bindings'][str(chinese)]=self.sha(chinese)
            atomic_json(root/'reviewforge_entry.json',profile)
            with patch.object(launcher,'RevisionScope',return_value=sc),patch.object(launcher,'RevisionDelivery',return_value=de):
                with self.assertRaisesRegex(ValueError,'compiled|export|source'):launcher.plan(root)

    def test_fresh_delivery_keeps_stable_directory_and_grant_after_resume_and_upgrade(self):
        import standalone_launcher as launcher
        with tempfile.TemporaryDirectory() as folder:
            root,job,scope,delivery,sc,de=self.fixture(folder)
            profile=json.loads((root/'reviewforge_entry.json').read_text());profile.pop('delivery_directory');atomic_json(root/'reviewforge_entry.json',profile)
            original=json.loads((job/'job.json').read_text());original['protocol_clarification']={'authorization':'bound-original'};atomic_json(job/'job.json',original)
            runtime=root/'code/reviewforge-runtime';runtime.mkdir(parents=True)
            (runtime/'resources').mkdir();(runtime/'resources/portable_fonts_manifest.json').write_text('{}')
            for name in ['standalone_launcher.py','worker.py']:(runtime/name).write_text('pass')
            companion=runtime.parent/'reviewforge/scripts';companion.mkdir(parents=True)
            for name in ['campaign_state.py','evidence_packet.py']:(companion/name).write_text('pass')
            sc.state['status']='needs_attention'
            with patch.object(launcher,'ROOT',runtime),patch.object(launcher,'RevisionScope',return_value=sc),patch.object(launcher,'RevisionDelivery',return_value=de):
                first=launcher.prepare(root);native=Path(first['launch_directory'])/'job.json';before=native.read_bytes()
                self.assertEqual(json.loads(before)['delivery_directory'],str(job/'delivery'))
                (job/'delivery').mkdir();(job/'delivery/manifest.json').write_text('{}');sc.state['status']='model_review_passed'
                second=launcher.prepare(root)
                self.assertEqual(first['launch_directory'],second['launch_directory']);self.assertEqual(native.read_bytes(),before)
                self.assertIn('protocol_clarification',json.loads(before))
                (runtime/'worker.py').write_text('new-version')
                third=launcher.prepare(root)
                self.assertNotEqual(first['launch_directory'],third['launch_directory'])
                upgraded=json.loads((Path(third['launch_directory'])/'job.json').read_text())
                self.assertEqual(upgraded['delivery_directory'],str(job/'delivery'))
                self.assertEqual(upgraded['existing_delivery_directory'],str(job/'delivery'))

    def test_foreground_execution_does_not_report_zero_provider_calls_from_preparation(self):
        import standalone_launcher as launcher
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);atomic_json(root/'status.json',{'status':'AWAITING_ACTUAL_PAGE_INSPECTION'})
            prepared={'status':'PREPARED','launch_directory':str(root),'worker_script':str(root/'worker.py'),'network_calls':0}
            with patch.object(launcher,'prepare',return_value=prepared),patch.object(launcher.subprocess,'run'):
                result=launcher.run(root)
            self.assertNotIn('network_calls',result)
            self.assertEqual(result['preparation_network_calls'],0)

    def test_cli_json_is_ascii_safe_for_windows_powershell(self):
        import io
        import standalone_launcher as launcher
        from contextlib import redirect_stdout
        result={'status':'COMPLETED','outputs':{'中文':'D:/拓展/稿件.pdf'}}
        stream=io.StringIO()
        with patch.object(launcher,'plan',return_value=result),patch('sys.argv',['launcher','plan','--job-directory','.']),redirect_stdout(stream):
            launcher.main()
        text=stream.getvalue()
        self.assertTrue(text.isascii());self.assertEqual(json.loads(text),result)


if __name__=='__main__':unittest.main()
