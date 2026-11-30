"""Generic offline selected-repair admission fixtures; never a model approval."""
import copy,hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from synthesis_pipeline import initialize,units,contract_digest,matrix_for_unit,unit_evidence,read
import repair_resume as repair
sha=lambda value:hashlib.sha256(value).hexdigest()

class SelectedRepair(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name);self.run=self.root/'run';self.run.mkdir()
  self.old='\\section{Model}\n\nOld objective interpretation.\n\nOld transfer interpretation.'
  self.new='\\section{Model}\n\nCorrected kinetic interpretation.\n\nCorrected conditional transfer interpretation.'
  (self.run/'review_en.tex').write_text(self.old);initialize(self.run)
  plan=read(self.run/'synthesis_plan.json');unit=units(self.old)[0]
  self.contract=contract_digest(plan,matrix_for_unit(self.run,'unit_001'),unit_evidence(self.run,unit,plan['units'][0]),'unit_001')
  self.folder=self.run/'synthesis_candidates';self.folder.mkdir()
  self.record={'status':'needs_revision','unit_id':'unit_001','candidate_sha256':sha(self.old.encode()),'source_sha256':sha(self.old.encode()),'unit_source_sha256':unit['source_sha256'],'contract_sha256':self.contract,'history':[{'accepted':False,'note':'preserved'}],'open_major_issues':['ISSUE1']}
  (self.folder/'unit_001.tex').write_text(self.old);self.write(self.folder/'unit_001.json',self.record)
  source=self.root/'primary.txt';source.write_text('kinetic parameters are learned; uncertainty is conditional')
  candidate=self.root/'selected.tex';candidate.write_text(self.new)
  audit={'unit_id':'unit_001','candidate_sha256':sha(self.old.encode()),'findings':[{'id':'ISSUE1','severity':'major','passage':'Old objective interpretation.','problem':'Wrong operator','targeted_change':'Correct kinetic interpretation'},{'id':'ISSUE2','severity':'minor','passage':'Old transfer interpretation.','problem':'Wrong scope','targeted_change':'Correct conditional interpretation'}]}
  self.write(self.root/'audit.json',audit)
  quote='kinetic parameters';bundle={'unit_id':'unit_001','candidate_sha256':sha(self.new.encode()),'base_sha256':sha(self.old.encode()),'candidate_file_sha256':sha(candidate.read_bytes()),'sources':{'study':{'text_file':'primary.txt','text_sha256':sha(source.read_bytes()),'doi':'test-source','quotes':[{'id':'q1','exact_quote':quote,'locator':'Synthetic line1','source_start_char':0,'source_end_char':len(quote),'quote_sha256':sha(quote.encode())}]}},'issues':[{'id':'ISSUE1','candidate_exact_correction':'Corrected kinetic interpretation.','evidence_quote_ids':['q1']},{'id':'ISSUE2','candidate_exact_correction':'Corrected conditional transfer interpretation.','evidence_quote_ids':['q1']}],'coherence_checks':{'changed_paragraph_indices_zero_based':[1,2]}}
  self.write(self.root/'bundle.json',bundle)
  self.binding={'artifact_root':str(self.root),'candidate_file':str(candidate),'candidate_sha256':sha(self.new.encode()),'base_candidate_sha256':sha(self.old.encode()),'source_sha256':sha(self.old.encode()),'contract_sha256':self.contract,'evidence_bundle':self.bound(self.root/'bundle.json'),'source_audit':self.bound(self.root/'audit.json'),'authorized_issue_ids':['ISSUE1','ISSUE2'],'expected_reviews_remaining':3,'expected_changed_paragraphs':2}
  self.state={'tasks':{'unit_001':{'status':'blocked_scientific','visits':2,'open_major_issues':['ISSUE1']}},'strict_resume_budget':{'sentinel':'retained','units':{'unit_001':{'writer':2,'reviewer':0}},'reservations':[{'role':'reviewer'}]}}
 def write(self,path,value):path.write_text(json.dumps(value),encoding='utf-8')
 def bound(self,path):return {'path':str(path),'sha256':sha(path.read_bytes())}
 def stage(self):
  self.assertIsNotNone(repair,'Selected repair loader has not been implemented')
  with patch.object(repair,'_remaining',side_effect=lambda state,key,role:0 if role=='writer' else 3):
   return repair.stage_selected_repair(self.run,self.state,'unit_001',self.binding)
 def test_stage_is_unaccepted_and_keeps_visits_history_and_budgets(self):
  before=copy.deepcopy(self.state['strict_resume_budget']);result=self.stage()
  self.assertEqual(result['candidate_text'],self.new)
  self.assertEqual(self.state['tasks']['unit_001']['visits'],2)
  self.assertEqual(self.state['strict_resume_budget'],before)
  saved=read(self.folder/'unit_001.json')
  self.assertEqual(saved['status'],'review_pending');self.assertEqual(saved['history'],self.record['history'])
  self.assertEqual(saved['open_major_issues'],['ISSUE1'])
  self.assertFalse((self.folder/'accepted').exists())
  self.assertEqual(repair.review_context_for_unit(self.run,'unit_001',self.new,self.contract),result['review_context'])
 def test_source_tampering_rejects_before_any_candidate_mutation(self):
  (self.root/'primary.txt').write_text('changed source')
  with self.assertRaises(ValueError):self.stage()
  self.assertEqual((self.folder/'unit_001.tex').read_text(),self.old)
 def test_same_rejected_hash_is_not_a_repair(self):
  self.binding['candidate_sha256']=self.binding['base_candidate_sha256']
  with self.assertRaises(ValueError):self.stage()
 def test_same_pending_receipt_can_resume_but_rejected_same_text_cannot(self):
  self.stage()
  with patch.object(repair,'_remaining',side_effect=lambda state,key,role:0 if role=='writer' else 2):
   result=repair.stage_selected_repair(self.run,self.state,'unit_001',self.binding)
  self.assertEqual(result['candidate_text'],self.new)
  saved=read(self.folder/'unit_001.json');saved['status']='needs_revision';self.write(self.folder/'unit_001.json',saved)
  with self.assertRaises(ValueError):self.stage()
 def test_changed_contract_or_no_remaining_review_fails_closed(self):
  self.binding['contract_sha256']='bad'
  with self.assertRaises(ValueError):self.stage()

if __name__=='__main__':unittest.main()
