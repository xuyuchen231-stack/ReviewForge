import copy,unittest
from autonomous_review import choose_task

class PreparedPriorityTests(unittest.TestCase):
    def test_valid_preparation_is_used_before_new_extraction_despite_a_historical_failure(self):
        state={'tasks':{'cached':{'status':'retry','visits':1,'service_failures':1,'preparation_ready':True,'priority':19,'rhetorical_role':'body'},'new':{'status':'pending','visits':0,'service_failures':0,'preparation_ready':False,'priority':1,'rhetorical_role':'body'}}}
        before=copy.deepcopy(state)
        self.assertEqual(choose_task(state,2),'cached');self.assertEqual(state,before)
    def test_service_failure_still_defers_to_another_prepared_candidate(self):
        state={'tasks':{'cached_failed':{'status':'retry','visits':1,'service_failures':2,'preparation_ready':True},'cached_healthy':{'status':'pending','visits':0,'service_failures':0,'preparation_ready':True}}}
        self.assertEqual(choose_task(state,2),'cached_healthy')
    def test_blocked_and_budget_exhausted_cache_is_not_reopened(self):
        state={'tasks':{'blocked':{'status':'blocked_no_increment','visits':1,'preparation_ready':True},'exhausted':{'status':'retry','visits':2,'preparation_ready':True},'new':{'status':'pending','visits':0,'preparation_ready':False}}}
        before=copy.deepcopy(state);self.assertEqual(choose_task(state,2),'new');self.assertEqual(state,before)
    def test_cached_abstract_waits_for_unfinished_body(self):
        state={'tasks':{'abstract':{'status':'retry','visits':1,'preparation_ready':True,'rhetorical_role':'abstract'},'body':{'status':'pending','visits':0,'preparation_ready':False,'rhetorical_role':'body'}}}
        self.assertEqual(choose_task(state,2),'body')
if __name__=='__main__':unittest.main()
