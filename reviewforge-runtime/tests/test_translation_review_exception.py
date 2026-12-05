import copy,json,tempfile,time,unittest
from pathlib import Path
from translation_workflow import sha,source_contract,budget_used
from translation_source_transition import source_binding


class AuthorizedReviewTests(unittest.TestCase):
    def fixture(self):
        units=[{'id':i,'source':f'The {i} model predicts biomass.\n\n','saved':[]} for i in ('a','b','c','kept')]
        state={'binding':source_binding(units,'ctx'),'requests':{},'units':{}}
        for u in units:
            state['units'][u['id']]={'source_sha256':source_contract(u),'candidate':'模型预测生物量。',
                'candidate_sha256':sha('模型预测生物量。'),'accepted':u['id']=='kept',
                'drafts':['d1','d2'],'reviews':['r1','r2'],'history':[{'review':'r2','accepted':False}],
                'rejected_candidate_sha256':sha('旧的错误译文')}
        grant={'status':'AUTHORIZED_BY_USER','user_instruction':'Only these3 each one independent review.',
               'authorized_epoch':time.time(),'workflow_binding':state['binding'],'context_sha256':sha('ctx'),
               'units':{i:{'source_sha256':state['units'][i]['source_sha256'],
                           'candidate_sha256':state['units'][i]['candidate_sha256'],
                           'original_review_used':2,'extra_reviews':1} for i in ('a','b','c')}}
        return units,state,grant

    def test_exact_authorized_units_once_preserve_old_counts_and_kept(self):
        from translation_review_exception import review_authorized
        units,state,grant=self.fixture();original=copy.deepcopy(state);calls=[]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'workflow.json').write_text(json.dumps(state),encoding='utf-8')
            def call(system,payload,role):
                calls.append(payload);self.assertEqual(role,'reviewer')
                self.assertEqual([r['id'] for r in payload['units']],['a','b','c'])
                return 'a 1111 -\nb 1111 -\nc 1111 -'
            final=review_authorized(units,'ctx',root,grant,call)
            self.assertTrue(all(final['units'][i]['accepted'] for i in ('a','b','c')))
            self.assertEqual(final['units']['kept'],original['units']['kept'])
            for i in ('a','b','c'):
                r=final['units'][i]
                self.assertEqual(r['reviews'],['r1','r2'])
                self.assertEqual(r['history'][0],original['units'][i]['history'][0])
                self.assertEqual(len(r['authorized_reviews']),1)
                self.assertEqual(budget_used(r,'reviewer'),3)
            review_authorized(units,'ctx',root,grant,lambda *a:self.fail('duplicate API request'))
            self.assertEqual(len(calls),1)

    def test_negative_is_retained_and_cannot_be_retried(self):
        from translation_review_exception import review_authorized
        units,state,grant=self.fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'workflow.json').write_text(json.dumps(state),encoding='utf-8')
            final=review_authorized(units,'ctx',root,grant,lambda *a:'a 1111 -\nb 0111 Missing qualification\nc 1111 -')
            self.assertFalse(final['units']['b']['accepted'])
            self.assertIn('Missing qualification',final['units']['b']['reason'])
            again=review_authorized(units,'ctx',root,grant,lambda *a:self.fail('negative resent'))
            self.assertFalse(again['units']['b']['accepted'])

    def test_one_source_adjudication_preserves_rejection_and_other_units(self):
        from unittest.mock import patch
        from translation_review_exception import review_authorized
        units,state,grant=self.fixture()
        for identifier in ('b','c'):
            state['units'][identifier]['accepted']=True
        grant['units']={'a':grant['units']['a']}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'workflow.json').write_text(json.dumps(state),encoding='utf-8')
            rejected=review_authorized(units,'ctx',root,grant,lambda *a:'a 0111 Wrong attribution')
            source_grant=dict(grant,primary_evidence={'model':'mimo-v2.6-flash:free',
                'root':tmp,'images':[{'page_id':'source:1'}],'excerpt':'Table: 18% at switch A',
                'prior_rejection_binding':rejected['units']['a']['authorized_reviews'][0]})
            def source_review(system,payload,role):
                self.assertEqual([row['id'] for row in payload['units']],['a'])
                self.assertEqual(payload['primary_evidence'],source_grant['primary_evidence'])
                return 'a 1111 -'
            with patch('multimodal_request.build_content'):
                result=review_authorized(units,'ctx',root,source_grant,source_review)
                review_authorized(units,'ctx',root,source_grant,lambda *a:self.fail('duplicate source review'))
            self.assertEqual(result['status'],'PASS')
            self.assertEqual(budget_used(result['units']['a'],'reviewer'),4)
            self.assertEqual(result['units']['a']['history'][:-1],rejected['units']['a']['history'])
            self.assertEqual(result['units']['kept'],state['units']['kept'])

    def test_changed_pair_or_included_accepted_content_refused(self):
        from translation_review_exception import review_authorized
        for change in ('candidate','scope','authorization'):
            units,state,grant=self.fixture()
            if change=='candidate':state['units']['a']['candidate']='不同模型。'
            elif change=='scope':grant['units']['kept']=dict(grant['units']['a'])
            else:grant['status']='PROPOSED_NOT_AUTHORIZED'
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);(root/'workflow.json').write_text(json.dumps(state),encoding='utf-8')
                with self.assertRaises(ValueError):review_authorized(units,'ctx',root,grant,lambda *a:self.fail('unauthorized call'))

    def test_missing_response_is_not_blindly_resent(self):
        from translation_review_exception import review_authorized
        units,state,grant=self.fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'workflow.json').write_text(json.dumps(state),encoding='utf-8')
            def fail(*a):raise TimeoutError('unknown network charge')
            with self.assertRaises(TimeoutError):review_authorized(units,'ctx',root,grant,fail)
            with self.assertRaises(ValueError):review_authorized(units,'ctx',root,grant,lambda *a:self.fail('blind resend'))

    def test_cached_review_cannot_hide_original_history_or_historical_loss(self):
        from translation_review_exception import review_authorized
        for field in ('history','historical'):
            units,state,grant=self.fixture()
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);path=root/'workflow.json';path.write_text(json.dumps(state),encoding='utf-8')
                review_authorized(units,'ctx',root,grant,lambda *a:'a 1111 -\nb 1111 -\nc 1111 -')
                changed=json.loads(path.read_text(encoding='utf-8'))
                if field=='history':changed['units']['a']['history'].pop(0)
                else:changed['units']['a']['historical']={'reviews':99}
                path.write_text(json.dumps(changed),encoding='utf-8')
                with self.assertRaises(ValueError):review_authorized(units,'ctx',root,grant,lambda *a:self.fail('resent'))

    def test_nonfinite_authorization_time_refused(self):
        from translation_review_exception import review_authorized
        for value in (float('nan'),float('inf')):
            units,state,grant=self.fixture();grant['authorized_epoch']=value
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);(root/'workflow.json').write_text(json.dumps(state),encoding='utf-8')
                with self.assertRaises(ValueError):review_authorized(units,'ctx',root,grant,lambda *a:self.fail('invalid authorization sent'))

    def test_mid_sentence_neighbor_is_readonly_not_a_review_target(self):
        from translation_review_exception import review_authorized
        units,state,grant=self.fixture();units[0]['source']='The model predicts biomass and '
        state['units']['a']['source_sha256']=source_contract(units[0]);state['binding']=source_binding(units,'ctx')
        grant['workflow_binding']=state['binding'];grant['units']['a']['source_sha256']=source_contract(units[0])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'workflow.json').write_text(json.dumps(state),encoding='utf-8')
            def check(system,payload,role):
                self.assertIn('b',payload['read_only_boundary_context'])
                self.assertEqual(payload['units'][0]['boundary_context']['next'],'b')
                return 'a 1111 -\nb 1111 -\nc 1111 -'
            review_authorized(units,'ctx',root,grant,check)


if __name__=='__main__':unittest.main()
