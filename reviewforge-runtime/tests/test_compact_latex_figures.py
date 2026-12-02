import json,tempfile,unittest
from pathlib import Path

class CompactLatexFiguresTests(unittest.TestCase):
    def test_source_backed_compact_schematic_keeps_latex_and_geometry(self):
        from compact_latex_figures import render_rate_closure
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);text='Reported network: four layers of five nodes; C, N, D inputs; rate outputs.'
            (root/'source.txt').write_text(text,encoding='utf-8')
            spec={'id':'pha_closure','doi':'10.3390/pr9091560','source_file':'source.txt','quote':text,
                'locator':'Results network description; equations17–20','language':'en'}
            report=render_rate_closure(spec,root,root/'out')
            self.assertLessEqual(report['height_mm'],95)
            self.assertTrue(report['all_equations_latex'])
            self.assertFalse(report['scientific_approval'])
            self.assertTrue((root/'out/pha_closure.en.pdf').is_file())
            saved=json.loads((root/'out/pha_closure.en.math.json').read_text(encoding='utf-8'))
            self.assertTrue(all(row.startswith('$') and row.endswith('$') for row in saved['equations']))

    def test_schematic_rejects_unlocated_source(self):
        from compact_latex_figures import render_rate_closure
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'source.txt').write_text('Different source',encoding='utf-8')
            with self.assertRaises(ValueError):render_rate_closure({'id':'pha','doi':'10.3390/pr9091560','source_file':'source.txt','quote':'not present','locator':'x','language':'en'},root,root/'out')

    def test_fit_style_request_cannot_replace_reported_values(self):
        from compact_luna_panels import render_fit
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'source.txt').write_text('Reported Table 4',encoding='utf-8')
            spec={'doi':'10.3390/pr9091560','source_file':'source.txt','quote':'Reported Table 4',
                  'locator':'Table 4','language':'en','data':[('C',.1,.001)]}
            with self.assertRaisesRegex(ValueError,'cannot be replaced'):
                render_fit(spec,root,root/'out')

    def test_published_panel_refuses_wrong_source_pdf(self):
        from compact_luna_panels import render_validation
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'source.txt').write_text('Figure 5',encoding='utf-8')
            (root/'source.pdf').write_bytes(b'%PDF-other-document')
            spec={'doi':'10.3390/pr9091560','source_file':'source.txt','quote':'Figure 5',
                  'source_pdf':'source.pdf','source_pdf_sha256':'0'*64,
                  'locator':'Figure 5','language':'en'}
            with self.assertRaisesRegex(ValueError,'identity'):
                render_validation(spec,root,root/'out')

    def test_clipped_text_cleanup_keeps_quantitative_marks(self):
        import fitz
        from compact_luna_panels import _remove_live_text
        document=fitz.open();page=document.new_page(width=180,height=120)
        page.draw_line((40,40),(140,80),color=(0,0,1),width=1)
        page.draw_circle((90,60),3,color=(0,0,1),fill=(0,0,1))
        page.insert_text((5,15),'Clipped unrelated source text')
        before=page.get_pixmap(clip=fitz.Rect(35,35,145,85))
        removed=_remove_live_text(document)
        after=page.get_pixmap(clip=fitz.Rect(35,35,145,85))
        self.assertGreater(removed,0)
        self.assertEqual(before.samples,after.samples)
        self.assertEqual(page.get_text().strip(),'')

    def test_cjk_font_rejects_changed_cached_file_before_rendering(self):
        from figure_cjk_font import ensure_figure_cjk_font,VARIABLE_SHA256
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'noto-sans-sc';folder.mkdir()
            (folder/'NotoSansSC-Regular.ttf').write_bytes(b'corrupted cached font')
            (folder/'FONT_PROVENANCE.json').write_text(json.dumps({
                'source_sha256':VARIABLE_SHA256,'static_sha256':'0'*64}),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'hash changed'):
                ensure_figure_cjk_font(tmp)

if __name__=='__main__':unittest.main()
