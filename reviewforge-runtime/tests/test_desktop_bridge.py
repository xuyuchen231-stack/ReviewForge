import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import desktop_bridge as desktop
from fresh_launcher import prepare
from request_accounting import RequestJournal


class DesktopBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='reviewforge-desktop-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manuscript = self.root / '参考 稿件.txt'
        self.manuscript.write_text('Fermentation source context', encoding='utf-8')
        self.config = self.root / '.env'
        self.config.write_text('LOCAL_TEST_VALUE=not-a-key', encoding='utf-8')

    def test_new_binds_actual_manuscript_and_resume_uses_same_frozen_worker(self):
        data = {'topic': '发酵混合建模', 'manuscript': str(self.manuscript),
                'env_file': str(self.config)}
        with patch.dict('os.environ', LOCALAPPDATA=str(self.root)), \
             patch.object(desktop, 'check_dependencies'), \
             patch.object(desktop, 'start_background', return_value='STARTED') as launch:
            new = desktop.new_job(data)
            job = Path(new['job'])
            self.assertEqual(desktop.snapshot(job)['status'], 'PREPARED')
            desktop.resume(job)
        initial, resumed = (row.args[0] for row in launch.call_args_list)
        self.assertEqual(initial['worker_script'], resumed['worker_script'])
        pointer = desktop.read(job / 'fresh_entry.json')
        self.assertEqual(pointer['invocation']['manuscript_path'], str(self.manuscript.resolve()))
        self.assertFalse(list(job.rglob('*.env')))
        self.assertNotIn('not-a-key', json.dumps(pointer))

    def test_native_lock_stops_resume_and_status_reads_physical_usage(self):
        job = self.root / 'job'
        result = prepare(job, 'Fermentation', manuscript_path=self.manuscript, env_file=self.config)
        launch = Path(result['launch_directory'])
        journal = RequestJournal(launch / 'workspace/physical_requests/requests.jsonl')
        token = journal.start('wire-id', 'reviewer', 10, 10, scope='transport')
        journal.finish(token, 'RETURNED', {'prompt_tokens': 47, 'completion_tokens': 13})
        with desktop.RunLock(launch / 'background.lock'), \
             patch.object(desktop, 'start_background', side_effect=AssertionError('duplicate send')):
            current = desktop.resume(job / '..' / job.name)
        self.assertTrue(current['running'])
        self.assertEqual(current['usage']['prompt_tokens'], 47)
        self.assertEqual(current['usage']['completion_tokens'], 13)

    def test_preview_cannot_export_and_verified_exports_cannot_overwrite(self):
        destination = self.root / 'output'
        destination.mkdir()
        with patch.object(desktop, 'snapshot', return_value={'status': 'EXPORTED_PENDING_VISUAL_REVIEW'}):
            with self.assertRaisesRegex(ValueError, 'not verified'):
                desktop.export(self.root, destination)
        files = {}
        for name in desktop.OUTPUTS:
            path = self.root / name
            path.write_bytes(name.encode())
            files[name] = str(path)
        with patch.object(desktop, 'snapshot', return_value={'status': 'COMPLETED', 'outputs': files}):
            desktop.export(self.root, destination)
            with self.assertRaises(FileExistsError):
                desktop.export(self.root, destination)
        self.assertEqual(sorted(p.name for p in destination.iterdir()), sorted(files))
        for name, source in files.items():
            self.assertEqual((destination / name).read_bytes(), Path(source).read_bytes())

    def incremental_job(self, latest, science='model_review_passed'):
        job = self.root / 'job'
        scope = self.root / 'scope'
        scope.mkdir()
        recent = job / 'standalone_runs' / 'previous'
        recent.mkdir(parents=True)
        (recent / 'status.json').write_text(json.dumps({'status': latest}))
        (job / 'job.json').write_text(json.dumps({
            'scope_directory': str(scope), 'scope_binding': 'sample',
            'scope_manifest_sha256': 'test', 'inputs': {}, 'env_file': str(self.config),
        }))
        (scope / 'autonomous_state.json').write_text(json.dumps({
            'status': science, 'phase': 'visual_review',
            'revision_targets': {'p1': {'accepted': True}, 'p2': {'accepted': True},
                                 'delta_consistency': {'accepted': science == 'model_review_passed'}},
        }))
        return job

    def test_resume_reports_verified_phase_even_after_older_failure(self):
        job = self.incremental_job('NEEDS_ATTENTION')
        record = job / 'verified.json'
        record.write_text(json.dumps({'translation': {'units': 5, 'accepted': 5}}))
        verified = {'status': 'COMPLETED', 'record': str(record),
                    'outputs': {name: str(job / name) for name in desktop.OUTPUTS}}
        with patch.object(desktop.standalone_launcher, 'plan', return_value=verified):
            result = desktop.resume(job)
        self.assertEqual((result['status'], result['phase']), ('COMPLETED', 'COMPLETED'))
        self.assertEqual((result['accepted'], result['total']), (3, 3))
        self.assertEqual((result['translated'], result['translation_total']), (5, 5))

    def test_incremental_progress_counts_pending_integration_and_rejects_stale_success(self):
        job = self.incremental_job('COMPLETED', 'needs_attention')
        result = desktop.snapshot(job)
        self.assertNotEqual(result['status'], 'COMPLETED')
        self.assertNotEqual(result['phase'], 'COMPLETED')
        self.assertFalse(result['outputs'])
        self.assertEqual((result['accepted'], result['total']), (2, 3))
