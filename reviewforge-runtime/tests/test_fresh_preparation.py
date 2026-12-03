import json
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path

import fresh_preparation as fresh


class Client:
    def __init__(self): self.lookups = 0; self.searches = 0
    def search(self, topic, limit):
        self.searches += 1
        return [{'doi':'10.1234/fermentation2','title':'Hybrid fermentation measurements',
                 'authors':['Author Two'],'year':2025,'abstract':'Hybrid fermentation measurements and validation.'}]
    def lookup(self, doi):
        self.lookups += 1
        return {'doi':doi,'title':'Hybrid fermentation kinetics','authors':['Author One'],
                'year':2024,'abstract':'Hybrid fermentation kinetics with balances.'}
    def fulltext(self, row): return None


class FreshPreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.source=self.root/'papers';self.source.mkdir();self.client=Client()
        (self.source/'papers.bib').write_text('@article{one,doi={10.1234/fermentation1},title={Hybrid fermentation kinetics}}',encoding='utf-8')
    def tearDown(self): self.temp.cleanup()
    def prepare(self, **kwargs):
        return fresh.prepare(self.root/'job','Hybrid fermentation',literature_paths=[self.source],
                             min_references=2,client=self.client,**kwargs)
    def test_search_and_import_produce_unaccepted_native_workspace(self):
        result=self.prepare()
        ws=Path(result['workspace'])
        self.assertEqual(result['status'],'PREPARED_UNACCEPTED')
        self.assertEqual(len(json.loads((ws/'literature.json').read_text(encoding='utf-8'))),2)
        self.assertIn(r'\cite{', (ws/'review_en.tex').read_text(encoding='utf-8'))
        self.assertFalse((ws/'autonomous_state.json').exists())
        self.assertFalse((ws/'synthesis_candidates/accepted').exists())
        ledger=json.loads((ws/'evidence_ledger.json').read_text(encoding='utf-8'))
        self.assertTrue(all(x['source_type']=='abstract_only' for x in ledger['entries']))
    def test_identical_resume_uses_immutable_preparation_no_research_resend(self):
        first=self.prepare();calls=(self.client.lookups,self.client.searches)
        self.assertEqual(self.prepare(),first)
        self.assertEqual((self.client.lookups,self.client.searches),calls)
    def test_changed_input_does_not_silently_replace_source_or_allowance(self):
        self.prepare();(self.source/'papers.bib').write_text('changed',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'input.*changed'): self.prepare()
    def test_metadata_count_is_not_successful_manuscript_or_scientific_pass(self):
        result=self.prepare()
        self.assertFalse(result['scientific_review_passed'])
        self.assertFalse(result['manuscript_complete'])
    def test_insufficient_evidence_is_explicit_and_resumable(self):
        self.client.search=lambda *args: []
        result=self.prepare()
        self.assertEqual(result['status'],'BLOCKED_EVIDENCE_COVERAGE')
        self.assertFalse((Path(result['workspace'])/'review_en.tex').exists())
    def test_a_generic_hybrid_hit_cannot_pad_fermentation_evidence_coverage(self):
        self.client.search=lambda *args:[{'doi':'10.1234/battery','title':'Hybrid battery charging',
            'authors':['Other Author'],'year':2025,'abstract':'Hybrid energy storage for electric cars.'}]
        result=self.prepare()
        self.assertEqual(result['status'],'BLOCKED_EVIDENCE_COVERAGE')
        rows=json.loads((Path(result['workspace'])/'literature.json').read_text(encoding='utf-8'))
        self.assertFalse(any(r['doi']=='10.1234/battery' for r in rows))
    def test_latex_escape_does_not_execute_topic_commands(self):
        result=fresh.prepare(self.root/'job',r'Hybrid \input{secret} & fermentation',
              literature_paths=[self.source],min_references=1,discover=False,client=self.client)
        text=(Path(result['workspace'])/'review_en.tex').read_text(encoding='utf-8')
        self.assertNotIn(r'Hybrid \input{secret}',text)
        self.assertIn(r'\textbackslash{}input\{secret\}',text)
    def test_research_cooldown_is_preserved_without_reprobe(self):
        from research_wait import ResearchCooldown
        calls=[]
        def fetch(url):
            calls.append(url)
            raise urllib.error.HTTPError(url,429,'quota',{'Retry-After':'500'},None)
        client=fresh.ResearchClient(self.root/'cache',fetch)
        with self.assertRaises(ResearchCooldown):client.search('fermentation',5)
        with self.assertRaisesRegex(ResearchCooldown,'cooldown'):client.search('fermentation',5)
        self.assertEqual(len(calls),1)
    def test_open_xml_requires_actual_matching_article_doi(self):
        def fetch(url):
            if 'fullTextXML' in url:return b'<article><article-id pub-id-type="doi">10.1234/wrong</article-id><p>wrong paper</p></article>'
            return json.dumps({'resultList':{'result':[{'doi':'10.1234/correct','pmcid':'PMC123','isOpenAccess':'Y'}]}}).encode()
        client=fresh.ResearchClient(self.root/'cache',fetch)
        with self.assertRaisesRegex(ValueError,'identity mismatch'):client.fulltext({'doi':'10.1234/correct'})
    def test_local_document_preserves_pages_without_assigning_reference_doi(self):
        import fitz
        pdf=self.source/'paper.pdf'
        with fitz.open() as doc:
            page=doc.new_page();page.insert_text((50,50),'Hybrid fermentation local manuscript')
            doc.save(pdf)
        result=fresh.prepare(self.root/'local','Hybrid fermentation',literature_paths=[pdf],
                             min_references=1,discover=False,client=self.client)
        ws=Path(result['workspace']);row=json.loads((ws/'literature.json').read_text(encoding='utf-8'))[0]
        self.assertEqual(row['doi'],'');self.assertFalse(row['metadata_verified'])
        self.assertTrue((ws/row['source_directory']/'pages.json').is_file())
        self.assertTrue((ws/row['source_directory']/'original.pdf').is_file())
    def test_author_manuscript_is_context_not_a_new_primary_study(self):
        draft=self.root/'draft.md';draft.write_text('# Author draft\nHybrid fermentation discussion.\nReferences: 10.1234/fermentation1',encoding='utf-8')
        result=fresh.prepare(self.root/'draftjob','Hybrid fermentation',manuscript_path=draft,
                             min_references=2,client=self.client)
        ws=Path(result['workspace'])
        self.assertTrue((ws/'author_manuscript.txt').is_file())
        self.assertEqual(len(json.loads((ws/'literature.json').read_text(encoding='utf-8'))),2)
        self.assertNotIn('local:',(ws/'literature.json').read_text(encoding='utf-8'))

    def test_author_manuscript_text_has_a_verified_context_hash(self):
        from author_manuscript_context import retrieve_author_context
        draft=self.root/'draft.tex'
        formula=r'\begin{equation}\dot X=(\mu-D)X\end{equation}'
        draft.write_text('Author argument: fermentation oxygen limitation.\n\n'+formula+'\n\n10.1234/fermentation1',encoding='utf-8')
        result=fresh.prepare(self.root/'draft-context','Hybrid fermentation',manuscript_path=draft,
                             min_references=2,client=self.client)
        ws=Path(result['workspace'])
        context=retrieve_author_context(ws,ws,'biomass','fermentation oxygen limitation')
        self.assertIn(formula,' '.join(w['text'] for w in context['windows']))
        self.assertFalse(context['primary_evidence'])

    def test_local_text_markdown_and_tex_primary_sources_retain_their_actual_text(self):
        for suffix in ['.txt','.md','.tex']:
            path=self.root/('full-paper'+suffix)
            formula=r'$q_s=\mu/Y_{X/S}+m_s$'
            text='Hybrid fermentation kinetics\nDOI: 10.1234/fermentation1\n\nOriginal primary result with a four-hour oxygen pulse and strain-specific overflow. '+formula
            path.write_text(text,encoding='utf-8')
            result=fresh.prepare(self.root/('primary'+suffix[1:]),'Hybrid fermentation',literature_paths=[path],
                                 min_references=1,discover=False,client=self.client)
            ws=Path(result['workspace']);row=json.loads((ws/'literature.json').read_text(encoding='utf-8'))[0]
            source=ws/row['source_directory']
            self.assertEqual((source/'source.txt').read_text(encoding='utf-8'),text)
            self.assertEqual((source/('original'+suffix)).read_bytes(),path.read_bytes())
            self.assertEqual(row['source_access'],'full_text_excerpt')

    def test_plain_doi_list_is_metadata_intake_not_a_falsely_full_text_paper(self):
        path=self.root/'dois.txt';path.write_text('10.1234/fermentation1\nhttps://doi.org/10.1234/fermentation2\n',encoding='utf-8')
        result=fresh.prepare(self.root/'doi-list','Hybrid fermentation',literature_paths=[path],min_references=2,discover=False,client=self.client)
        rows=json.loads((Path(result['workspace'])/'literature.json').read_text(encoding='utf-8'))
        self.assertEqual(len(rows),2)
        self.assertTrue(all(row['source_access']=='abstract_only' for row in rows))

    def test_declared_plaintext_reference_list_is_not_promoted_to_primary_text(self):
        path=self.root/'references.txt'
        path.write_text('References\n[1] Author. Hybrid fermentation kinetics. DOI: 10.1234/fermentation1\n[2] Author. Hybrid fermentation kinetics. DOI: 10.1234/fermentation2',encoding='utf-8')
        result=fresh.prepare(self.root/'reference-list','Hybrid fermentation',literature_paths=[path],min_references=2,discover=False,client=self.client)
        rows=json.loads((Path(result['workspace'])/'literature.json').read_text(encoding='utf-8'))
        self.assertEqual(len(rows),2)
        self.assertTrue(all(row['source_access']=='abstract_only' for row in rows))


if __name__=='__main__':unittest.main()
