import json,tempfile,unittest
from pathlib import Path
from translation_pipeline import mask_tex
from translation_workflow import run_units,pack_unit,repair_slots,source_contract
from translation_recovery import repair_metric_terms

class ProductionBilingualTests(unittest.TestCase):
 def unit(self,text='Growth increases.',i='a'):
  s,v=mask_tex(text);return {'id':i,'source':s,'saved':v}
 def test_source_scoped_metric_repair_changes_prose_not_atoms(self):
  out,edits=repair_metric_terms('The growth-rate MSE decreases.','生长速率均方根误差（RMSE）降低。')
  self.assertEqual(out,'生长速率均方误差（MSE）降低。');self.assertTrue(edits)
  out,_=repair_metric_terms('The reconstruction RMSE decreases.','重构均方误差（MSE）降低。');self.assertEqual(out,'重构均方根误差（RMSE）降低。')
  for source in ['We compare MSE and RMSE.','The square root of MSE is evaluated.','We compare RMSE and mean squared error.','We compare MSE and root-mean-squared error.']:
   text='均方误差（MSE）及均方根误差（RMSE）';self.assertEqual(repair_metric_terms(source,text),(text,[]))
  self.assertEqual(repair_metric_terms('Root mean squared error (RMSE) decreases.','均方误差（MSE）降低。')[0],'均方根误差（RMSE）降低。')
 def test_metric_fixed_before_first_review_and_never_forced_accepted(self):
  unit=self.unit('The growth-rate MSE decreases.');seen=[]
  def call(system,payload,role):
   seen.append(role)
   if role=='writer':return '<u id="a">生长速率均方根误差（RMSE）降低。</u>'
   self.assertEqual(payload['units'][0]['zh'],'生长速率均方误差（MSE）降低。');return r'a\t1111\t-'
  with tempfile.TemporaryDirectory() as d:
   run_units([unit],call,Path(d),'topic')
   self.assertEqual(seen,['writer','reviewer'])
 def test_malformed_sibling_does_not_resend_completed_unit(self):
  units=[self.unit('Growth increases.','a'),self.unit('Rates decrease.','b')];seen=[]
  def call(system,payload,role):
   ids=[u['id'] for u in payload.get('units',[])];seen.append((role,ids))
   if role=='reviewer':return '\n'.join(i+' 1111 -' for i in ids)
   if ids==['a','b']:return '<u id="a">生长增加。</u><u id="unknown">损坏</u>'
   if 'sequence' in payload:return '{"segments":[{"id":"s0","text":"速率降低。"}]}'
   return '<u id="b">速率降低。</u>'
  with tempfile.TemporaryDirectory() as d:
   run_units(units,call,Path(d),'topic')
   self.assertEqual(sum('a' in ids for role,ids in seen if role=='writer'),1)
   self.assertEqual(sum('a' in ids for role,ids in seen if role=='reviewer'),1)
 def test_complex_new_unit_uses_coherent_second_draft_within_same_allowance(self):
  unit=self.unit('The battery uses $a=1$ and $b=2$; losses are $c=3$ while $d=4$ remains fixed.');calls=[]
  slots=repair_slots(pack_unit(unit['source'],unit['saved']));keys=list(slots['editable'])
  def call(system,payload,role):
   calls.append((role,payload))
   if role=='reviewer':
    for phrase in ['该电池使用','损耗为','保持不变']:self.assertIn(phrase,payload['units'][0]['zh'])
    return 'a 1111 -'
   if len([r for r,p in calls if r=='writer'])==1:return json.dumps({'segments':[{'id':k,'text':['该电池使用','以及','；损耗为','，而'][n]} for n,k in enumerate(keys[:-1])]})
   self.assertNotIn('sequence',payload);self.assertEqual(payload['units'][0]['ordered_sequence'],slots['sequence'])
   self.assertNotIn('text',payload['units'][0])
   return '<u id="a">该电池使用[[0]]以及[[1]]；损耗为[[2]]，而[[3]]保持不变。</u>'
  with tempfile.TemporaryDirectory() as d:
   run_units([unit],call,Path(d),'battery')
   state=json.loads((Path(d)/'workflow.json').read_text(encoding='utf-8'))['units']['a']
   self.assertEqual(len(state['drafts'])+len(state.get('recovery_drafts',[])),2)
   self.assertEqual(sum(r=='reviewer' for r,p in calls),1)
 def test_combined_exhausted_normal_and_recovery_counts_never_grant_more(self):
  unit=self.unit();seen=[]
  def fail(system,payload,role):seen.append(role);return 'invalid'
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):run_units([unit],fail,Path(d),'ctx')
   self.assertEqual(seen.count('writer'),2)
   before=(Path(d)/'workflow.json').read_bytes();seen.clear()
   with self.assertRaises(ValueError):run_units([unit],fail,Path(d),'ctx')
   self.assertFalse(seen)
 def test_public_default_route_with_custom_wrapper_exports_and_reuses_native_receipts(self):
  from reviewforge_v4 import generate_chinese_body
  from unittest.mock import patch
  tex=r'\documentclass{article}\begin{document}The thermal RMSE decreases.\end{document}'
  class API:
   def __init__(self):self.roles=[]
   def chat(inner,system,user,role='writer'):
    payload=json.loads(user);inner.roles.append(role)
    if role=='writer':return ''.join('<u id="'+u['id']+'">'+u['text'].replace('The thermal RMSE decreases.','热误差的均方误差（MSE）降低。')+'</u>' for u in payload['units'])
    self.assertIn('均方根误差（RMSE）',payload['units'][0]['zh']);return '\n'.join(u['id']+r'\t1111\t-' for u in payload['units'])
  with tempfile.TemporaryDirectory() as d,patch.dict('os.environ',{},clear=False):
   import os
   os.environ.pop('RF_TRANSLATION_PIPELINE',None)
   first=Path(d)/'first';second=Path(d)/'second';first.mkdir();second.mkdir()
   for p in [first,second]:(p/'review_topic.txt').write_text('Thermal battery diagnostics',encoding='utf-8')
   api=API();zh=generate_chinese_body(api,tex,[],first)
   self.assertEqual(api.roles,['writer','reviewer']);self.assertTrue((first/'reports/bilingual_workflow/approved_units.json').exists())
   (second/'translation_archives.json').write_text(json.dumps([str(first/'reports/bilingual_workflow')]),encoding='utf-8')
   class NoAPI:
    def chat(self,*a,**k):raise AssertionError('Approved translation resent')
   self.assertEqual(generate_chinese_body(NoAPI(),tex,[],second),zh)
   third=Path(d)/'third';third.mkdir();(third/'review_topic.txt').write_text('Thermal battery diagnostics',encoding='utf-8');(third/'translation_archives.json').write_text(json.dumps([str(second/'reports/bilingual_workflow')]),encoding='utf-8')
   self.assertEqual(generate_chinese_body(NoAPI(),tex,[],third),zh)
 def test_one_historical_draft_leaves_only_one_new_draft(self):
  seen=[]
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):run_units([self.unit()],lambda s,p,r:seen.append(r) or 'invalid',Path(d),'ctx',historical={'a':{'drafts':1}})
  self.assertEqual(seen,['writer'])
 def test_numeric_historical_normal_and_recovery_counts_add(self):
  from translation_workflow import budget_used
  self.assertEqual(budget_used({'historical':{'drafts':1,'recovery_drafts':1}},'writer'),2)
  self.assertEqual(budget_used({'historical':{'reviews':1,'recovery_reviews':1}},'reviewer'),2)
 def test_legacy_flag_cannot_bypass_bounded_checkpoint_budget(self):
  from reviewforge_v4 import generate_chinese_body,GateError
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as d,patch.dict('os.environ',{'RF_TRANSLATION_PIPELINE':'legacy'}):
   root=Path(d);ledger=root/'reports/bilingual_workflow/workflow.json';ledger.parent.mkdir(parents=True);ledger.write_text('{}',encoding='utf-8')
   with self.assertRaises(GateError):generate_chinese_body(None,r'\begin{document}Growth.\end{document}',[],root)
 def test_generic_and_paid_byo_clients_remain_supported_by_auto_policy(self):
  from reviewforge import CompatibleAPI
  from bilingual_provider import make_call
  from unittest.mock import patch
  for base in ['https://models.example.test/v1','https://tokenharbor.ai/v1']:
   with self.subTest(base=base),tempfile.TemporaryDirectory() as d,patch.dict('os.environ',{'RF_BILINGUAL_PROVIDER_POLICY':'auto'}):
    api=CompatibleAPI.__new__(CompatibleAPI);api.base=base;api.model='configured-paid';api.reviewer_model='configured-paid';api.fallback_model='configured-paid';api.providers=[]
    with patch('bilingual_provider.prepare_free_client',side_effect=AssertionError('Configured BYO unexpectedly rejected')):
     result=make_call(api,lambda *a,**k:'response',Path(d))('system',{'text':'public fixture'},'writer')
    self.assertEqual(result['text'],'response')
 def test_known_numeric_historical_budget_is_not_reset(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):run_units([self.unit()],lambda *a:self.fail('Historical budget reset'),Path(d),'ctx',historical={'a':{'drafts':2,'reviews':2}})

if __name__=='__main__':unittest.main()
