import unittest


class CitationEditorialTests(unittest.TestCase):
    def test_counts_distinguish_body_caption_table_and_ignore_comments(self):
        from citation_editorial import analyze_citations
        tex = (r"Body \cite{A}. More \cite{A}. Again \cite{A}." + "\n% \\cite{ghost}\n"
               + r"\begin{figure}\caption{A source \cite{A}.}\label{fig:a}\end{figure}"
               + r"\begin{table}\caption{Comparison \cite{B}.}\end{table}"
               + r"\begin{thebibliography}{99}\bibitem{A}Alpha.\bibitem{B}Beta.\end{thebibliography}")
        result = analyze_citations(tex)
        self.assertEqual(result['counts']['A']['total'], 4)
        self.assertEqual(result['counts']['A']['by_context'], {'body': 3, 'caption': 1})
        self.assertEqual(result['counts']['B']['by_context'], {'table': 1})
        self.assertNotIn('ghost', result['counts'])
        self.assertEqual(result['repetition_targets'][0]['key'], 'A')
        self.assertIn('caption_source_attribution', result['repetition_targets'][0]['possible_exceptions'])
        self.assertFalse(result['scientific_approval'])

    def test_screenshot_chinese_subject_is_warned_without_flagging_normal_citations(self):
        from citation_editorial import analyze_citations
        tex = (r"在 \cite{shah2022}的常规批次情境中，模型学习三个参数。"
               r"两者无法排序：\cite{shah2022}在回溯批次上验证参数估计，而\cite{shah2023}验证控制器。"
               r"Shah等报道了控制结果\cite{shah2023}。文献\cite{shah2022}通过独立批次验证。"
               r"模型能够预测批次\cite{shah2022}，但外推需测试。")
        warnings = analyze_citations(tex)['citation_role_warnings']
        self.assertEqual([x['kind'] for x in warnings], ['bare_citation_possessive', 'bare_citation_subject', 'bare_citation_subject'])
        self.assertTrue(all(x['severity'] == 'EDITORIAL_REVIEW' for x in warnings))

    def test_identical_translation_key_order_does_not_claim_semantic_alignment(self):
        from citation_editorial import analyze_citations
        result = analyze_citations(r"Study A \cite{A} predicts biomass.", r"\cite{A}预测生物量。")
        self.assertTrue(result['bilingual']['citation_key_sequence_equal'])
        self.assertEqual(result['bilingual']['claim_alignment'], 'NOT_ESTABLISHED_BY_KEY_ORDER')
        self.assertFalse(result['scientific_approval'])

    def test_figure_definition_order_is_not_inferred_from_label_digits(self):
        from citation_editorial import analyze_citations
        tex = (r"See Figure~\ref{fig:fig02}. Then Figure~\ref{fig:fig04}."
               r"\begin{figure}\caption{First.}\label{fig:fig02}\end{figure}"
               r"\begin{figure*}\caption{Second.}\label{fig:fig04}\end{figure*}"
               r"\begin{figure}\caption{No guide.}\label{fig:orphan}\end{figure}")
        result = analyze_citations(tex)
        self.assertEqual(result['figures'][0]['definition_number'], 1)
        self.assertEqual(result['figure_order']['status'], 'ALIGNED')
        self.assertEqual(result['figures_missing_body_reference'], ['fig:orphan'])

    def test_caption_reference_does_not_count_as_body_guide_and_wrong_order_is_found(self):
        from citation_editorial import analyze_citations
        tex = (r"See Figure~\ref{fig:b}, then Figure~\ref{fig:a}."
               r"\begin{figure}\caption{First; compare \ref{fig:c}.}\label{fig:a}\end{figure}"
               r"\begin{figure}\caption{Second.}\label{fig:b}\end{figure}"
               r"\begin{figure}\caption{Third.}\label{fig:c}\end{figure}")
        result = analyze_citations(tex)
        self.assertEqual(result['figure_order']['status'], 'EDITORIAL_REVIEW')
        self.assertEqual(result['figures_missing_body_reference'], ['fig:c'])

    def test_grouped_cross_references_introduce_each_figure_and_comments_are_ignored(self):
        from citation_editorial import analyze_citations
        tex = (r"See \cref{fig:a,fig:b}." + "\n% \\ref{fig:c}\n"
               + r"\begin{figure}\caption{First.}\label{fig:a}\end{figure}"
               + r"\begin{figure}\caption{Second.}\label{fig:b}\end{figure}"
               + r"\begin{figure}\caption{Third.}\label{fig:c}\end{figure}")
        result = analyze_citations(tex)
        self.assertEqual(result['figure_order']['first_body_reference_order'], ['fig:a', 'fig:b'])
        self.assertEqual(result['figures_missing_body_reference'], ['fig:c'])

    def test_normalize_preserves_complete_multiline_entries_options_comments_and_uncited(self):
        from citation_editorial import normalize_numeric_bibliography, analyze_citations
        a = "\\bibitem[Alpha {Group [A]}\n(2020)]{A}\nAlpha text. % retain inline\n"
        b = "\\bibitem[Beta(2021)]{B}\nBeta with {nested {text}}.\n% Retain this comment.\n"
        c = "\\bibitem{C}\nUncited.\n"
        prefix = "\\usepackage[numbers]{natbib}\n\\cite{B,A}\n\\begin{thebibliography}{99}\n% Bibliography preface.\n"
        suffix = r"\end{thebibliography}" + "\n% document suffix\n"
        source = prefix + a + b + c + suffix
        result = normalize_numeric_bibliography(source)
        self.assertEqual(result, prefix + b + a + c + suffix)
        self.assertEqual(normalize_numeric_bibliography(result), result)
        self.assertEqual(analyze_citations(source)['bibliography']['status'], 'EDITORIAL_REVIEW')
        self.assertEqual(analyze_citations(result)['bibliography']['status'], 'ALIGNED')

    def test_author_year_and_commented_bibitems_are_preserved_without_guessing(self):
        from citation_editorial import normalize_numeric_bibliography
        source = (r"\usepackage[authoryear]{natbib}\cite{B,A}\begin{thebibliography}{99}"
                  + "\n% \\bibitem{ghost}Old.\n" + r"\bibitem{A}Alpha.\bibitem{B}Beta.\end{thebibliography}")
        self.assertEqual(normalize_numeric_bibliography(source), source)

    def test_duplicate_active_bibliography_keys_cannot_be_normalized(self):
        from citation_editorial import normalize_numeric_bibliography
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            normalize_numeric_bibliography(r"\cite{A}\begin{thebibliography}{99}\bibitem{A}One.\bibitem{A}Two.\end{thebibliography}")

    def test_prompt_guidance_preserves_evidence_and_treats_two_as_editorial_target(self):
        from citation_editorial import editorial_prompt_guidance
        guidance = editorial_prompt_guidance()
        self.assertIn('1–2', guidance)
        self.assertIn('never remove', guidance)
        self.assertIn('author', guidance)


if __name__ == '__main__':
    unittest.main()
