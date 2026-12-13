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
