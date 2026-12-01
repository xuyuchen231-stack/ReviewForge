import hashlib
import tempfile
import unittest
from pathlib import Path

from delivery_checks import build_is_current, input_digests
from result_retention import prune_build_artifacts


class CompilerInputRetentionTests(unittest.TestCase):
    def test_cleanup_preserves_bilingual_compiler_input_proof(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out/'output').mkdir()
            (out/'figures').mkdir()
            reports = {}
            for language in ('en','zh'):
                name = 'review_'+language
                source = out/(name+'.tex')
                pdf = out/'output'/(name+'.pdf')
                source.write_text('Source for '+language,encoding='utf-8')
                pdf.write_bytes(b'Compiled current PDF '+language.encode())
                figure = out/'figures'/('actual_'+language+'.pdf')
                figure.write_bytes(b'Actual figure '+language.encode())
                recorder = out/'output'/(name+'.fls')
                recorder.write_text('INPUT figures/'+figure.name+'\n',encoding='utf-8')
                reports[name] = {'status':'PASS',
                    'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
                    'pdf_sha256':hashlib.sha256(pdf.read_bytes()).hexdigest(),
                    'inputs':input_digests(out,name)}
                self.assertTrue(build_is_current(out,name,reports[name]))
            prune_build_artifacts(out,remove_page_images=False)
            for name, report in reports.items():
                self.assertTrue(build_is_current(out,name,report),
                    'Cleanup must retain actual compiler-discovered figure inputs')
                self.assertTrue((out/'output'/(name+'.fls')).is_file())

    def test_cleanup_still_removes_disposable_engine_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            build = out/'output'
            build.mkdir()
            keep = build/'review_zh.fls'
            keep.write_bytes(b'INPUT figures/current.pdf\n')
            junk = [build/('review_zh'+suffix) for suffix in
                    ('.aux','.xdv','.fdb_latexmk','.toc','.synctex.gz')]
            for path in junk:path.write_bytes(b'Disposable')
            preview=build/'review_zh_preview';preview.mkdir()
            page=preview/'page-001.png';page.write_bytes(b'Rendered page')
            result=prune_build_artifacts(out,remove_page_images=False)
            self.assertEqual(result['files_removed'],len(junk))
            self.assertTrue(keep.exists())
            self.assertTrue(page.exists())
            self.assertTrue(all(not path.exists() for path in junk))
            prune_build_artifacts(out,remove_page_images=True)
            self.assertTrue(keep.exists())
            self.assertFalse(page.exists())


if __name__=='__main__':unittest.main()
