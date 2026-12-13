import subprocess
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


class FreshPowerShellTests(unittest.TestCase):
    def test_new_topic_parameters_and_array_paths_are_supported(self):
        text=(ROOT/'Run-ReviewForge.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('[string]$Topic',text)
        self.assertIn('[string[]]$LiteraturePath',text)
        self.assertIn('[string]$ManuscriptPath',text)
        self.assertIn('fresh_launcher.py',text)
        self.assertIn("'--literature-path'",text)
        self.assertNotIn('Invoke-Expression',text)
    @unittest.skipUnless(sys.platform == 'win32', 'Requires Windows PowerShell 5')
    def test_script_parses_in_windows_powershell_5(self):
        script=str(ROOT/'Run-ReviewForge.ps1').replace("'","''")
        command="$errors=$null;$tokens=$null;[System.Management.Automation.Language.Parser]::ParseFile('"+script+"',[ref]$tokens,[ref]$errors)|Out-Null;if($errors){$errors|Out-String|Write-Output;exit 1}"
        result=subprocess.run(['powershell.exe','-NoProfile','-Command',command],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


if __name__=='__main__':unittest.main()
