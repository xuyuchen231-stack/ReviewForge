import importlib.util,json,sys,tempfile,unittest
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]))

class BackgroundTests(unittest.TestCase):
 def test_worker_output_and_failure_are_durable_without_retries(self):
  spec=importlib.util.spec_from_file_location('background_worker',Path(__file__).parents[1]/'background_worker.py')
  module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);script=root/'sample.py'
   script.write_text("from pathlib import Path\np=Path('sends');p.write_text(p.read_text()+'x' if p.exists() else 'x')\nprint('checkpoint saved',flush=True)\nraise SystemExit(7)\n")
   code=module.supervise(root,script,interval=.02)
   self.assertEqual(code,7)
   self.assertEqual((root/'sends').read_text(),'x')
   self.assertIn('checkpoint saved',(root/'background.stdout.log').read_text())
   state=json.loads((root/'background_state.json').read_text())
   self.assertEqual(state['status'],'EXITED_WITH_ERROR');self.assertEqual(state['returncode'],7)
   self.assertEqual(state['worker_launches'],1)

 def test_status_failure_does_not_abandon_or_repeat_live_child(self):
  spec=importlib.util.spec_from_file_location('background_worker',Path(__file__).parents[1]/'background_worker.py')
  module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);script=root/'sample.py'
   script.write_text("import time\nfrom pathlib import Path\ntime.sleep(.2)\nPath('completed').write_text('yes')\n")
   original=module.write_state;failed=[]
   def transient(path,state):
    if state['status']=='RUNNING' and not failed:
     failed.append(True);raise OSError('Simulated status replace failure')
    return original(path,state)
   with patch.object(module,'write_state',side_effect=transient):
    self.assertEqual(module.supervise(root,script,interval=.02),0)
   self.assertEqual((root/'completed').read_text(),'yes')
   state=json.loads((root/'background_state.json').read_text())
   self.assertEqual(state['status'],'EXITED');self.assertEqual(state['telemetry_errors'],1)

if __name__=='__main__':unittest.main()
