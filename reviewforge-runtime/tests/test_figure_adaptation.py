import copy,json,tempfile,unittest
from pathlib import Path
import fitz
import figure_adaptation as f


class FigureAdaptationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.run=Path(self.temp.name)
        old=lambda label:r'\begin{figure}\includegraphics{old.pdf}\caption{Old \cite{A}.}\label{'+label+r'}\end{figure}'
        self.old1=old('fig:a');self.old2=old('fig:b');self.retired=old('fig:old')
        self.source=(r'\documentclass[a4paper,twocolumn]{article}'+'\n'+r'\usepackage[margin=18mm]{geometry}'+'\n'
            +r'\begin{document}Exact accepted prose $x=1$ \cite{A}. '+self.retired+self.old1+
            r'Preserved comparison. '+self.old2+r'See Figure~\ref{fig:b}.\end{document}')
        (self.run/'review_en.tex').write_bytes(self.source.encode())
        quote='Actual source: concentrations, rate closure and independent observations.'
        (self.run/'source.txt').write_bytes(quote.encode())
        self.spec={'schema':1,'master_source_sha256':f.digest(self.source),'sources':[{
            'id':'source-one','path':'source.txt','sha256':f.digest(quote),'quote':quote,'quote_sha256':f.digest(quote),
            'locator':'Original page1','citekey':'A'}],'replacements':[],'retire':[{'label':'fig:old','old_environment_sha256':[f.digest(self.retired)]}]}
        for i,(label,old) in enumerate((('fig:a',self.old1),('fig:b',self.old2))):
            assets={}
            for language in ('en','zh'):
                path=self.run/f'asset{i}.{language}.pdf';doc=fitz.open();doc.new_page(width=183*72/25.4,height=150*72/25.4);doc.save(path)
                assets[language]={'path':path.name,'sha256':f.digest(path.read_bytes()),'width_mm':183,'height_mm':150,'export_filename':path.name}
            captions={'en':'A supported figure \\cite{A}.','zh':'有来源支持的图 \\cite{A}。'}
            self.spec['replacements'].append({'id':'figure-'+str(i),'label':label,'old_environment_sha256':[f.digest(old)],
                'captions':captions,'caption_sha256':{k:f.digest(v) for k,v in captions.items()},'assets':assets,'source_ids':['source-one'],
                'scientific_description':'Actual model relationships; not a new experiment.',
                'claims':[{'id':'claim-'+str(i),'description':'Bound source claim','source_ids':['source-one']}]})

    def verdict(self,status='pass'):
        bundle=f.figure_review_bundle(self.run,self.spec)
        return {'issues':[],'figure_checks':[{'figure_id':x['figure_id'],'caption_ids':x['caption_ids'],'source_ids':x['source_ids'],
            'claim_ids':[c['id'] for c in x['claims']],'status':status,'explanation':'Scoped comparison against actual sources.',
            'issues':[] if status=='pass' else ['Specific scientific conflict remains.']} for x in bundle['figures']]}

    def receipt(self,verdict):
        key='a'*64;folder=self.run/'reports/coherence_cache';folder.mkdir(parents=True,exist_ok=True)
        (folder/(key+'.json')).write_text(json.dumps({'input_sha256':key,'verdict':verdict}),encoding='utf-8')
        f.record_figure_review(self.run,verdict,f.figure_review_bundle(self.run,self.spec),key)

    def test_view_changes_only_floats_and_geometry_and_is_idempotent(self):
        adapted,report=f.render_figure_view(self.source,self.run,self.spec)
        self.assertEqual(f.body_view(adapted),f.body_view(self.source));self.assertTrue(report['nonfigure_bytes_identical'])
        self.assertIn('left=13.5mm',adapted);self.assertEqual(adapted.count('% RF_FULL_WIDTH_FIGURE'),2)
        self.assertNotIn('fig:old',adapted);self.assertEqual(f.render_figure_view(adapted,self.run,self.spec)[0],adapted)

    def test_no_manifest_is_a_noop(self):
        self.assertEqual(f.render_figure_view(self.source,self.run)[0],self.source)

    def test_changed_asset_blocks_before_export(self):
        (self.run/'asset0.en.pdf').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'SHA'):f.render_figure_view(self.source,self.run,self.spec)

    def test_changed_caption_blocks(self):
        self.spec['replacements'][0]['captions']['en']='Changed claim.'
        with self.assertRaisesRegex(ValueError,'caption SHA'):f.load_manifest(self.run,self.spec)

    def test_edited_original_figure_blocks(self):
        changed=self.source.replace('Old \\cite{A}.','An edited assertion \\cite{A}.',1)
        with self.assertRaisesRegex(ValueError,'environment SHA'):f.render_figure_view(changed,self.run,self.spec)

    def test_referenced_retired_figure_cannot_be_removed(self):
        with self.assertRaisesRegex(ValueError,'still has a prose reference'):
            f.render_figure_view(self.source+r'\ref{fig:old}',self.run,self.spec)

    def test_dropped_caption_citation_must_still_be_covered_in_body(self):
        self.spec['replacements'][0]['captions']={'en':'No citation.','zh':'无引文。'}
        self.spec['replacements'][0]['caption_sha256']={k:f.digest(v) for k,v in self.spec['replacements'][0]['captions'].items()}
        # Still covered by all other original prose/figures: safe, no content deletion.
        f.render_figure_view(self.source,self.run,self.spec)

    def test_missing_source_id_is_invalid_review_protocol(self):
        verdict=self.verdict();verdict['figure_checks'][0]['source_ids']=[]
        with self.assertRaisesRegex(ValueError,'ID coverage'):f.validate_figure_checks(verdict,f.figure_review_bundle(self.run,self.spec))

    def test_negative_valid_review_is_retained_and_blocks_export(self):
        verdict=self.verdict('fail');self.receipt(verdict)
        with self.assertRaisesRegex(ValueError,'independently reviewed'):f.require_figure_review(self.run,self.spec)
        self.assertEqual(json.loads((self.run/'reports/figure_adaptation_review.json').read_text())['status'],'BLOCKED_FIGURE_REVISION')

    def test_pass_binds_manifest_and_actual_coherence_cache(self):
        verdict=self.verdict();self.receipt(verdict)
        self.assertEqual(f.require_figure_review(self.run,self.spec)['status'],'MODEL_FIGURE_PASS')
        cache=self.run/'reports/coherence_cache'/('a'*64+'.json');cache.write_text('{}')
        with self.assertRaisesRegex(ValueError,'coherence cache'):f.require_figure_review(self.run,self.spec)

    def test_figure_bundle_only_joins_one_existing_batch(self):
        batch={'scope':'complete_unit_windows','units':[]}
        first,suffix=f.augment_coherence_batch(batch,self.run,self.spec,1)
        second,other=f.augment_coherence_batch(batch,self.run,self.spec,2)
        self.assertIn('figure_delta',first);self.assertTrue(suffix);self.assertNotIn('figure_delta',second);self.assertFalse(other)

    def test_packets_keep_every_nonfigure_character(self):
        packets=[{'unit_id':'unit_1','text':self.source}]
        result=f.adapt_coherence_packets(packets,self.run,self.spec)
        self.assertEqual(f.FLOAT.sub('',packets[0]['text']),f.FLOAT.sub('',result[0]['text']))

    def test_export_filename_collision_and_caption_commands_fail_closed(self):
        self.spec['replacements'][1]['assets']['zh']['export_filename']='asset0.en.pdf'
        with self.assertRaisesRegex(ValueError,'filename collision'):f.load_manifest(self.run,self.spec)
        self.spec['replacements'][1]['assets']['zh']['export_filename']='asset1.zh.pdf'
        cap=r'\input{private.txt}';self.spec['replacements'][0]['captions']['en']=cap;self.spec['replacements'][0]['caption_sha256']['en']=f.digest(cap)
        with self.assertRaisesRegex(ValueError,'out-of-scope'):f.load_manifest(self.run,self.spec)

    def test_checked_caption_asset_localization_keeps_chinese_prose_exact(self):
        self.receipt(self.verdict())
        english,_=f.render_figure_view(self.source,self.run,self.spec)
        chinese=english.replace('Exact accepted prose','已经通过翻译核查的正文')
        localized,report=f.localize_checked_figures(chinese,self.run,self.spec)
        self.assertEqual(f.body_view(localized),f.body_view(chinese));self.assertTrue(report['nonfigure_bytes_identical'])
        self.assertIn('figures/asset0.zh.pdf',localized)
        self.assertFalse(report['native_translation_receipts_modified'])

    def test_unknown_translated_graphic_source_blocks_localization(self):
        self.receipt(self.verdict())
        english,_=f.render_figure_view(self.source,self.run,self.spec)
        changed=english.replace('figures/asset0.en.pdf','figures/unknown.pdf')
        with self.assertRaisesRegex(ValueError,'graphical source differs'):f.localize_checked_figures(changed,self.run,self.spec)


if __name__=='__main__':unittest.main()
