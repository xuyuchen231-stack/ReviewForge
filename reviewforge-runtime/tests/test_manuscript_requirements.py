import unittest

class ManuscriptRequirementsTests(unittest.TestCase):
    def article(self,abstract='A short abstract.',citations='a,b'):
        return r'\documentclass[twocolumn]{article}\begin{document}\section*{Abstract}'+'\n'+abstract+'\n'+r'\section{Introduction}\cite{'+citations+r'}\begin{thebibliography}{9}\bibitem{a}A\bibitem{b}B\end{thebibliography}\end{document}'

    def test_abstract_cannot_expand_into_multiple_paragraphs(self):
        from manuscript_requirements import audit
        result=audit(self.article('First finding.\n\nAnother long case comparison.'),{'minimum_cited':2},literature=[{'key':'a','doi':'10.1234/a'},{'key':'b','doi':'10.1234/b'}])
        self.assertEqual(result['abstract']['paragraphs'],2)
        self.assertIn('abstract_paragraph_count',result['failures'])

    def test_minimum_means_distinct_dois_actually_used_in_text(self):
        from manuscript_requirements import audit
        result=audit(self.article(),{'minimum_cited':2},literature=[{'key':'a','doi':'10.1234/same'},{'key':'b','doi':'https://doi.org/10.1234/SAME'}])
        self.assertEqual(result['references']['distinct_cited_works'],1)
        self.assertIn('minimum_cited_works',result['failures'])

    def test_cited_metadata_cannot_hide_missing_inline_bibliography_entries(self):
        from manuscript_requirements import audit
        literature=[{'key':'a','doi':'10.1234/a'},{'key':'b','doi':'10.1234/b'}]
        source=self.article().replace(r'\bibitem{b}B','')
        result=audit(source,{'minimum_cited':2},literature=literature)
        self.assertIn('missing_cited_bibliography_entries',result['failures'])
        source=self.article().replace(r'\begin{thebibliography}{9}','').replace(r'\end{thebibliography}','')
        self.assertIn('bibliography_environment',audit(source,{'minimum_cited':2},literature=literature)['failures'])

    def test_short_one_paragraph_abstract_and_real_unique_citations_pass_structure(self):
        from manuscript_requirements import audit
        result=audit(self.article(),{'minimum_cited':2},literature=[{'key':'a','doi':'10.1234/a'},{'key':'b','doi':'10.1234/b'}])
        self.assertEqual(result['status'],'PASS')
        self.assertFalse(result['scientific_approval'])

    def test_abstract_english_upper_bound_not_a_minimum_word_padding_rule(self):
        from manuscript_requirements import audit
        literature=[{'key':'a','doi':'10.1234/a'},{'key':'b','doi':'10.1234/b'}]
        short=audit(self.article('Concise synthesis.'),{'minimum_cited':2},literature=literature)
        long=audit(self.article('word '*181),{'minimum_cited':2},literature=literature)
        self.assertEqual(short['status'],'PASS')
        self.assertIn('abstract_maximum_words',long['failures'])

    def test_align_rows_count_as_separate_equations_unless_unnumbered(self):
        from manuscript_requirements import audit
        math = (r'\begin{align}a&=b\\c&=d\notag\\e&=f\end{align}'
                r'\begin{equation}\begin{aligned}g&=h\\i&=j\end{aligned}\end{equation}'
                r'\begin{align*}k&=l\\m&=n\end{align*}')
        result = audit(self.article().replace(r'\section{Introduction}',r'\section{Introduction}'+math),
            {'minimum_cited':0,'maximum_numbered_equations':2},literature=[])
        self.assertEqual(result['numbered_equations'],3)
        self.assertIn('maximum_numbered_equations',result['failures'])

if __name__=='__main__':unittest.main()
