import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


class PortableExportTests(unittest.TestCase):
    def test_formal_exporter_exists(self):
        self.assertIsNotNone(importlib.util.find_spec('portable_export'))
    def test_portable_float_pages_are_compact_without_touching_body_or_column_geometry(self):
        from portable_export import portable_fonts
        source='\\documentclass[a4paper,twocolumn]{article}\n\\usepackage[left=13.5mm,right=13.5mm]{geometry}\n\\begin{document}\nUnchanged $x=y$.\\end{document}\n'
        result,changes=portable_fonts(source,'en')
        self.assertIn(r'\setlength{\@fpsep}{10pt}',result)
        self.assertEqual(result.split(r'\begin{document}')[1],source.split(r'\begin{document}')[1])
        self.assertIn(r'\usepackage[left=13.5mm,right=13.5mm]{geometry}',result)
        self.assertTrue(any('float' in c for c in changes))

    def test_portable_preamble_preserves_exact_body_and_disallows_unknown_font_options(self):
        from portable_export import portable_fonts
        body='\n中文 $x=1$ \\cite{a}.\n\\end{document}\n'
        source='\\documentclass[a4paper,twocolumn]{article}\n\\usepackage{ctex}\n\\setmainfont{Times New Roman}\n\\begin{document}'+body
        result,changes=portable_fonts(source,'zh')
        self.assertEqual(result.split(r'\begin{document}',1)[1],body)
        self.assertIn('fontset=none',result)
        self.assertIn('Path=fonts/fandol/',result)
        self.assertTrue(changes)
        with self.assertRaises(ValueError):portable_fonts(source.replace('{Times New Roman}','[Path=C:/private/]{Unknown}'),'zh')

    def test_plain_xelatex_article_loads_fontspec_without_manuscript_specific_preamble(self):
        from portable_export import portable_fonts
        source=r'\documentclass[a4paper,twocolumn]{article}\begin{document}Unchanged.\end{document}'
        result,_=portable_fonts(source,'en')
        self.assertIn(r'\usepackage{fontspec}',result)
        self.assertEqual(result.split(r'\begin{document}',1)[1],source.split(r'\begin{document}',1)[1])

    def test_cjk_lines_count_as_columns_without_latin_length_threshold(self):
        from portable_export import actual_two_column_occupancy
        class Rectangle:width=600
        class Page:
            rect=Rectangle()
            def get_text(self,kind):
                return [(35,30+n*12,280,40+n*12,'中文'*13,0,0) for n in range(6)]+[(320,30+n*12,565,40+n*12,'中文'*13,0,0) for n in range(6)]
        self.assertTrue(actual_two_column_occupancy(Page(),250))

    def test_private_and_missing_dependencies_block_packaging(self):
        from portable_export import copy_dependencies
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);project=root/'project';project.mkdir()
            (root/'private.tex').write_text('secret',encoding='utf-8')
            for source in (r'\input{../private}',r'\includegraphics{missing}'):
                with self.assertRaises(ValueError):copy_dependencies(root,project,{'review_en.tex':source})

    def test_cached_output_tampering_is_not_silently_rebuilt(self):
        from portable_export import verified_cache,sha
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);artifact=folder/'file.pdf';artifact.write_bytes(b'actual bytes')
            receipt={'binding':'abc','outputs':{'file.pdf':sha(artifact)}}
            (folder/'packaging_verification.json').write_text(json.dumps(receipt),encoding='utf-8')
            self.assertEqual(verified_cache(folder,'abc')['binding'],'abc')
            artifact.write_bytes(b'stale')
            with self.assertRaises(ValueError):verified_cache(folder,'abc')

    def test_actual_delivery_calls_bilingual_packager_after_translation(self):
        from unittest.mock import patch
        from autonomous_delivery import _compact_publication
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for lang in ('en','zh'):(root/f'review_{lang}.tex').write_text('source',encoding='utf-8')
            report={'translation':'generated','review_en_build':{'status':'PASS'},'review_zh_build':{'status':'PASS'}}
            with patch('portable_export.package_bilingual',return_value={'status':'CLEAN_COMPILE_PASS_VISUAL_REVIEW_REQUIRED'}) as package,patch('result_retention.publish_latest',return_value={'status':'NOT_PUBLISHED'}):
                result=_compact_publication(root,root,report)
            package.assert_called_once_with(root)
            self.assertEqual(result['overleaf']['status'],'CLEAN_COMPILE_PASS_VISUAL_REVIEW_REQUIRED')

    def test_compile_process_can_use_explicit_noninteractive_environment(self):
        import os,sys
        from bounded_process import run_process_tree
        result=run_process_tree([sys.executable,'-c','import os; print(os.environ["RF_TEST_ENV"])'],timeout=10,env=dict(os.environ,RF_TEST_ENV='noninteractive'))
        self.assertEqual(result.stdout.strip(),'noninteractive')

    def test_cleanup_preserves_portable_export_cache_evidence(self):
        from result_retention import prune_build_artifacts
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);proof=root/'portable_exports/hash/verification/review_en.aux';proof.parent.mkdir(parents=True)
            proof.write_text('Actual compiler proof',encoding='utf-8');(root/'native.aux').write_text('derived',encoding='utf-8')
            prune_build_artifacts(root)
            self.assertTrue(proof.exists())
            self.assertFalse((root/'native.aux').exists())

    def test_explicit_hashed_figure_sources_are_portable_but_private_files_are_not(self):
        from portable_export import copy_explicit_extras,sha
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);project=root/'project';project.mkdir()
            script=root/'figure_sources/build.py';script.parent.mkdir();script.write_text('print("Rebuild sourced figure")')
            names=copy_explicit_extras(root,project,{'figure_sources/build.py':sha(script)})
            self.assertEqual(names,['figure_sources/build.py'])
            self.assertEqual((project/'figure_sources/build.py').read_bytes(),script.read_bytes())
            for bad in ['../private.py','.env','logs/requests.jsonl']:
                with self.assertRaises(ValueError):copy_explicit_extras(root,project,{bad:'0'*64})
            with self.assertRaises(ValueError):copy_explicit_extras(root,project,{'figure_sources/build.py':'0'*64})


if __name__=='__main__':unittest.main()
