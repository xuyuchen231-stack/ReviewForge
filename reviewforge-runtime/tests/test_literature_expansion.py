import json
from pathlib import Path
import tempfile
import unittest


class LiteratureExpansionTests(unittest.TestCase):
    def test_reference_chaining_is_cached_and_never_pads_bibliography(self):
        from literature_expansion import expand
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'references.bib').write_text('original',encoding='utf-8')
            def fetch(doi):
                return {'DOI':doi,'title':['Hybrid fermentation model' if doi.endswith('/study') else 'Review of hybrid fermentation'],
                    'author':[{'family':'Smith','given':'A'}],'published':{'date-parts':[[2021]]},
                    'reference':[{'DOI':'10.1234/study'}] if doi.endswith('/review') else []}
            report=expand(root,['10.1234/review'],fetch=fetch)
            self.assertEqual(report['registered_candidates'],2)
            self.assertEqual(report['verified_primary_claims_added'],0)
            self.assertEqual((root/'references.bib').read_text(),'original')
            again=expand(root,['10.1234/review'],fetch=lambda doi:self.fail('Cached metadata resent'))
            self.assertEqual(again['registered_candidates'],2)

    def test_cited_count_does_not_include_uncited_bibitems_or_candidates(self):
        from literature_expansion import coverage
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'review_en.tex').write_text(r'\cite{a}\begin{thebibliography}{9}\bibitem{a}A\bibitem{b}B\end{thebibliography}',encoding='utf-8')
            (root/'literature_candidates.json').write_text(json.dumps([{'doi':'10.1234/unread','metadata_status':'REGISTERED_METADATA'}]),encoding='utf-8')
            report=coverage(root,target=3)
            self.assertEqual(report['actually_cited'],1)
            self.assertEqual(report['uncited_bibliography_entries'],1)
            self.assertEqual(report['citation_shortfall'],2)
            self.assertFalse(report['ready_for_requested_coverage'])

    def test_registered_metadata_never_satisfies_primary_evidence(self):
        from literature_expansion import coverage
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'review_en.tex').write_text(r'\cite{a}',encoding='utf-8')
            (root/'literature.json').write_text(json.dumps([{'key':'a','doi':'10.1234/a','evidence_status':'VERIFIED'}]),encoding='utf-8')
            report=coverage(root,target=1)
            self.assertEqual(report['cited_with_located_evidence'],0)
            self.assertEqual(report['cited_without_located_evidence'],['a'])
            self.assertFalse(report['ready_for_requested_coverage'])


if __name__=='__main__':unittest.main()
