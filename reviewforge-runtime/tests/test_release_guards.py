import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import translation_workflow as workflow
from translation_pipeline import mask_tex

class ReleaseGuardTests(unittest.TestCase):
 def test_compact_or_decorated_negative_cannot_hide(self):
  for line in ['a:0000 lost limitation','- a:0000 lost limitation','a:0 0 0 0 lost limitation','**a**:0000 lost limitation','"a":0000 lost limitation']:
   with self.subTest(line=line),self.assertRaises(ValueError):workflow.parse_reviews('a 1111 -\n'+line,['a'])
 def pending(self,root):
  source,saved=mask_tex('Growth increases.');unit={'id':'a','source':source,'saved':saved};failed=[False];real=workflow.atomic_json
  def write(path,state):
   real(path,state)
   if Path(path).name=='workflow.json' and any(r.get('role')=='reviewer' and r.get('status')=='RETURNED' and not r.get('applied') for r in state.get('requests',{}).values()) and not failed[0]:
    failed[0]=True;raise OSError('Interrupted after saved positive response')
  def call(system,payload,role):return '<u id="a">生长增加。</u>' if role=='writer' else 'a 1111 -'
  with patch('translation_workflow.atomic_json',side_effect=write):
   with self.assertRaises(OSError):workflow.run_units([unit],call,root,'ctx')
  path=root/'workflow.json';state=json.loads(path.read_text(encoding='utf-8'));state['units']['a']['historical']={'drafts':1};real(path,state)
  return unit,state
 def test_explicit_negative_cancels_pending_cached_positive(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);unit,state=self.pending(root)
   unit['rejected']={'candidate':'生长增加。','reason':'Known missing scope','receipt_sha256':'explicit-negative'}
   with self.assertRaises(ValueError):workflow.run_units([unit],lambda *a:self.fail('Fresh allowance or rejected cache replay'),root,'ctx')
   state=json.loads((root/'workflow.json').read_text(encoding='utf-8'));self.assertFalse(state['units']['a']['accepted'])
 def test_registered_negative_cancels_pending_cached_positive_without_index(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp)/'active';unit,state=self.pending(root);later=Path(tmp)/'later'
   latest=max(r['epoch'] for r in state['requests'].values())+10
   payload={'context':'ctx','units':[{'id':'a','en':'Growth increases.','zh':'生长增加。'}]};system='Independent later review';binding=workflow.sha(json.dumps([system,payload,'reviewer'],ensure_ascii=False,sort_keys=True))
   workflow.atomic_json(later/'requests'/(binding+'.json'),{'binding':binding,'system':system,'payload':payload,'role':'reviewer','ids':['a'],'epoch':latest})
   workflow.atomic_json(later/'responses'/(binding+'.json'),{'binding':binding,'text':'a 0000 lost scope','finish_reason':'stop'})
   with self.assertRaises(ValueError):workflow.run_units([unit],lambda *a:self.fail('New request after rejection'),root,'ctx',recovery={'native_archives':[str(later)]})
   state=json.loads((root/'workflow.json').read_text(encoding='utf-8'));self.assertFalse(state['units']['a']['accepted'])
 def test_unrejected_pending_positive_still_replays_without_send(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);unit,_=self.pending(root)
   result=workflow.run_units([unit],lambda *a:self.fail('Cached approval was resent'),root,'ctx')
   self.assertEqual(result['a'],'生长增加。')

if __name__=='__main__':unittest.main()
