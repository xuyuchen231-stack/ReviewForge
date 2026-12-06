"""Regressions for the actual slot drift, orphan article and window findings."""
import json
import tempfile
import unittest
from pathlib import Path

from translation_pipeline import mask_tex
from translation_source_transition import source_binding,source_snapshot
from translation_workflow import (WRITE_SYSTEM,REVIEW_SYSTEM,pack_unit,run_units,
                                 source_contract,sha,budget_used)


class AutomaticWholeUnitTests(unittest.TestCase):
    def unit(self,source,identifier='a'):
        source,saved=mask_tex(source)
        return {'id':identifier,'source':source,'saved':saved}

    def test_many_atoms_start_with_one_whole_unit_not_slots(self):
        unit=self.unit('Inputs $a=1$, $b=2$, $c=3$ and $d=4$ predict biomass.\n\n')
        calls=[]
        def call(system,payload,role):
            calls.append(role)
            if role=='writer':
                self.assertNotIn('sequence',payload)
                self.assertEqual(payload['units'][0]['text'],pack_unit(unit['source'],unit['saved'])['text'])
                return '<u id="a">输入[[0]]、[[1]]、[[2]]和[[3]]用于预测生物量。</u>'
            return 'a 1111 -'
        with tempfile.TemporaryDirectory() as tmp:
            run_units([unit],call,Path(tmp),'ctx')
            state=json.loads((Path(tmp)/'workflow.json').read_text(encoding='utf-8'))
            self.assertEqual(calls,['writer','reviewer'])
            self.assertEqual(budget_used(state['units']['a'],'writer'),1)

    def test_standard_review_includes_readonly_mid_sentence_neighbor(self):
        units=[self.unit('The model supplies biomass and ','a'),self.unit('specific product rates.\n\n','b')]
        def call(system,payload,role):
            if role=='writer':return '<u id="a">该模型提供生物量和</u>\n<u id="b">比产物形成速率。</u>'
            self.assertEqual(payload['units'][0]['boundary_context']['next'],'b')
            self.assertNotIn('b',payload['read_only_boundary_context'])
            self.assertEqual(next(row['en'] for row in payload['units'] if row['id']=='b'),'specific product rates.\n\n')
            self.assertIn('Resolve a boundary_context ID against units first',system)
            self.assertIn('not review targets',system)
            return 'a 1111 -\nb 1111 -'
        with tempfile.TemporaryDirectory() as tmp:run_units(units,call,Path(tmp),'ctx')

    def seed(self,root,unit,system,payload,role,candidate=None):
        key=sha(json.dumps([system,payload,role],ensure_ascii=False,sort_keys=True))
        record={'source_sha256':source_contract(unit),'historical':{},'drafts':[],'reviews':[],
                'accepted':False,'history':[],'reason':'Current fault at4.3%'}
        record['drafts' if role=='writer' else 'reviews']=[key]
        if candidate:record.update(candidate=candidate,candidate_sha256=sha(candidate),needs_review=True)
        state={'binding':source_binding([unit],'ctx'),'source_manifest':source_snapshot([unit],'ctx'),
               'requests':{key:{'role':role,'ids':['a'],'status':'RETURNED','applied':False,'epoch':1}},'units':{'a':record}}
        (root/'requests').mkdir();(root/'responses').mkdir()
        (root/'workflow.json').write_text(json.dumps(state),encoding='utf-8')
        (root/'requests'/(key+'.json')).write_text(json.dumps({'binding':key,'system':system,'payload':payload,'role':role,'ids':['a'],'epoch':1}),encoding='utf-8')
        return key

    def test_pending_whole_writer_cache_keeps_original_fault_hint_and_key(self):
        unit=self.unit('The model predicts biomass.\n\n')
        payload={'context':'ctx','units':[{'id':'a','text':unit['source'],'atoms':[],'fault_hint':'Old exact fault2%'}]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);key=self.seed(root,unit,WRITE_SYSTEM,payload,'writer')
            (root/'responses'/(key+'.json')).write_text(json.dumps({'binding':key,'text':'<u id="a">该模型预测生物量。</u>'}),encoding='utf-8')
            def call(system,payload,role):
                self.assertEqual(role,'reviewer','Original pending writer response must be reused')
                return 'a 1111 -'
            run_units([unit],call,root,'ctx')
            state=json.loads((root/'workflow.json').read_text(encoding='utf-8'))
            self.assertEqual(state['units']['a']['drafts'],[key])

    def test_pending_standard_review_cache_keeps_original_envelope(self):
        unit=self.unit('The model predicts biomass.\n\n');candidate='该模型预测生物量。'
        payload={'context':'ctx','units':[{'id':'a','en':unit['source'],'zh':candidate}]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);key=self.seed(root,unit,REVIEW_SYSTEM,payload,'reviewer',candidate)
            (root/'responses'/(key+'.json')).write_text(json.dumps({'binding':key,'text':'a 1111 -'}),encoding='utf-8')
            run_units([unit],lambda *a:self.fail('Exact saved review must not be resent'),root,'ctx')
            state=json.loads((root/'workflow.json').read_text(encoding='utf-8'))
            self.assertEqual(state['units']['a']['reviews'],[key])
            self.assertEqual(state['units']['a']['receipt']['receipt_sha256'],key)

    def test_second_existing_writer_gets_concrete_numeric_feedback(self):
        unit=self.unit('The fourth experiment has NRMSE4.3\\%.\n\n')
        seen=[]
        def call(system,payload,role):
            if role=='writer':
                seen.append(payload['units'][0])
                return '<u id="a">第四次实验的NRMSE为[[0]][[1]]。</u>' if len(seen)>1 else '<u id="a">第三次实验的NRMSE为[[0]][[1]]。</u>'
            return 'a 1111 -' if len(seen)>1 else 'a 0111 4.3% belongs to the fourth experiment, not third.'
        with tempfile.TemporaryDirectory() as tmp:
            run_units([unit],call,Path(tmp),'ctx')
            self.assertIn('4.3%',seen[1]['fault_hint'])


class SourceProvenLocalRepairs(unittest.TestCase):
    def unit(self,source):
        source,saved=mask_tex(source);return {'id':'a','source':source,'saved':saved}

    def test_article_percentage_and_cpu_cost_without_touching_values(self):
        from translation_workflow import repair_source_prose
        unit=self.unit('A reduction of94.4\\% and a43.4\\% CPU decrease.')
        text=unit['source'].replace('A reduction of','降低了').replace('and a',', a').replace(' CPU decrease.','的CPU时间减少。')
        fixed,edits=repair_source_prose(unit,text)
        self.assertNotIn(', a',fixed);self.assertIn('CPU开销降低',fixed)
        self.assertTrue(edits)

    def test_variable_a_and_explicit_cpu_time_are_never_erased(self):
        from translation_workflow import repair_source_prose
        unit=self.unit('Parameter a is $a=1$ and CPU time decreases.')
        text=unit['source'].replace('Parameter','参数').replace('is','为').replace('and CPU time decreases.','且CPU时间减少。')
        fixed,edits=repair_source_prose(unit,text)
        self.assertEqual((fixed,edits),(text,[]))

    def test_ordinal_metric_pair_can_fix_the_documented_other_product_error(self):
        from translation_workflow import repair_source_prose
        unit=self.unit('Product NRMSE of5.8\\% in closed-loop evaluation of the third fermentation and4.3\\% in open-loop validation of the fourth.')
        tags=pack_unit(unit['source'],unit['saved'])['atoms']
        value=lambda n:tags[n]['original']
        candidate='第三次发酵闭环评估中的产物NRMSE为'+value(0)+value(1)+'，另一产物NRMSE为'+value(2)+value(3)+'，对应第四次发酵的开环验证。'
        fixed,edits=repair_source_prose(unit,candidate)
        self.assertIn('第四次发酵的产物NRMSE为'+value(2)+value(3),fixed)
        self.assertNotIn('另一产物',fixed);self.assertTrue(edits)


if __name__=='__main__':unittest.main()
