import json
import tempfile
import unittest
from pathlib import Path

from incremental_revision import (CHECKS, RevisionScope, prepare_review_budget_extension,
                                 prepare_revision)
from tests.test_incremental_revision import IncrementalRevisionTests


class ReviewBudgetExtensionTests(unittest.TestCase):
    def _exhaust_saved_findings(self, root):
        helper=IncrementalRevisionTests()
        run,auth,plan,evidence=helper.fixture(root)
        data=json.loads(plan.read_text(encoding='utf-8'))
        data['targets'][0]['id']='quality_051'
        data['targets'][0]['after']='Expanded comparison \\cite{old,new}.'
        plan.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        grant=json.loads(auth.read_text(encoding='utf-8'))
        from incremental_revision import file_sha
        grant['plan_sha256']=file_sha(plan)
        auth.write_text(json.dumps(grant,ensure_ascii=False,indent=2),encoding='utf-8')
        scope=prepare_revision(run,auth,plan,evidence)
        calls={'global':0,'writer':0}

        def call(system,payload,role):
            if payload.get('review_kind')=='delta_consistency':
                calls['global']+=1
                if calls['global']<3:
                    quote=('Expanded comparison \\cite{old,new}.' if calls['global']==1
                           else 'Added supported detail.')
                    return json.dumps({'accepted':False,'issues':['The same experiment is described twice.'],
                        'checks':{key:False for key in CHECKS},'repair_targets':[{'id':'quality_051',
                            'quoted_text':quote,'issue':'Combine the repeated result as one experiment.'}]})
                return json.dumps({'accepted':True,'issues':[],
                    'checks':{key:True for key in CHECKS},'repair_targets':[]})
            if role=='writer':
                calls['writer']+=1
                text=('Expanded comparison \\cite{old,new}. Reactor inputs are specified. '
                      +('Added supported detail.' if calls['writer']==1 else
                        'Added supported detail with its single-experiment boundary.'))
                return json.dumps({'text':text})
            return helper.review(system,payload,role)

        result=scope.run(call)
        self.assertEqual(result['status'],'needs_attention')
        self.assertEqual(calls,{'global':2,'writer':1})
        self.assertEqual(scope.used('quality_051','reviewer'),2)
        self.assertEqual(scope.used('quality_051','writer'),1)
        self.assertEqual(scope.used('delta_consistency','reviewer'),2)
        return scope,call,result

    def test_explicit_extension_adds_only_the_two_authorized_reviews_and_preserves_history(self):
        with tempfile.TemporaryDirectory() as temp:
            scope,call,_=self._exhaust_saved_findings(Path(temp))
            prior_target_history=json.loads(json.dumps(scope.state['revision_targets']['quality_051']['history']))
            prior_delta_history=json.loads(json.dumps(scope.state['revision_targets']['delta_consistency']['history']))
            authorization={'version':1,'authorization':'explicit_user_targeted_review_budget_extension',
                'user_instruction':'允许仅为 quality_051 追加两次定向复核（推荐）',
                'allowances':{'quality_051':{'reviewer':1},'delta_consistency':{'reviewer':1}}}

            extension=prepare_review_budget_extension(scope.directory,authorization)
            replay=prepare_review_budget_extension(scope.directory,authorization)
            self.assertEqual(replay['binding'],extension['binding'])
            scope=RevisionScope(scope.directory)
            self.assertEqual(scope.used('quality_051','reviewer'),2)
            self.assertEqual(scope.used('delta_consistency','reviewer'),2)

            result=scope.run(call)

            current=RevisionScope(scope.directory)
            self.assertEqual(result['status'],'model_review_passed')
            self.assertEqual(current.used('quality_051','reviewer'),3)
            self.assertEqual(current.used('quality_051','writer'),2)
            self.assertEqual(current.used('delta_consistency','reviewer'),3)
            self.assertEqual(current.state['revision_targets']['quality_051']['history'][:len(prior_target_history)],prior_target_history)
            self.assertEqual(current.state['revision_targets']['delta_consistency']['history'][:len(prior_delta_history)],prior_delta_history)
            ext_requests=[row for row in current._reservations().values()
                if row.get('budget_extension_binding')==extension['binding']]
            self.assertEqual(len(ext_requests),3)
            self.assertEqual(sum(row['role']=='reviewer' for row in ext_requests),2)
            # The one bound writer reservation consumes the original second draft.
            self.assertEqual(sum(row['role']=='writer' for row in ext_requests),1)
            self.assertTrue(all(row['ids'] in (['quality_051'],['delta_consistency']) for row in ext_requests))

    def test_extension_rejects_other_targets_and_more_than_one_extra_request(self):
        with tempfile.TemporaryDirectory() as temp:
            scope,_,_=self._exhaust_saved_findings(Path(temp))
            with self.assertRaisesRegex(ValueError,'exact explicit'):
                prepare_review_budget_extension(scope.directory,{
                    'version':1,'authorization':'explicit_user_targeted_review_budget_extension',
                    'user_instruction':'Attempt a broad extension.',
                    'allowances':{'quality_051':{'reviewer':2},'delta_consistency':{'reviewer':1}}})
            with self.assertRaisesRegex(ValueError,'exact explicit'):
                prepare_review_budget_extension(scope.directory,{
                    'version':1,'authorization':'explicit_user_targeted_review_budget_extension',
                    'user_instruction':'Attempt to re-review an unrelated unit.',
                    'allowances':{'quality_022':{'reviewer':1},'delta_consistency':{'reviewer':1}}})


if __name__=='__main__':unittest.main()
