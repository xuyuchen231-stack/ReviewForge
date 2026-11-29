import json,tempfile,unittest
from pathlib import Path
from translation_pipeline import mask_tex,TOKEN
from translation_workflow import pack_unit,unpack_unit,parse_writes,parse_reviews,run_units,document_units,legacy_approval,translate_tex,source_contract,repair_slots,assemble_slots

class CodecTests(unittest.TestCase):
 def test_compact_atoms_keep_model_id_unit_math_and_citation(self):
  source,saved=mask_tex(r'HM2 in 550-L reactors uses $q_P=1$ \cite{a}.')
  packed=pack_unit(source,saved)
  self.assertLess(len(packed['text']),len(source))
  self.assertNotIn('RFPROTECT',packed['text'])
  self.assertIn('HM2',[x['value'] for x in packed['atoms']])
  self.assertIn('550-L',[x['value'] for x in packed['atoms']])
  zh=packed['text'].replace(' in ','在').replace(' reactors uses ','反应器中采用').replace('.','。')
  result=unpack_unit(packed,zh)
  self.assertEqual(TOKEN.findall(source),TOKEN.findall(result))
  with self.assertRaises(ValueError):unpack_unit(packed,zh.replace('[[0]]',''))
 def test_exact_unambiguous_literal_recovery_is_lossless(self):
  source,saved=mask_tex('There are 18 batches.')
  p=pack_unit(source,saved)
  self.assertIn('RFPROTECT',unpack_unit(p,'共18个批次。'))
  with self.assertRaises(ValueError):unpack_unit(p,'共19个批次。')
 def test_table_separator_is_not_fused_with_model_id_and_next_value(self):
  source,saved=mask_tex('HM2 & 53 batches')
  p=pack_unit(source,saved)
  self.assertEqual([x['value'] for x in p['atoms']],['HM2','&','53'])
 def test_ambiguous_literals_are_not_guessed(self):
  source,saved=mask_tex('First 2 and second 2.')
  with self.assertRaises(ValueError):unpack_unit(pack_unit(source,saved),'第一组2，第二组2。')
 def test_conflicting_tagged_outputs_and_decisions_rejected(self):
  with self.assertRaises(ValueError):parse_writes('<u id="a">甲</u><u id="a">乙</u>',['a'])
  with self.assertRaises(ValueError):parse_reviews('a\t1111\t-\na\t1011\tmissing',['a'])
 def test_bullet_or_colon_negative_is_never_ignored(self):
  for line in ['- a 0000 lost limitation','a: 0000 lost limitation']:
   with self.subTest(line=line),self.assertRaises(ValueError):parse_reviews('a 1111 -\n'+line,['a'])
 def test_mixed_review_protocols_cannot_hide_rejection(self):
  with self.assertRaises(ValueError):parse_reviews('a 1111 -\n{"units":[{"id":"a","meaning_preserved":false}]}',['a'])
 def test_spaced_explicit_review_bits_are_parsed_without_new_request(self):
  self.assertFalse(parse_reviews('a\t0\t0\t0\t1\tMSE translated as RMSE',['a'])['a']['accepted'])
  self.assertTrue(parse_reviews('a\t1\t1\t1\t1\t-',['a'])['a']['accepted'])
 def test_review_requires_complete_checks_and_keeps_negative_reason(self):
  self.assertFalse(parse_reviews('a 1111 duplicated clause',['a'])['a']['accepted'])
  self.assertTrue(parse_reviews('a\t1111\t-',['a'])['a']['accepted'])
  with self.assertRaises(ValueError):parse_reviews('a 111 -',['a'])

class SlotRecoveryTests(unittest.TestCase):
 def test_fixed_atoms_never_requested_back_from_model(self):
  source,saved=mask_tex('Growth $x=1$ increases.')
  packed=pack_unit(source,saved);slots=repair_slots(packed)
  self.assertEqual(len(slots['editable']),2)
  self.assertEqual([x['fixed'] for x in slots['sequence'] if 'fixed' in x],['$x=1$'])
  text=assemble_slots(packed,slots,{'segments':[{'id':'s0','text':'生长'},{'id':'s1','text':'增加。'}]})
  self.assertIn('RFPROTECT',text)
  with self.assertRaises(ValueError):assemble_slots(packed,slots,{'segments':[{'id':'s0','text':'生长'}]})
 def test_slot_recovery_rejects_duplicate_or_extra_segments(self):
  source,saved=mask_tex('Growth increases.');p=pack_unit(source,saved);s=repair_slots(p)
  with self.assertRaises(ValueError):assemble_slots(p,s,{'segments':[{'id':'s0','text':'增加。'},{'id':'s0','text':'重复。'}]})

class WorkflowTests(unittest.TestCase):
 def test_protected_source_change_cannot_reuse_approval(self):
  tex=r'\documentclass{article}\begin{document}Growth $x=1$ increases.\end{document}'
  def call(system,payload,role):
   if role=='writer':return ''.join('<u id="'+u['id']+'">'+u['text'].replace('Growth','生长').replace('increases.','增加。')+'</u>' for u in payload['units'])
   return '\n'.join(u['id']+' 1111 -' for u in payload['units'])
  with tempfile.TemporaryDirectory() as d:
   translate_tex(tex,Path(d),call)
   before=(Path(d)/'reports/bilingual_workflow/workflow.json').read_bytes()
   with self.assertRaises(ValueError):translate_tex(tex.replace('x=1','x=999'),Path(d),lambda *a:self.fail('Changed source sent'))
   self.assertEqual(before,(Path(d)/'reports/bilingual_workflow/workflow.json').read_bytes())
 def test_source_contract_ignores_unreferenced_atoms(self):
  source,saved=mask_tex('Growth $x=1$ increases.')
  self.assertEqual(source_contract({'source':source,'saved':saved}),source_contract({'source':source,'saved':saved+['irrelevant']}))

 def test_last_recovery_response_replayed_after_interrupted_checkpoint(self):
  from unittest.mock import patch
  import translation_workflow as workflow
  source,saved=mask_tex('Growth increases.');unit={'id':'a','source':source,'saved':saved};count=[0];failed=[False]
  def call(system,payload,role):
   count[0]+=1
   if role=='reviewer':return 'a 1111 -'
   if 'sequence' in payload:
    return '{"segments":[{"id":"s0","text":"生长增加。"}]}'
   return 'invalid'
  real=workflow.atomic_json
  def interrupt(path,value):
   if Path(path).name=='workflow.json' and any(len(r.get('recovery_drafts',[]))==1 for r in value.get('units',{}).values()) and any(r['status']=='RETURNED' and not r.get('applied') for r in value.get('requests',{}).values()) and not failed[0]:
    failed[0]=True;raise OSError('checkpoint interruption')
   return real(path,value)
  with tempfile.TemporaryDirectory() as d:
   with patch('translation_workflow.atomic_json',side_effect=interrupt):
    with self.assertRaises(OSError):run_units([unit],call,Path(d),'ctx')
   path=Path(d)/'workflow.json';state=json.loads(path.read_text(encoding='utf-8'));state['finished_epoch']=1;path.write_text(json.dumps(state),encoding='utf-8')
   before=count[0];result=run_units([unit],call,Path(d),'ctx')
   self.assertEqual(result['a'],'生长增加。');self.assertEqual(count[0]-before,1)
 def test_structural_failure_uses_fixed_slots_then_full_pair_review(self):
  source,saved=mask_tex('Growth $x=1$ increases.');seen=[]
  def call(system,payload,role):
   seen.append((role,'sequence' in payload))
   if role=='reviewer':return 'a 1111 -'
   if 'sequence' in payload:return json.dumps({'segments':[{'id':'s0','text':'生长'},{'id':'s1','text':'增加。'}]})
   return '<u id="a">生长[[999]]增加。</u>'
  with tempfile.TemporaryDirectory() as d:
   result=run_units([{'id':'a','source':source,'saved':saved}],call,Path(d),'ctx')
   self.assertEqual(seen,[('writer',False),('writer',True),('reviewer',False)])
   state=json.loads((Path(d)/'workflow.json').read_text(encoding='utf-8'))
   self.assertEqual(len(state['units']['a']['drafts']),1);self.assertEqual(len(state['units']['a']['recovery_drafts']),1)
 def test_document_route_preserves_title_math_and_approved_prior(self):
  tex=r'\documentclass{article}\title{Models}\begin{document}Growth $x=1$ increases.\end{document}'
  def call(system,payload,role):
   if role=='writer':return ''.join('<u id="'+u['id']+'">'+u['text'].replace('Models','模型').replace('Growth','生长').replace('increases.','增加。')+'</u>' for u in payload['units'])
   return '\n'.join(u['id']+' 1111 -' for u in payload['units'])
  with tempfile.TemporaryDirectory() as d:
   zh=translate_tex(tex,Path(d),call)
   self.assertIn(r'\title{模型}',zh);self.assertIn('$x=1$',zh)
   again=translate_tex(tex,Path(d),lambda *a:self.fail('Complete route resent'))
   self.assertEqual(zh,again)
 def test_known_rejected_candidate_not_reaudited_without_change(self):
  source,saved=mask_tex('Growth increases.');seen=[]
  unit={'id':'a','source':source,'saved':saved,'rejected':{'candidate':'生长增加。','reason':'wrong meaning','receipt_sha256':'old-negative'}}
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):run_units([unit],lambda s,p,r:seen.append(r) or '<u id="a">生长增加。</u>',Path(d),'ctx')
   self.assertNotIn('reviewer',seen)
 def test_only_rejected_candidate_repaired_and_positive_units_reused(self):
  source,saved=mask_tex('Growth increases.')
  units=[{'id':'a','source':source,'saved':saved},{'id':'b','source':source.replace('Growth','Product'),'saved':saved}]
  seen=[]
  def call(system,payload,role):
   seen.append((role,[x['id'] for x in payload['units']]))
   if role=='writer':return ''.join('<u id="'+r['id']+'">'+('生长增加。' if r['id']=='a' else '产物增加。')+'</u>' for r in payload['units'])
   return '\n'.join(r['id']+'\t1111\t-' for r in payload['units'])
  with tempfile.TemporaryDirectory() as d:
   result=run_units(units,call,Path(d),'ctx',historical={'a':{'drafts':0,'reviews':0,'unknown_charge_attempts':1}})
   count=len(seen);again=run_units(units,lambda *a:self.fail('Approved unit resent'),Path(d),'ctx')
   self.assertEqual(result,again);self.assertEqual(count,2)
   state=json.loads((Path(d)/'workflow.json').read_text(encoding='utf-8'))
   self.assertEqual(state['units']['a']['historical'],{'drafts':0,'reviews':0,'unknown_charge_attempts':1})
 def test_review_rejection_requires_new_candidate_before_new_review(self):
  source,saved=mask_tex('Growth increases.');seen=[]
  def call(system,payload,role):
   seen.append(role)
   return '<u id="a">生长增加。</u>' if role=='writer' else 'a\t1011\tomission'
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError):run_units([{'id':'a','source':source,'saved':saved}],call,Path(d),'ctx')
   self.assertEqual(seen.count('reviewer'),1)
 def test_interrupted_request_is_not_blindly_resent(self):
  source,saved=mask_tex('Growth increases.')
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(OSError):run_units([{'id':'a','source':source,'saved':saved}],lambda *a:(_ for _ in ()).throw(OSError('lost')),Path(d),'ctx')
   with self.assertRaises(ValueError):run_units([{'id':'a','source':source,'saved':saved}],lambda *a:self.fail('Repeated uncertain send'),Path(d),'ctx')
 def test_corrupted_accepted_checkpoint_is_rejected(self):
  source,saved=mask_tex('Growth increases.')
  with tempfile.TemporaryDirectory() as d:
   call=lambda sys,p,role:'<u id="a">生长增加。</u>' if role=='writer' else 'a 1111 -'
   run_units([{'id':'a','source':source,'saved':saved}],call,Path(d),'ctx')
   p=Path(d)/'workflow.json';state=json.loads(p.read_text(encoding='utf-8'));state['units']['a']['candidate']='改变的量';p.write_text(json.dumps(state),encoding='utf-8')
   with self.assertRaises(ValueError):run_units([{'id':'a','source':source,'saved':saved}],lambda *a:self.fail('Changed approval resent'),Path(d),'ctx')

if __name__=='__main__':unittest.main()
