import json
import tempfile
import unittest
from pathlib import Path

from translation_workflow import run_units,sha,source_contract,pack_unit,unpack_unit
from translation_pipeline import mask_tex


class AutomaticSurfacePipelineTests(unittest.TestCase):
    source='The proxy is unreliable if the imposed viable fraction is wrong.'
    old='若 imposed 活性分数有误，代理指标不可靠。'

    def test_caption_quantifier_is_fixed_before_unpack_language_guard(self):
        source,saved=mask_tex('Validation in three DS2 experiments.')
        events=[]
        candidate=unpack_unit(pack_unit(source,saved),'DS[[0]]三组实验中的验证。',events)
        self.assertIn('三组DS',candidate)
        self.assertEqual(events[0]['kind'],'source_bound_dataset_quantifier')

    def prior(self,reviews=1):
        unit={'id':'a','source':self.source,'saved':[]}
        unit['prior']={'source_sha256':source_contract(unit),'context_sha256':sha('ctx'),
            'candidate':self.old,'candidate_sha256':sha(self.old),'checks':'1111','issues':[],
            'receipt_sha256':'old-positive'}
        historical={'a':{'reviews':['old-review-'+str(i) for i in range(reviews)],'drafts':['old-writer']}}
        return unit,historical

    def test_first_draft_surface_repair_precedes_one_normal_review(self):
        seen=[]
        def call(system,payload,role):
            seen.append(role)
            if role=='writer':return '<u id="a">'+self.old+'</u>'
            self.assertNotIn('imposed',payload['units'][0]['zh'])
            self.assertIn('预设的',payload['units'][0]['zh'])
            return 'a 1111 -'
        with tempfile.TemporaryDirectory() as temp:
            result=run_units([{'id':'a','source':self.source,'saved':[]}],call,Path(temp),'ctx')
            self.assertNotIn('imposed',result['a']);self.assertEqual(seen,['writer','reviewer'])

    def test_old_defective_pair_uses_only_remaining_original_review(self):
        unit,historical=self.prior();seen=[]
        def call(system,payload,role):
            seen.append(role);self.assertEqual(role,'reviewer')
            self.assertNotIn('imposed',payload['units'][0]['zh'])
            return 'a 1111 -'
        with tempfile.TemporaryDirectory() as temp:
            run_units([unit],call,Path(temp),'ctx',historical=historical)
            self.assertEqual(seen,['reviewer'])
            run_units([unit],lambda *args:self.fail('Completed corrected pair was reviewed again'),Path(temp),'ctx',historical=historical)

    def test_old_exhausted_pair_is_blocked_without_api_or_new_allowance(self):
        unit,historical=self.prior(2)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                run_units([unit],lambda *args:self.fail('Exhausted review must not send'),Path(temp),'ctx',historical=historical)
            state=json.loads((Path(temp)/'workflow.json').read_text(encoding='utf-8'))
            self.assertFalse(state['units']['a']['accepted'])

    def test_unknown_residual_uses_only_original_remaining_writer_and_review(self):
        unit,historical=self.prior()
        unit['source']='The underlying kinetics remain uncertain.'
        unit['prior'].update(source_sha256=source_contract(unit),candidate='underlying 动力学仍不确定。',
                             candidate_sha256=sha('underlying 动力学仍不确定。'))
        seen=[]
        def call(system,payload,role):
            seen.append(role)
            if role=='writer':
                self.assertEqual(payload['units'][0]['text'],unit['source'])
                return '<u id="a">其内在动力学仍不确定。</u>'
            self.assertNotIn('underlying',payload['units'][0]['zh'])
            return 'a 1111 -'
        with tempfile.TemporaryDirectory() as temp:
            result=run_units([unit],call,Path(temp),'ctx',historical=historical)
            self.assertEqual(seen,['writer','reviewer'])
            self.assertIn('不确定',result['a'])

    def test_unknown_cached_residual_with_spent_writer_budget_does_not_send(self):
        unit,historical=self.prior()
        unit['source']='The underlying kinetics remain uncertain.'
        unit['prior'].update(source_sha256=source_contract(unit),candidate='underlying 动力学仍不确定。',
                             candidate_sha256=sha('underlying 动力学仍不确定。'))
        historical['a']['drafts'].append('second-writer')
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                run_units([unit],lambda *args:self.fail('No writer budget remains'),Path(temp),'ctx',historical=historical)


if __name__=='__main__':unittest.main()
