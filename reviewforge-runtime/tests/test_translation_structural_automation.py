import json
import tempfile
import unittest
from pathlib import Path

from translation_pipeline import TOKEN, mask_tex
from translation_workflow import pack_unit, unpack_unit, parse_writes, run_units, budget_used


class StructuralAutomationTests(unittest.TestCase):
    def test_exact_literal_heading_is_rebound_without_rewriting_title(self):
        source, saved = mask_tex(r'\subsection{Measurements and uncertainty}' + '\nGrowth increases.')
        packed = pack_unit(source, saved)
        repairs = []
        candidate = unpack_unit(packed, r'\subsection{测量与不确定性}' + '\n生长增加。', repairs=repairs)
        self.assertEqual(TOKEN.findall(candidate), TOKEN.findall(source))
        self.assertIn('测量与不确定性', candidate)
        self.assertEqual(repairs[0]['kind'], 'exact_literal_heading_atoms')

    def test_wrong_or_ambiguous_heading_is_not_guessed(self):
        source, saved = mask_tex(r'\section{Models}' + '\nGrowth increases.')
        packed = pack_unit(source, saved)
        for candidate in [r'\subsection{模型}' + '\n生长增加。',
                          r'\section{模型}\section{额外标题}' + '\n生长增加。',
                          r'\section{模型{新内容}}' + '\n生长增加。']:
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                unpack_unit(packed, candidate)

    def test_explicit_json_ids_recover_wrapper_format_without_guessing(self):
        self.assertEqual(parse_writes(json.dumps({'id':'a','text':'生长增加。'}), ['a']), {'a':'生长增加。'})
        self.assertEqual(parse_writes(json.dumps({'units':[{'id':'a','text':'生长增加。'}]}), ['a']), {'a':'生长增加。'})
        with self.assertRaises(ValueError):
            parse_writes('生长增加。', ['a'])
        with self.assertRaises(ValueError):
            parse_writes(json.dumps({'id':'wrong','text':'生长增加。'}), ['a'])
        with self.assertRaises(ValueError):
            parse_writes(json.dumps({'units':[{'id':'a','text':'生长增加。'},{'id':'a','text':'生长增加。'}]}), ['a'])

    def test_reordered_atoms_are_not_sorted_or_semantically_guessed(self):
        source,saved=mask_tex(r'The case 1 shown in Figure \ref{f} differs from case 2.')
        with self.assertRaisesRegex(ValueError,'reordered'):
            unpack_unit(pack_unit(source,saved),'图[[1]]中的情况[[0]]不同于情况[[2]]。')

    def test_literal_heading_does_not_spend_an_extra_writer_and_still_needs_review(self):
        source,saved=mask_tex(r'\section{Models}'+'\nGrowth increases.');seen=[]
        def call(system,payload,role):
            seen.append(role)
            return r'<u id="a">\section{模型}'+'\n生长增加。</u>' if role=='writer' else 'a 1111 -'
        with tempfile.TemporaryDirectory() as temp:
            run_units([{'id':'a','source':source,'saved':saved}],call,Path(temp),'ctx')
            self.assertEqual(seen,['writer','reviewer'])
            state=json.loads((Path(temp)/'workflow.json').read_text(encoding='utf-8'))
            event=next(x for x in state['units']['a']['history'] if 'source_bound_structural_correction' in x)
            self.assertFalse(event['accepted'])
            self.assertTrue(state['units']['a']['receipt'])

    def test_atom_order_failure_uses_second_writer_with_complete_ordered_window(self):
        import translation_workflow as workflow
        source,saved=mask_tex(r'The case 1 shown in Figure \ref{f} differs from case 2.')
        unit={'id':'a','source':source,'saved':saved};seen=[]
        def call(system,payload,role):
            seen.append(role)
            if role=='reviewer':
                self.assertIn('1',payload['units'][0]['en'])
                self.assertIn('2',payload['units'][0]['zh'])
                return 'a 1111 -'
            if len(seen)==1:
                return '<u id="a">图[[1]]中的情况[[0]]不同于情况[[2]]。</u>'
            self.assertEqual(system, workflow.COMPACT_ORDERED_REPAIR_SYSTEM)
            row=payload['units'][0]
            slots=workflow.repair_slots(pack_unit(source,saved))
            self.assertEqual(row['ordered_sequence'],slots['sequence'])
            self.assertEqual(set(slots['editable']),{'s0','s1','s2'})
            self.assertNotIn('text',row)
            self.assertNotIn('atoms',row)
            return json.dumps({'id':'a','segments':[{'id':'s0','text':'情况'},
                {'id':'s1','text':'见图'},{'id':'s2','text':'不同于情况'}]})
        with tempfile.TemporaryDirectory() as temp:
            result=run_units([unit],call,Path(temp),'complete context')
            self.assertEqual(seen,['writer','writer','reviewer'])
            state=json.loads((Path(temp)/'workflow.json').read_text(encoding='utf-8'))
            self.assertEqual(budget_used(state['units']['a'],'writer'),2)
            self.assertEqual(budget_used(state['units']['a'],'reviewer'),1)
            self.assertEqual(TOKEN.findall(result['a']),TOKEN.findall(source))
            run_units([unit],lambda *args:self.fail('Accepted complete pair was repeated'),Path(temp),'complete context')

    def test_incomplete_ordered_recovery_never_grants_third_writer_or_approval(self):
        source,saved=mask_tex('Growth $x=1$ increases.');seen=[]
        def call(system,payload,role):
            seen.append(role)
            return '<u id="a">生长[[999]]增加。</u>' if len(seen)==1 else json.dumps({'id':'a','segments':[{'id':'s0','text':'生长'}]})
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):run_units([{'id':'a','source':source,'saved':saved}],call,Path(temp),'ctx')
            self.assertEqual(seen,['writer','writer'])
            state=json.loads((Path(temp)/'workflow.json').read_text(encoding='utf-8'))
            self.assertEqual(budget_used(state['units']['a'],'writer'),2)
            self.assertFalse(state['units']['a']['accepted'])

    def test_returned_ordered_json_replays_without_spending_another_writer(self):
        from unittest.mock import patch
        import translation_workflow as workflow
        source,saved=mask_tex('Growth $x=1$ increases.');seen=[];interrupted=[False]
        def call(system,payload,role):
            seen.append(role)
            if role=='reviewer':return 'a 1111 -'
            if len(seen)==1:return '<u id="a">生长[[999]]增加。</u>'
            return json.dumps({'id':'a','segments':[{'id':'s0','text':'生长'},{'id':'s1','text':'增加。'}]})
        real=workflow.atomic_json
        def interrupt(path,value):
            if (Path(path).name=='workflow.json' and not interrupted[0]
                    and any(len(v.get('recovery_drafts',[]))==1 for v in value.get('units',{}).values())
                    and any(v.get('status')=='RETURNED' and not v.get('applied') for v in value.get('requests',{}).values())):
                interrupted[0]=True
                raise OSError('saved ordered result before checkpoint application')
            return real(path,value)
        with tempfile.TemporaryDirectory() as temp:
            units=[{'id':'a','source':source,'saved':saved}]
            with patch('translation_workflow.atomic_json',side_effect=interrupt),self.assertRaises(OSError):
                run_units(units,call,Path(temp),'ctx')
            self.assertEqual(seen,['writer','writer'])
            run_units(units,call,Path(temp),'ctx')
            self.assertEqual(seen,['writer','writer','reviewer'])


if __name__=='__main__':unittest.main()
