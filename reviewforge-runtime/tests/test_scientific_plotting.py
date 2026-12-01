import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
from unittest.mock import patch


class ScientificPlottingTests(unittest.TestCase):
    def fixture(self, root):
        quote='RMSE comparison, Table 4\nXr 0.1060 0.9255 0.1037 0.9288\nC 0.1243 0.8520 0.0367 0.9871\nN 0.0080 0.9790 0.0076 0.9810\nPHA 0.1737 0.6628 0.0857 0.9179\n'
        (root/'table.txt').write_text(quote,encoding='utf-8')
        with (root/'data.csv').open('w',encoding='utf-8',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=['category','baseline','value','source_id','source_record'])
            writer.writeheader()
            for line in quote.splitlines()[1:]:
                values=line.split();writer.writerow(dict(category=values[0],baseline=values[1],value=values[3],source_id='luna2021',source_record=line))
        digest=lambda name:hashlib.sha256((root/name).read_bytes()).hexdigest()
        return {'schema':1,'id':'rmse_example','backend':'python','kind':'paired_comparison',
            'conclusion':'Fitted error reductions differ by state; this is not independent validation.',
            'title':'State-dependent fitted errors','metric':'RMSE','unit':'g/L',
            'comparison_group':'Luna2021 DS1 fits','evaluation_kind':'fit','data':{'path':'data.csv','sha256':digest('data.csv')},
            'sources':[{'id':'luna2021','kind':'published_table','doi':'10.3390/pr9091560','citekey':'luna2021',
                'path':'table.txt','sha256':digest('table.txt'),'quote':quote,'locator':'Table4, RMSE columns; DS1 fitting',
                'comparison_group':'Luna2021 DS1 fits','evaluation_kind':'fit','unit':'g/L','numeric_columns':{'baseline':0,'value':2}}],
            'baseline_label':'Mechanistic','value_label':'Hybrid','uncertainty':'not_reported',
            'width_mm':183,'height_mm':100,'show_relative_change':True}

    def test_public_renderer_exists(self):
        self.assertIsNotNone(importlib.util.find_spec('scientific_plotting'),'No source-bound scientific plotting runner exists')

    def test_exact_data_and_sources_render_auditable_outputs_and_cache(self):
        from scientific_plotting import render
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec=self.fixture(root)
            report=render(spec,root,root/'out')
            self.assertEqual(report['status'],'RENDERED_PENDING_REVIEW')
            self.assertFalse(report['semantic_verification'])
            self.assertEqual(report['rows_used'],4)
            folder=Path(report['directory'])
            for name in ('figure.pdf','figure.svg','figure.png','source_data.csv','plot.py','plot_spec.json','scientific_plotting.py'):
                self.assertTrue((folder/name).is_file(),name)
            first=hashlib.sha256((folder/'figure.pdf').read_bytes()).hexdigest()
            with patch('scientific_plotting._render_python',side_effect=AssertionError('Valid cache rerendered')):
                again=render(spec,root,root/'out')
            self.assertTrue(again['cache_reused'])
            self.assertEqual(first,hashlib.sha256((folder/'figure.pdf').read_bytes()).hexdigest())

    def test_changed_data_or_wrong_source_value_rejected(self):
        from scientific_plotting import render
        for update_hash in (False,True):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);spec=self.fixture(root)
                path=root/'data.csv';path.write_text(path.read_text(encoding='utf-8').replace('0.1037','0.0010',1),encoding='utf-8')
                if update_hash:spec['data']['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
                with self.assertRaises(ValueError):render(spec,root,root/'out')
                self.assertFalse((root/'out').exists())

    def test_unknown_source_protocol_mismatch_or_path_escape_rejected(self):
        from scientific_plotting import validate_spec
        for fault in ('source','protocol','path','uncertainty','source_id_path'):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);spec=self.fixture(root)
                if fault=='source':spec['sources']=[]
                elif fault=='protocol':spec['sources'][0]['comparison_group']='independent DS2'
                elif fault=='path':spec['sources'][0]['path']='../table.txt'
                elif fault=='source_id_path':
                    spec['sources'][0]['id']='../../outside'
                    path=root/'data.csv';path.write_bytes(path.read_bytes().replace(b'luna2021',b'../../outside'))
                    spec['data']['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
                else:spec['uncertainty']='fabricated_CI'
                with self.assertRaises(ValueError):validate_spec(spec,root)

    def test_modified_output_never_reused_as_current(self):
        from scientific_plotting import render
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec=self.fixture(root);report=render(spec,root,root/'out')
            (Path(report['directory'])/'figure.pdf').write_bytes(b'old publication')
            with self.assertRaises(ValueError):render(spec,root,root/'out')

    def test_unsupported_backend_never_returns_old_output(self):
        from scientific_plotting import render
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec=self.fixture(root);spec['backend']='origin'
            with self.assertRaises((ValueError,RuntimeError)):render(spec,root,root/'out')
            self.assertFalse((root/'out').exists())

    def test_editable_bundle_runs_without_runtime_and_omits_full_article(self):
        from scientific_plotting import render
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec=self.fixture(root)
            path=root/'table.txt';path.write_text('Private unrelated full paper\n'+spec['sources'][0]['quote'],encoding='utf-8')
            spec['sources'][0]['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
            report=render(spec,root,root/'out');folder=Path(report['directory'])
            self.assertNotIn('Private unrelated', (folder/'sources/luna2021.txt').read_text(encoding='utf-8'))
            result=subprocess.run([sys.executable,'-B',str(folder/'plot.py')],cwd=folder,capture_output=True,text=True,timeout=45)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_actual_figure_plan_uses_quantitative_renderer(self):
        from publication_figures import render_concept,validate_plan
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);plot=self.fixture(root)
            plan={'id':'rmse_plot','layout':'scientific_plot','source_keys':['luna2021'],'plot':plot,
                'data_root':str(root),'span':'double','caption':'State-specific DS1 fitted RMSE',
                'after_heading':r'\section{Results}','lead_in':'See {FIG}.'}
            validate_plan(plan,{'luna2021'})
            report=render_concept(plan,root/'figures')
            self.assertTrue((root/'figures/rmse_plot.pdf').is_file())
            self.assertFalse(report['semantic_verification'])

    def test_snapshot_copies_only_bound_inputs_and_plan_runs_from_another_cwd(self):
        from publication_figures import snapshot_scientific_plan,add_planned_figures
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);plot=self.fixture(root);run=root/'run';run.mkdir()
            (root/'private.env').write_text('never copied',encoding='utf-8')
            plan={'figures':[{'id':'state_errors','layout':'scientific_plot','source_keys':['luna2021'],
                'plot':plot,'data_root':'.','span':'double','caption':'DS1 fitted RMSE',
                'after_heading':r'\section{Results}','lead_in':'Figure {FIG} compares fitted errors.'}]}
            (root/'publication_figure_plan.json').write_text(json.dumps(plan),encoding='utf-8')
            snapshot=snapshot_scientific_plan(root,run)
            self.assertFalse((run/'scientific_plot_inputs/state_errors/private.env').exists())
            tex=r'\section{Results}'+'\nSome discussion.\n'+r'\begin{thebibliography}{1}\bibitem{luna2021}Luna.\end{thebibliography}'
            result,report=add_planned_figures(tex,snapshot,run/'output')
            self.assertEqual(report['model_calls'],0)
            self.assertIn(r'\label{fig:rf-state_errors}',result)


if __name__=='__main__':unittest.main()
