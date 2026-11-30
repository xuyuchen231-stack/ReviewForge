import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import autonomous_review as auto
import synthesis_pipeline as synth

class API:
 max_tokens=2500
 last_finish_reason='stop'

class ReviewProtocolEdges(unittest.TestCase):
 def test_extra_null_criterion_does_not_crash_negative_quote_recovery(self):
  candidate='The first located scientific clause. The second located scientific clause.'
  result={'accept':False,'criteria':{key:{'status':'fail','explanation':'Specific unresolved issue.','passages':['The first located scientific clause...The second located scientific clause']} for key in synth.CRITERIA},'issues':[{'id':'M1','severity':'major','locator':'First paragraph','reason':'Claim is too broad.','required_evidence_or_change':'Narrow the supported claim.'}],'resolved_issue_ids':[],'resolutions':[]}
  result['criteria']['extra']=None
  self.assertTrue(synth.validate_review_response(result,candidate))
  self.assertFalse(synth.review_verdict(result,candidate)[0])
  self.assertIsNone(result['criteria']['extra'])

 def test_failed_format_transport_retains_prior_returned_negative_review(self):
  state={'consecutive_provider_failures':2,'last_response_file':'api_responses/first.txt'}
  calls=[json.dumps({'accept':False}),RuntimeError('API attempts failed: transport unavailable')]
  def invalid(_):raise ValueError('Missing exact review evidence')
  with patch.object(auto,'checkpoint_call',side_effect=calls):
   with self.assertRaises(auto.ReviewProtocolError) as caught:
    auto.structured_call(API(),state,Path('unused.json'),'review',{},'accept',role='reviewer',validator=invalid)
  self.assertTrue(caught.exception.negative_review)
  self.assertEqual(caught.exception.response_files,['api_responses/first.txt'])
  self.assertEqual(caught.exception.retry_transport_error_type,'RuntimeError')
  self.assertEqual(state['consecutive_provider_failures'],2)

 def test_first_transport_failure_remains_transport_failure(self):
  with patch.object(auto,'checkpoint_call',side_effect=RuntimeError('API attempts failed: unavailable')):
   with self.assertRaises(RuntimeError) as caught:
    auto.structured_call(API(),{},Path('unused.json'),'review',{},'accept',role='reviewer')
  self.assertNotIsInstance(caught.exception,auto.ReviewProtocolError)

if __name__=='__main__':unittest.main()
