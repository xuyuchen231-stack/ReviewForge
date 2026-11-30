import tempfile,time,unittest
from pathlib import Path
from autonomous_review import checkpoint_call

class DeliveryRequestPolicyTests(unittest.TestCase):
    def test_delivery_wrapper_keeps_bounded_bilingual_caps_and_no_reasoning(self):
        class API:
            max_tokens=12000
            def chat(self,*args,**kwargs):return 'complete result'
        with tempfile.TemporaryDirectory() as tmp:
            api=API();state={'phase':'delivery','deadline':time.time()+1200}
            for role,cap in [('writer',4000),('reviewer',1200)]:
                checkpoint_call(api,state,Path(tmp)/'state.json','translation',{'translation_request':'exact source and translation'},role)
                self.assertEqual(api.max_tokens,cap)
                self.assertEqual(api.thinking_mode,'disabled')
                self.assertIsNone(api.reasoning_effort)
            state['phase']='reviewing'
            checkpoint_call(api,state,Path(tmp)/'state.json','scientific review',{'candidate':'complete candidate','study_comparisons':[]},'reviewer')
            self.assertEqual(api.max_tokens,12000)
            self.assertIsNone(api.thinking_mode)

if __name__=='__main__':unittest.main()
