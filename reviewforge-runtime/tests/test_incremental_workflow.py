import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

class IncrementalWorkflowTests(unittest.TestCase):
    def test_continuation_preserves_original_worker_lock(self):
        from incremental_workflow import job_worker_lock
        from incremental_revision import file_sha
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);old=root/'original';old.mkdir()
            path=old/'job.json';path.write_text(json.dumps({'scope_binding':'same'}))
            lock=root/'literature_revision_worker.lock'
            manifest={'scope_binding':'same','continuation_of':{'job_manifest':str(path),'sha256':file_sha(path)},'worker_lock_path':str(lock)}
            self.assertEqual(job_worker_lock(root/'standalone_runs/new',manifest),lock.resolve())
            manifest['worker_lock_path']=str(root/'different.lock')
            with self.assertRaises(ValueError):job_worker_lock(root/'standalone_runs/new',manifest)

    def test_existing_delivery_requires_exact_manifest_and_scope(self):
        from incremental_workflow import job_delivery_path
        from incremental_revision import file_sha
        from unittest.mock import MagicMock
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);delivery=root/'existing';delivery.mkdir();(delivery/'manifest.json').write_text('{}')
            scope=MagicMock();scope.directory=root/'scope';scope.manifest={'scope_binding':'same'}
            native=MagicMock();native.manifest={'scope_binding':'same','scope_directory':str(scope.directory)}
            manifest={'existing_delivery_directory':str(delivery),'existing_delivery_manifest_sha256':file_sha(delivery/'manifest.json')}
            with patch('revision_delivery.RevisionDelivery',return_value=native):
                self.assertEqual(job_delivery_path(root/'new',manifest,scope),delivery.resolve())
                native.manifest['scope_binding']='different'
                with self.assertRaises(ValueError):job_delivery_path(root/'new',manifest,scope)

    def test_relaunching_a_continuation_keeps_the_first_worker_lock(self):
        from incremental_workflow import job_worker_lock
        from incremental_revision import file_sha
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);old=root/'original';old.mkdir();original=old/'job.json'
            original.write_text(json.dumps({'scope_binding':'same'}))
            lock=root/'literature_revision_worker.lock';middle=root/'standalone_runs/middle';middle.mkdir(parents=True)
            first={'scope_binding':'same','continuation_of':{'job_manifest':str(original),'sha256':file_sha(original)},'worker_lock_path':str(lock)}
            mid=middle/'job.json';mid.write_text(json.dumps(first))
            next_manifest={'scope_binding':'same','continuation_of':{'job_manifest':str(mid),'sha256':file_sha(mid)},'worker_lock_path':str(lock)}
            self.assertEqual(job_worker_lock(root/'standalone_runs/next',next_manifest),lock.resolve())

    def test_first_delivery_destination_is_bound_to_original_prepared_job(self):
        from incremental_workflow import job_delivery_path
        from incremental_revision import file_sha
        from unittest.mock import MagicMock
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);original=root/'prepared';original.mkdir();p=original/'job.json'
            p.write_text(json.dumps({'scope_binding':'same'}));scope=MagicMock()
            manifest={'scope_binding':'same','continuation_of':{'job_manifest':str(p),'sha256':file_sha(p)},
                'worker_lock_path':str(root/'literature_revision_worker.lock'),'delivery_directory':str(original/'delivery')}
            self.assertEqual(job_delivery_path(root/'standalone/new',manifest,scope),original/'delivery')
            manifest['delivery_directory']=str(root/'unbound')
            with self.assertRaises(ValueError):job_delivery_path(root/'standalone/new',manifest,scope)

    def test_execution_loads_mutable_scope_only_after_holding_worker_lock(self):
        from incremental_workflow import execute_job,runtime_fingerprint
        from incremental_revision import file_sha
        from unittest.mock import MagicMock
        import incremental_workflow,json
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);job=root/'job';job.mkdir();scope_path=root/'scope';scope_path.mkdir()
            (scope_path/'manifest.json').write_text('{}')
            manifest={'runtime_files':runtime_fingerprint(Path(incremental_workflow.__file__).parent),'inputs':{},
                'scope_directory':str(scope_path),'scope_binding':'same','scope_manifest_sha256':file_sha(scope_path/'manifest.json'),'env_file':'unused'}
            (job/'job.json').write_text(json.dumps(manifest))
            active={'locked':False}
            class Guard:
                def __init__(self,path):pass
                def __enter__(self):active['locked']=True
                def __exit__(self,*args):active['locked']=False
            scope=MagicMock();scope.directory=scope_path
            scope.state={'status':'prepared'};scope.verify.return_value=True
            scope.manifest={'scope_binding':'same','transport_root':str(root/'transport')}
            def load_scope(path):
                self.assertTrue(active['locked'],'Scope counters were loaded before acquiring the original lock')
                return scope
            with patch('autonomous_review.RunLock',Guard),patch('incremental_workflow.RevisionScope',side_effect=load_scope),patch('incremental_workflow.configure_free_api',side_effect=RuntimeError('stop before API')):
                with self.assertRaisesRegex(RuntimeError,'stop before API'):execute_job(job)
            self.assertFalse(active['locked'])

    def test_authorized_clarification_is_once_before_ordinary_review(self):
        from incremental_workflow import run_authorized_clarification
        from unittest.mock import MagicMock
        scope=MagicMock();scope.directory=Path('scope')
        scope.state={'status':'needs_attention'}
        protocol=MagicMock();protocol.run.return_value={'status':'model_review_passed'}
        manifest={'protocol_clarification':{'authorization':'grant.json','proposal':'proposal.json'}}
        with patch('protocol_clarification.prepare_clarification',return_value=protocol) as prepare:
            result=run_authorized_clarification(scope,manifest,object())
        self.assertEqual(result['status'],'model_review_passed')
        prepare.assert_called_once_with(scope.directory,'grant.json','proposal.json')
        protocol.run.assert_called_once()
        scope.run.assert_not_called()

    def test_no_grant_does_not_create_a_clarification(self):
        from incremental_workflow import run_authorized_clarification
        from unittest.mock import MagicMock
        scope=MagicMock()
        with patch('protocol_clarification.prepare_clarification') as prepare:
            self.assertIsNone(run_authorized_clarification(scope,{},object()))
        prepare.assert_not_called()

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
