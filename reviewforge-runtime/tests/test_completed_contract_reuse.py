import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import autonomous_review

class CompletedContractReuseTests(unittest.TestCase):
    def check(self,run,contract,proof):
        helper=getattr(autonomous_review,'completed_contract_current',None)
        self.assertTrue(callable(helper),'Missing proof-aware completed-contract handoff')
        with patch.object(autonomous_review,'current_accepted_candidate',return_value=proof):
            return helper(run,{'id':'unit_001'},'actual source',contract)
    def fixture(self,run):
        path=run/'synthesis_candidates/accepted/unit_001.json';path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'contract_sha256':'old'}))
    def test_actual_context_proof_keeps_completed_candidate_without_rewrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);self.fixture(run)
            self.assertTrue(self.check(run,'changed body contract','unchanged approved abstract'))
    def test_missing_context_proof_does_not_reuse_mismatched_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);self.fixture(run)
            self.assertFalse(self.check(run,'changed body contract',None))
    def test_original_matching_contract_keeps_existing_completed_route(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp);self.fixture(run)
            self.assertTrue(self.check(run,'old',None))

if __name__=='__main__':unittest.main()
