import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from translation_pipeline import mask_tex,TOKEN
from translation_workflow import parse_reviews,source_contract,sha
from translation_recovery import metric_guard,restore_verified,archive_index

class ReviewProtocolTests(unittest.TestCase):
 def test_literal_tab_fields_preserve_explicit_negative(self):
  self.assertFalse(parse_reviews(r'a\t0\t0\t0\t1\tMSE/RMSE mismatch',['a'])['a']['accepted'])
  self.assertTrue(parse_reviews(r'a\t1111\t-',['a'])['a']['accepted'])
  self.assertFalse(parse_reviews(r'a\t1000\t-',['a'])['a']['accepted'])
  with self.assertRaises(ValueError):parse_reviews('a 1111 -\n'+r'a\t1000\t-',['a'])
 def test_mixed_tab_negative_cannot_be_hidden_by_positive(self):
  for negative in ['a'+r'\t0'+'\t0\t0\t1'+r'\tMSE/RMSE mismatch',r'a\t0\t0\t0\t1'+'\tdefect','a 000 -']:
   with self.subTest(line=negative),self.assertRaises(ValueError):parse_reviews('a 1111 -\n'+negative,['a'])
 def test_complete_writer_candidate_cannot_confuse_mse_rmse(self):
  from translation_workflow import pack_unit,unpack_unit
  source,saved=mask_tex('Growth-rate MSE values.')
  with self.assertRaises(ValueError):unpack_unit(pack_unit(source,saved),'比生长速率均方根误差。')
 def test_metric_guard_is_source_scoped_and_never_rewrites(self):
  self.assertFalse(metric_guard('Growth-rate MSE values','比生长速率均方根误差')[0])
  self.assertTrue(metric_guard('MSE and RMSE values','均方误差和均方根误差')[0])
  self.assertTrue(metric_guard('RMSE values','均方根误差')[0])
  self.assertTrue(metric_guard('MSE values','均方误差')[0])

class RecoveryTests(unittest.TestCase):
 def fixture(self):
  source,saved=mask_tex('Growth $x=1$ increases.');unit={'id':'a','source':source,'saved':saved,'key':'legacy'};candidate=source.replace('Growth','生长').replace('increases.','增加。')
  receipt={'candidate':candidate,'source_sha256':source_contract(unit),'context_sha256':sha('ctx'),'candidate_sha256':sha(candidate),'checks':'1111','issues':[],'receipt_sha256':'real-response'}
  state={'units':{'a':{'accepted':False,'candidate':'坏译文','drafts':['d1','d2'],'reviews':['r1'],'recovery_drafts':['s1','s2'],'recovery_reviews':[],'history':[]}},'requests':{}}
  return unit,receipt,state
 def test_matching_receipt_restores_only_unaccepted_preserving_all_counts(self):
  unit,receipt,state=self.fixture();before=copy.deepcopy(state['units']['a']);state['units']['b']={'accepted':True,'candidate':'既有通过'};approved=copy.deepcopy(state['units']['b'])
  restored=restore_verified([unit],state,'ctx',{'a':receipt})
  self.assertEqual(restored,['a']);self.assertTrue(state['units']['a']['accepted']);self.assertEqual(state['units']['b'],approved)
  for k in ['drafts','reviews','recovery_drafts','recovery_reviews']:self.assertEqual(state['units']['a'][k],before[k])
 def test_changed_protected_value_or_context_cannot_import(self):
  unit,receipt,state=self.fixture();unit['saved']=[s.replace('x=1','x=999') for s in unit['saved']]
  with self.assertRaises(ValueError):restore_verified([unit],state,'ctx',{'a':receipt})
  unit,receipt,state=self.fixture()
  with self.assertRaises(ValueError):restore_verified([unit],state,'other',{'a':receipt})
 def test_candidate_tampering_and_known_negative_cannot_restore(self):
  unit,receipt,state=self.fixture();receipt['candidate']='替换'
  with self.assertRaises(ValueError):restore_verified([unit],state,'ctx',{'a':receipt})
 def test_pending_patch_keeps_unaccepted_and_uses_existing_review_counter(self):
  from translation_recovery import recover_checkpoint
  unit,receipt,state=self.fixture();receipt['evidence']={'response':'real-response'}
  edit={'source_sha256':source_contract(unit),'context_sha256':sha('ctx'),'base_candidate_sha256':sha(receipt['candidate']),'source_excerpt':'Growth $x=1$ increases.','before':'生长','after':'菌体生长'}
  config={'archives':[{'directory':'a','journal':'b'}],'blocked_units':{'a':'known bad'},'pending_patches':{'a':edit}}
  with patch('translation_recovery.archive_index',return_value={'a':receipt}):
   recover_checkpoint([unit],state,'ctx',config,Path('.'))
  r=state['units']['a'];self.assertFalse(r['accepted']);self.assertTrue(r['needs_review']);self.assertEqual(r['reviews'],['r1']);self.assertEqual(r['drafts'],['d1','d2'])
  old=copy.deepcopy(state)
  with patch('translation_recovery.archive_index',return_value={'a':receipt}):recover_checkpoint([unit],state,'ctx',config,Path('.'))
  self.assertEqual(state,old)
 def test_archive_requires_actual_matching_transport_and_response(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'request_payloads').mkdir();(root/'responses').mkdir();(root/'reports/translation_units').mkdir(parents=True)
   unit,receipt,state=self.fixture();unit['key']=sha('ctx'+'\0'+unit['source']);unit['id']=unit['key'][:16]
   restore=lambda s:TOKEN.sub(lambda m:unit['saved'][int(m.group()[9:15])],s)
   pair={'id':unit['id'],'en':restore(unit['source']),'zh':restore(receipt['candidate'])};req={'system':'review','payload':{'units':[pair]},'role':'reviewer'};binding=sha(json.dumps([req['system'],req['payload'],req['role']],ensure_ascii=False,sort_keys=True))
   row={'id':unit['id'],'meaning_preserved':True,'no_omissions':True,'quantities_preserved':True,'uncertainty_preserved':True,'issues':[]}
   (root/'request_payloads'/(binding+'.json')).write_text(json.dumps(req),encoding='utf-8');(root/'responses'/(binding+'.json')).write_text(json.dumps({'text':json.dumps({'units':[row]}),'finish_reason':'stop'}),encoding='utf-8')
   (root/'reports/translation_units'/(unit['key'][:24]+'.json')).write_text(json.dumps({'source_sha256':unit['key'],'text':receipt['candidate']}),encoding='utf-8')
   (root/'strict_final_audit.json').write_text(json.dumps({'status':'PASS','current_translation_receipts':{unit['id']:[{'binding':binding}]}}),encoding='utf-8')
   journal=root/'requests.jsonl';journal.write_text('',encoding='utf-8')
   with self.assertRaises(ValueError):archive_index([unit],'ctx',root,journal)
   transport={'scope':'transport','status':'RETURNED','binding':binding,'started_epoch':1,'provider':'freeai','model':'qwen7b'};journal.write_text(json.dumps(transport)+'\n',encoding='utf-8')
   proofs=archive_index([unit],'ctx',root,journal)
   self.assertIn(unit['id'],proofs)
   current=root/'current';(current/'request_payloads').mkdir(parents=True);(current/'responses').mkdir()
   newer={**req,'system':'newer-review'};newbinding=sha(json.dumps([newer['system'],newer['payload'],newer['role']],ensure_ascii=False,sort_keys=True))
   (current/'request_payloads'/(newbinding+'.json')).write_text(json.dumps(newer),encoding='utf-8')
   (current/'responses'/(newbinding+'.json')).write_text(json.dumps({'text':json.dumps({'units':[{**row,'issues':['lost limitation']}]}),'finish_reason':'stop'}),encoding='utf-8')
   with journal.open('a',encoding='utf-8') as f:f.write(json.dumps({**transport,'binding':newbinding,'started_epoch':2})+'\n')
   with self.assertRaises(ValueError):archive_index([unit],'ctx',root,journal,current)

   (root/'responses'/(binding+'.json')).write_text(json.dumps({'text':json.dumps({'units':[{**row,'issues':['missing qualification']}]}),'finish_reason':'stop'}),encoding='utf-8')
   with self.assertRaises(ValueError):archive_index([unit],'ctx',root,journal)

if __name__=='__main__':unittest.main()
