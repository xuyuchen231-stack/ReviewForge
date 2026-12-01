import tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
class DeliveryTests(unittest.TestCase):
 def test_unlimited_session_still_bounds_each_compile(self):
  from autonomous_delivery import deliver_outputs
  with tempfile.TemporaryDirectory() as folder:
   run=Path(folder);out=run/'output';out.mkdir()
   (out/'review_en.tex').write_text(r'\documentclass[twocolumn]{article}\begin{document}Result.\end{document}')
   with patch('reviewforge_v4.compile_tex',return_value={'status':'FAILED','pdf':None}) as build,patch('publication_export.reconcile_pdf_references',side_effect=lambda folder,source,build,*a,**kw:(source,build,{'status':'FAILED'})):
    deliver_outputs(run,{'deadline':float('inf')},{'accepted_units':0},lambda *a:None,False,allow_refinement=False,source_ready=True)
   self.assertEqual(build.call_args.kwargs['timeout_seconds'],600)

 def test_failed_build_without_pdf_does_not_crash_or_translate(self):
  from autonomous_delivery import deliver_outputs
  with tempfile.TemporaryDirectory() as folder:
   run=Path(folder);out=run/'output';out.mkdir()
   (out/'review_en.tex').write_text(r'\documentclass[twocolumn]{article}\begin{document}Result.\end{document}',encoding='utf-8')
   report={'accepted_units':0}
   with patch('reviewforge_v4.compile_tex',return_value={'status':'FAILED','pdf':None}),patch('publication_export.reconcile_pdf_references',side_effect=lambda folder,source,build,*a,**kw:(source,build,{'status':'FAILED'})),patch('reviewforge_v4.generate_chinese_body') as translate:
    deliver_outputs(run,{'deadline':time.time()+1800},report,lambda *a:None,True,allow_refinement=False,source_ready=True)
   translate.assert_not_called()
   self.assertEqual(report['translation'],'not_run_english_build_failed')

 def test_export_repairs_observed_literal_newline_without_touching_nu(self):
  from publication_export import prepare_two_column_export
  source=r'\documentclass{article}\begin{document}Authors et al.\nsimilarly report $\nu=1$.\end{document}'
  result=prepare_two_column_export(source)
  self.assertNotIn(r'\nsimilarly',result)
  self.assertIn(r'\nu=1',result)

 def test_unresolved_prose_list_does_not_spend_translation_calls(self):
  from autonomous_delivery import deliver_outputs
  with tempfile.TemporaryDirectory() as folder:
   run=Path(folder);out=run/'output';out.mkdir()
   (out/'review_en.tex').write_text(r'\documentclass[twocolumn]{article}\begin{document}\begin{enumerate}\item\label{step:a}A.\end{enumerate}See \ref{step:a}.\end{document}',encoding='utf-8')
   report={'accepted_units':1}
   with patch('reviewforge_v4.compile_tex',return_value={'status':'PASS','layout_status':'PASS'}),patch('publication_export.reconcile_pdf_references',side_effect=lambda folder,source,build,*a,**kw:(source,build,{'status':'NOT_APPLICABLE'})),patch('reviewforge_v4.generate_chinese_body') as translate:
    deliver_outputs(run,{'deadline':time.time()+1800},report,lambda *a:None,True,allow_refinement=False)
   translate.assert_not_called()
   self.assertEqual(report['translation'],'not_run_presentation_needs_revision')
 def test_failed_planned_figures_cannot_be_marked_technically_ready(self):
  import json
  from autonomous_delivery import deliver_outputs
  with tempfile.TemporaryDirectory() as t:
   run=Path(t);out=run/'output';out.mkdir()
   (out/'review_en.tex').write_text(r'\documentclass[twocolumn]{article}\begin{document}Scientific result.\end{document}',encoding='utf-8')
   (run/'publication_figure_plan.json').write_text(json.dumps({'figures':[{'id':'missing','source_keys':['Unknown']}]}),encoding='utf-8')
   report={'accepted_units':1}
   with patch('reviewforge_v4.compile_tex',return_value={'status':'PASS','layout_status':'PASS','visual_status':'PASS'}),patch('publication_export.reconcile_pdf_references',side_effect=lambda folder,source,build,*a,**kw:(source,build,{'status':'NOT_APPLICABLE'})):
    deliver_outputs(run,{'deadline':time.time()+1800},report,lambda *a:None,False,allow_refinement=False)
   self.assertEqual(report['figures']['status'],'FAILED')
   self.assertFalse(report['publication_acceptance']['technical_ready'])
 def test_editorial_deadline_is_enforced_on_request_state_and_restored(self):
  from autonomous_delivery import deliver_outputs
  with tempfile.TemporaryDirectory() as t:
   run=Path(t);out=run/'output';out.mkdir()
   (out/'review_en.tex').write_text(r'\documentclass[twocolumn]{article}\begin{document}Scientific result.\end{document}',encoding='utf-8')
   state={'deadline':time.time()+1800};seen=[]
   def refinement(source,folder,chat,deadline,**kwargs):
    seen.append(deadline);self.assertEqual(state['delivery_request_deadline'],deadline)
    self.assertEqual(deadline,state['deadline']-120)
    return {'status':'PAUSED','versions':{}}
   with patch.dict('os.environ',{'RF_MANUSCRIPT_REFINEMENT':'1'}),patch('editorial_refinement.refine',side_effect=refinement),patch('reviewforge_v4.compile_tex',return_value={'status':'SKIPPED'}),patch('publication_export.reconcile_pdf_references',side_effect=lambda folder,source,build,*a,**kw:(source,build,{'status':'NOT_APPLICABLE'})):
    deliver_outputs(run,state,{'accepted_units':1},lambda *a:None,False)
   self.assertEqual(len(seen),1);self.assertNotIn('delivery_request_deadline',state)
 def test_unbreakable_math_is_reported_instead_of_switching_to_full_width(self):
  from autonomous_delivery import deliver_outputs
  from manuscript_integrity import citekeys
  import json
  with tempfile.TemporaryDirectory() as t:
   run=Path(t);out=run/'output';out.mkdir();source='\\documentclass[twocolumn]{article}\n\\begin{document}\n\\begin{equation}a=b\\end{equation}\\cite{A}\n\\end{document}'
   p=out/'review_en.tex';p.write_text(source,encoding='utf-8');calls=[]
   def build(*args,**kwargs):
    calls.append(p.read_text(encoding='utf-8'))
    if len(calls)==1:return {'status':'PASS','layout_status':'FAILED','layout':{'overflows':['Overfull \\hbox (100pt too wide)'],'unresolved':[],'missing_glyphs':[],'overflow_details':[{'kind':'hbox','start_line':3,'amount_pt':100}]}}
    if len(calls)==2:return {'status':'PASS','layout_status':'FAILED','layout':{'overflows':['Overfull \\vbox (1.8pt too high)'],'unresolved':[],'missing_glyphs':[]}}
    return {'status':'PASS','layout_status':'PASS','layout':{'overflows':[],'unresolved':[],'missing_glyphs':[]}}
   report={'accepted_units':1}
   with patch('reviewforge_v4.compile_tex',side_effect=build):deliver_outputs(run,{'deadline':time.time()+1800},report,lambda *a:None,False)
   self.assertEqual(len(calls),1)
   self.assertNotIn(r'\onecolumn',calls[0]);self.assertNotIn(r'\begin{strip}',calls[0])
   self.assertIn(r'\begin{equation}a=b\end{equation}',calls[0]);self.assertEqual(citekeys(source),citekeys(calls[0]))
   self.assertEqual(report['review_en_build']['layout_status'],'FAILED')

 def test_unresolved_citations_do_not_trigger_formatting_recovery(self):
  from autonomous_delivery import deliver_outputs
  with tempfile.TemporaryDirectory() as t:
   run=Path(t);out=run/'output';out.mkdir();(out/'review_en.tex').write_text(r'\documentclass[twocolumn]{article}\begin{document}Text\end{document}')
   with patch('reviewforge_v4.compile_tex',return_value={'status':'PASS','layout_status':'FAILED','layout':{'overflows':['Overfull \\hbox'],'unresolved':['Citation undefined'],'missing_glyphs':[]}}) as build:
    deliver_outputs(run,{'deadline':time.time()+1800},{'accepted_units':1},lambda *a:None,False)
   self.assertEqual(build.call_count,1)
 def test_stale_chinese_is_quarantined_and_english_build_precedes_translation(self):
  from autonomous_delivery import deliver_outputs
  with tempfile.TemporaryDirectory() as t:
   run=Path(t);out=run/'output';out.mkdir();(out/'review_en.tex').write_text('current English');(out/'review_zh.tex').write_text('stale Chinese');(out/'output').mkdir();(out/'output/review_zh.pdf').write_bytes(b'stale')
   state={'deadline':time.time()+1800};report={'accepted_units':1};order=[]
   def build(w,name,**kw):order.append(name);return {'status':'PASS','pdf':'output/'+name+'.pdf'}
   def translate(*a,**kw):
    order.append('translation');self.assertLess(kw['deadline'],state['deadline']);raise RuntimeError('provider failed')
   with patch('reviewforge_v4.compile_tex',side_effect=build),patch('reviewforge_v4.generate_chinese_body',side_effect=translate):
    deliver_outputs(run,state,report,lambda *a:None,True)
   self.assertEqual(order,['review_en','translation']);self.assertFalse((out/'review_zh.tex').exists());self.assertFalse((out/'output/review_zh.pdf').exists());self.assertEqual(report['translation'],'incomplete')
 def test_no_accepted_units_uses_no_models_or_compiler(self):
  from autonomous_delivery import deliver_outputs
  with tempfile.TemporaryDirectory() as t:
   run=Path(t);(run/'output').mkdir();state={'deadline':time.time()+1800};report={'accepted_units':0}
   with patch('reviewforge_v4.compile_tex') as build:
    deliver_outputs(run,state,report,lambda *a:self.fail('No API expected'),True)
   build.assert_not_called();self.assertEqual(report['translation'],'not_run_no_accepted_units')

 def test_until_complete_refinement_checkpoint_is_strict_json_and_callee_is_unbounded(self):
  import json
  from autonomous_delivery import deliver_outputs
  with tempfile.TemporaryDirectory() as t:
   run=Path(t);out=run/'output';out.mkdir()
   (out/'review_en.tex').write_text(r'\documentclass[twocolumn]{article}\begin{document}Scientific result.\end{document}',encoding='utf-8')
   state={'deadline':123,'active_execution_lease':{'window_mode':'until_complete','deadline_epoch':None,'work_deadline_epoch':None}};seen=[]
   def chat(*args):
    json.dumps(state,allow_nan=False)
    seen.append(state['delivery_request_deadline'])
   def refinement(source,folder,callback,deadline,**kwargs):
    self.assertEqual(deadline,float('inf'));callback('fixture',{},'writer')
    return {'status':'PAUSED','versions':{}}
   with patch.dict('os.environ',{'RF_MANUSCRIPT_REFINEMENT':'1'}),patch('editorial_refinement.refine',side_effect=refinement),patch('reviewforge_v4.compile_tex',return_value={'status':'SKIPPED'}),patch('publication_export.reconcile_pdf_references',side_effect=lambda folder,source,build,*a,**kw:(source,build,{'status':'NOT_APPLICABLE'})):
    deliver_outputs(run,state,{'accepted_units':1},chat,False)
   self.assertEqual(seen,[None]);self.assertNotIn('delivery_request_deadline',state)
   json.dumps(state,allow_nan=False)

 def test_translation_checkpoints_preserve_finite_and_until_complete_deadlines(self):
  import json
  from autonomous_delivery import deliver_outputs
  for unlimited in (False,True):
   with self.subTest(unlimited=unlimited),tempfile.TemporaryDirectory() as t:
    run=Path(t);out=run/'output';out.mkdir()
    source=r'\documentclass[twocolumn]{article}\begin{document}Scientific result.\end{document}'
    (out/'review_en.tex').write_text(source,encoding='utf-8')
    state={'deadline':time.time()+1800}
    if unlimited:state['active_execution_lease']={'window_mode':'until_complete','deadline_epoch':None,'work_deadline_epoch':None}
    seen=[];deadlines=[]
    def chat(*args):
     json.dumps(state,allow_nan=False)
     seen.append(state['delivery_request_deadline'])
    def translation(api,english,papers,workspace,deadline,**kwargs):
     deadlines.append(deadline);api.chat('fixture','fixture')
     return english
    report={'accepted_units':1}
    with patch('reviewforge_v4.generate_chinese_body',side_effect=translation),patch('reviewforge_v4.compile_tex',return_value={'status':'PASS','layout_status':'PASS'}),patch('publication_export.reconcile_pdf_references',side_effect=lambda folder,source,build,*a,**kw:(source,build,{'status':'NOT_APPLICABLE'})):
     deliver_outputs(run,state,report,chat,True,allow_refinement=False,source_ready=True)
    self.assertEqual(report['translation'],'generated');self.assertEqual(len(seen),1)
    if unlimited:self.assertEqual(deadlines,[float('inf')]);self.assertEqual(seen,[None])
    else:self.assertEqual(seen,deadlines);self.assertLess(deadlines[0],state['deadline']);self.assertGreater(deadlines[0],time.time())
    self.assertNotIn('delivery_request_deadline',state);json.dumps(state,allow_nan=False)

 def english_cache_fixture(self,run):
  import hashlib,json
  from delivery_checks import input_digests
  out=run/'output';(out/'output').mkdir(parents=True);(out/'reports').mkdir();(out/'figures').mkdir()
  (out/'review_en.tex').write_text(r'\documentclass[twocolumn]{article}\begin{document}Current English.\end{document}',encoding='utf-8')
  (out/'figures/actual.pdf').write_bytes(b'actual current figure bytes')
  (out/'output/review_en.fls').write_text('INPUT figures/actual.pdf\n',encoding='utf-8')
  (out/'output/review_en.pdf').write_bytes(b'current compiled English PDF fixture')
  digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
  report={'status':'PASS','source_sha256':digest(out/'review_en.tex'),'pdf_sha256':digest(out/'output/review_en.pdf'),'inputs':input_digests(out,'review_en')}
  (out/'reports/review_en_build.json').write_text(json.dumps(report),encoding='utf-8')
  for name in ('review_zh.tex','output/review_zh.pdf','translation_provenance.json','reports/review_zh_build.json'):
   (out/name).write_bytes(b'stale Chinese fixture')
  return out

 def test_translation_resume_keeps_only_hash_current_english_build(self):
  from autonomous_delivery import quarantine_stale_outputs
  with tempfile.TemporaryDirectory() as folder:
   run=Path(folder);out=self.english_cache_fixture(run)
   before={name:(out/name).read_bytes() for name in ('output/review_en.pdf','reports/review_en_build.json')}
   archived=quarantine_stale_outputs(run)
   for name,value in before.items():
    self.assertTrue((out/name).is_file(),name+' was wrongly quarantined')
    self.assertEqual((out/name).read_bytes(),value)
   self.assertEqual(len(archived),4)
   self.assertFalse((out/'review_zh.tex').exists());self.assertFalse((out/'output/review_zh.pdf').exists())

 def test_changed_or_missing_inputs_force_english_quarantine(self):
  from autonomous_delivery import quarantine_stale_outputs
  changes=('source','figure','missing_figure','pdf','missing_report','invalid_report')
  for change in changes:
   with self.subTest(change=change),tempfile.TemporaryDirectory() as folder:
    run=Path(folder);out=self.english_cache_fixture(run)
    if change=='source':(out/'review_en.tex').write_text('Changed source',encoding='utf-8')
    if change=='figure':(out/'figures/actual.pdf').write_bytes(b'changed figure')
    if change=='missing_figure':(out/'figures/actual.pdf').unlink()
    if change=='pdf':(out/'output/review_en.pdf').write_bytes(b'changed pdf')
    if change=='missing_report':(out/'reports/review_en_build.json').unlink()
    if change=='invalid_report':(out/'reports/review_en_build.json').write_text('[invalid JSON',encoding='utf-8')
    archived=quarantine_stale_outputs(run)
    self.assertFalse((out/'output/review_en.pdf').exists())
    self.assertFalse((out/'reports/review_en_build.json').exists())
    self.assertTrue(any(name.endswith('review_en.pdf') for name in archived))
