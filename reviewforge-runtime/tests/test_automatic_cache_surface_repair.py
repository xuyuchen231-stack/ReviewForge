import copy
import unittest

from translation_workflow import budget_used, sha, source_contract


class AutomaticCacheSurfaceTests(unittest.TestCase):
    def fixture(self):
        unit={'id':'one','source':'The proxy is unreliable if the imposed viable fraction is wrong.','saved':[]}
        candidate='若 imposed 活性分数有误，代理指标不可靠。'
        context='fermentation'
        record={'source_sha256':source_contract(unit),'candidate':candidate,'candidate_sha256':sha(candidate),
                'accepted':True,'drafts':['old-draft'],'reviews':['old-review'],'history':[{'review':'old-review','accepted':True}],
                'receipt':{'source_sha256':source_contract(unit),'context_sha256':sha(context),
                           'candidate_sha256':sha(candidate),'checks':'1111','issues':[],'receipt_sha256':'old-review'}}
        return unit,context,{'units':{'one':record},'requests':{'old-review':{'status':'RETURNED'}},'status':'PASS'}

    def test_known_defect_stages_only_corrected_pair_without_spending_or_resetting(self):
        from translation_cache_repair import audit_cached_candidates
        unit,context,state=self.fixture();before=copy.deepcopy(state)
        result,audit=audit_cached_candidates([unit],state,context)
        row=result['units']['one']
        self.assertEqual(state,before)
        self.assertFalse(row['accepted']);self.assertTrue(row['needs_review'])
        self.assertNotIn('imposed',row['candidate']);self.assertIn('预设的',row['candidate'])
        self.assertEqual(row['history'][0],before['units']['one']['history'][0])
        self.assertEqual(row['rejected_candidate_sha256'],sha(before['units']['one']['candidate'].strip()))
        self.assertNotIn('receipt',row)
        for role in ['writer','reviewer']:self.assertEqual(budget_used(row,role),budget_used(before['units']['one'],role))
        self.assertEqual(result['requests'],before['requests'])
        self.assertEqual(audit['staged'],['one']);self.assertEqual(audit['new_review_allowances'],0)

    def test_repeated_audit_is_idempotent(self):
        from translation_cache_repair import audit_cached_candidates
        unit,context,state=self.fixture();once,_=audit_cached_candidates([unit],state,context)
        twice,audit=audit_cached_candidates([unit],once,context)
        self.assertEqual(twice,once);self.assertEqual(audit['staged'],[])

    def test_exhausted_original_review_budget_remains_unaccepted(self):
        from translation_cache_repair import audit_cached_candidates
        unit,context,state=self.fixture();state['units']['one']['reviews'].append('second-review')
        result,audit=audit_cached_candidates([unit],state,context)
        self.assertFalse(result['units']['one']['accepted']);self.assertFalse(result['units']['one']['needs_review'])
        self.assertEqual(budget_used(result['units']['one'],'reviewer'),2)
        self.assertEqual(audit['blocked_review_budget'],['one'])

    def test_good_approved_pair_is_byte_equivalent_and_not_requeued(self):
        from translation_cache_repair import audit_cached_candidates
        unit,context,state=self.fixture();row=state['units']['one'];row['candidate']='若预设的活性分数有误，代理指标不可靠。'
        row['candidate_sha256']=row['receipt']['candidate_sha256']=sha(row['candidate'])
        result,audit=audit_cached_candidates([unit],state,context)
        self.assertEqual(result,state);self.assertEqual(audit['staged'],[])

    def test_forged_old_receipt_cannot_be_laundered_through_repair(self):
        from translation_cache_repair import audit_cached_candidates
        unit,context,state=self.fixture();state['units']['one']['receipt']['candidate_sha256']='0'*64
        with self.assertRaises(ValueError):audit_cached_candidates([unit],state,context)


if __name__=='__main__':unittest.main()
