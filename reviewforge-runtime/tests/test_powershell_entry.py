import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which('powershell'),'Windows PowerShell required')
class PowerShellEntryTests(unittest.TestCase):
    def exercise(self,flags,completed=False):
        with tempfile.TemporaryDirectory(prefix='reviewforge entry ') as tmp:
            root=Path(tmp);runtime=Path(__file__).resolve().parents[1]
            shutil.copyfile(runtime/'Run-ReviewForge.ps1',root/'Run-ReviewForge.ps1')
            stub="""import json,sys
from pathlib import Path
r=Path(__file__).parent
with (r/'calls.txt').open('a') as f:f.write(sys.argv[1]+'\\n')
complete=__COMPLETE__
if complete:
 print(json.dumps({'status':'COMPLETED','outputs':{'Review_EN_Final.pdf':str(r/'English manuscript.pdf'),'Review_ZH_Final.pdf':str(r/'Chinese manuscript.pdf'),'Overleaf_EN_ZH_Final.zip':str(r/'source files.zip')}}))
elif sys.argv[1]=='prepare':
 print(json.dumps({'status':'PREPARED','launch_directory':str(r),'worker_script':str(r/'worker with spaces.py'),'supervisor_script':str(r/'supervisor with spaces.py')}))
else:print(json.dumps({'status':'READY'}))
""".replace('__COMPLETE__',repr(completed))
            (root/'standalone_launcher.py').write_text(stub,encoding='utf-8')
            (root/'start_background.ps1').write_text("param($JobDirectory,$WorkerScript,$Python,$SupervisorScript)\n@{Job=$JobDirectory;Worker=$WorkerScript;Supervisor=$SupervisorScript}|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $PSScriptRoot 'background.json')\n",encoding='utf-8-sig')
            result=subprocess.run([shutil.which('powershell'),'-NoProfile','-ExecutionPolicy','Bypass','-File',str(root/'Run-ReviewForge.ps1'),'-JobDirectory',str(root),'-Python',sys.executable]+flags,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)
            calls=(root/'calls.txt').read_text().splitlines()
            background=json.loads((root/'background.json').read_text(encoding='utf-8-sig')) if (root/'background.json').exists() else None
            return calls,background,result.stdout

    def test_completed_job_never_prepares_or_starts_another_worker(self):
        calls,bg,stdout=self.exercise([],completed=True)
        self.assertEqual(calls,['plan']);self.assertIsNone(bg)
        self.assertIn('Review',stdout)

    def test_check_only_never_starts_or_prepares(self):
        calls,bg,_=self.exercise(['-Check'])
        self.assertEqual(calls,['plan']);self.assertIsNone(bg)

    def test_default_background_passes_literal_paths_and_frozen_supervisor(self):
        calls,bg,_=self.exercise([])
        self.assertEqual(calls,['plan','prepare'])
        self.assertTrue(bg['Worker'].endswith('worker with spaces.py'))
        self.assertTrue(bg['Supervisor'].endswith('supervisor with spaces.py'))

    def test_foreground_uses_same_formal_route(self):
        calls,bg,_=self.exercise(['-Foreground'])
        self.assertEqual(calls,['plan','run']);self.assertIsNone(bg)


if __name__=='__main__':unittest.main()
