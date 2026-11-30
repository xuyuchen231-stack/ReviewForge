"""Public synthetic spacing regressions; no API calls or scientific approval."""
from pathlib import Path
import json,re,sys,tempfile,unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE))
from reviewforge_v4 import gate_block
from math_spacing_restore import restore_protected_math_spacing as restore
import synthesis_pipeline as synthesis


def unit(equation):
    return '\\section{Model}\nA sufficiently long original paragraph explains the assumptions and the model context.\n'+equation+'\nThe interpretation is unchanged and needs independent source-based review.\n'


class MathSpacingRestore(unittest.TestCase):
    def test_generic_dfba_spacing_restores_original_math_and_keeps_existing_gate(self):
        equation=(r'\begin{equation}\begin{aligned}'
                  r'\mathbf v^* &\in \underset{\mathbf v}{\arg\max}\;\mathbf c^\top\mathbf v,\\'
                  r'\text{subject to}\quad N\mathbf v&=\mathbf 0,\quad'
                  r'\boldsymbol\ell\leq\mathbf v\leq\mathbf u.'
                  r'\end{aligned}\label{eq:dfba}\end{equation}')
        original=unit(equation)
        candidate=original.replace(r'\;\mathbf',r'\; \mathbf')
        self.assertFalse(gate_block(original,candidate)[0])
        repaired,receipt=restore(original,candidate)
        self.assertTrue(gate_block(original,repaired)[0])
        self.assertEqual(repaired,original)
        self.assertEqual(receipt['status'],'RESTORED')
        self.assertEqual(receipt['restored_environments'],1)

    def test_explicit_spacing_controls_restore_exact_original_spaces_in_each_direction(self):
        for control in (r'\,',r'\;',r'\:',r'\!'):
            for before_spaces,after_spaces in (('', ' '),(' ','   '),('  ','')):
                old=unit(r'\begin{equation}x'+control+before_spaces+r'y=2\label{eq:x}\end{equation}')
                new=unit(r'\begin{equation}x'+control+after_spaces+r'y=2\label{eq:x}\end{equation}')
                repaired,receipt=restore(old,new)
                self.assertEqual(repaired,old)
                self.assertEqual(receipt['status'],'RESTORED')

    def test_text_url_box_label_comment_and_verb_content_is_never_normalized(self):
        protected=(r'\text{x\; y}',r'\mbox{x\; y}',r'\hbox{x\; y}',r'\url{https://x/\; y}',
                   r'\href{https://x}{x\; y}',r'\label{x\; y}',r'\verb|x\; y|',r'\operatorname{x\; y}',
                   '% x'+r'\; y'+'\n')
        for content in protected:
            old=unit(r'\begin{equation}'+content+r'\;z=2\end{equation}')
            new=old.replace(r'\; y',r'\;  y').replace(r'\;z',r'\; z')
            repaired,receipt=restore(old,new)
            self.assertEqual(repaired,new)
            self.assertNotEqual(receipt['status'],'RESTORED')
            self.assertFalse(gate_block(old,repaired)[0])

    def test_real_math_labels_commands_missing_or_extra_environment_remain_rejected(self):
        old=unit(r'\begin{equation}x\;y=2\label{eq:x}\end{equation}')
        changes=(lambda x:x.replace('=2','=3'),lambda x:x.replace('=2','=-2'),
                 lambda x:x.replace(r'\;y',r'\: y'),lambda x:x.replace('eq:x','eq:z'),
                 lambda x:x.replace(r'\end{equation}',''),
                 lambda x:x+r'\begin{equation}a=2\end{equation}')
        for change in changes:
            new=change(old).replace(r'\;y',r'\; y')
            repaired,receipt=restore(old,new)
            self.assertEqual(repaired,new)
            self.assertNotEqual(receipt['status'],'RESTORED')
            self.assertFalse(gate_block(old,repaired)[0])

    def test_plain_spaces_tabs_newlines_and_escaped_backslashes_are_not_admitted(self):
        for old,new in ((r'x y',r'x  y'),('x\\;y','x\\;\ty'),('x\\;y','x\\;\ny'),(r'x\\; y',r'x\\;  y')):
            source=unit(r'\begin{equation}'+old+r'\end{equation}')
            candidate=unit(r'\begin{equation}'+new+r'\end{equation}')
            repaired,receipt=restore(source,candidate)
            self.assertEqual(repaired,candidate)
            self.assertNotEqual(receipt['status'],'RESTORED')

    def test_all_environments_are_verified_before_any_is_restored(self):
        old=unit(r'\begin{equation}x\;y=2\end{equation}'+r'\begin{align}a&=b\end{align}')
        new=old.replace(r'\;y',r'\; y').replace('a&=b','a&=-b')
        repaired,receipt=restore(old,new)
        self.assertEqual(repaired,new)
        self.assertNotEqual(receipt['status'],'RESTORED')

    def test_unknown_unbraced_text_and_macro_redefinitions_fail_closed(self):
        for fragment in (r'\url|x\; y|',r'\text\; x',r'\catcode`\ =13 x\;y'):
            old=unit(r'\begin{equation}'+fragment+r'\end{equation}')
            new=old.replace(r'\;',r'\; ')
            repaired,receipt=restore(old,new)
            self.assertEqual(repaired,new)
            self.assertNotEqual(receipt['status'],'RESTORED')

    def test_writer_integration_preserves_raw_and_still_requires_independent_review(self):
        source=unit(r'\begin{equation}x\;y=2\label{eq:x}\end{equation}')
        raw=source.replace(r'\;y',r'\; y').strip()
        calls=[]
        def chat(system,payload,role):
            calls.append(role)
            if role=='writer':return raw
            self.assertEqual(re.findall(r'\\begin\{equation\}.*?\\end\{equation\}',payload['candidate'],re.S),
                             re.findall(r'\\begin\{equation\}.*?\\end\{equation\}',source,re.S))
            excerpt='The interpretation is unchanged and needs independent source-based review.'
            return json.dumps({'accept':False,'criteria':{k:{'status':'fail','explanation':'Offline fixture: no scientific approval','passages':[excerpt]} for k in synthesis.CRITERIA},
                               'issues':[{'id':'fixture_only','severity':'major','locator':'Model','reason':'Offline fixture intentionally rejects','required_evidence_or_change':'Independent scientific assessment remains necessary'}],
                               'resolved_issue_ids':[],'resolutions':[]})
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'review_en.tex').write_text(source,encoding='utf-8')
            (root/'synthesis_plan.json').write_text(json.dumps({'units':[{'id':'unit_001','study_keys':[]}]}),encoding='utf-8')
            sys.path.insert(0,str(HERE))
            try:
                with patch.object(synthesis,'audit_contract',return_value={'ready':True}), \
                     patch.object(synthesis,'matrix_for_unit',return_value={'studies':[]}), \
                     patch.object(synthesis,'unit_evidence',return_value={}), \
                     patch.object(synthesis,'depth_contract',return_value={}), \
                     patch.object(synthesis,'contract_digest',return_value='offline-test-contract'):
                    result=synthesis.revise_unit(root,'unit_001',chat,max_rounds=1,require_calibration=False)
            finally:sys.path.remove(str(HERE))
            self.assertEqual(calls,['writer','reviewer'])
            self.assertEqual(result['status'],'needs_revision')
            self.assertFalse((root/'synthesis_candidates/accepted/unit_001.tex').exists())
            archived=list((root/'synthesis_candidates/runs').rglob('*.raw.tex'))
            self.assertEqual(len(archived),1)
            self.assertEqual(archived[0].read_text(encoding='utf-8'),raw)


if __name__=='__main__':unittest.main()
