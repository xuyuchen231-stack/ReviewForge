import unittest

from publication_export import prepare_two_column_export, mark_wide_material


class ExplicitWideFigureTests(unittest.TestCase):
    def document(self, body):
        return r'\documentclass[twocolumn]{article}\begin{document}' + body + r'\end{document}'

    def test_authored_full_width_plate_is_not_shrunk_to_one_column(self):
        figure = (r'\begin{figure*}[b]' + '\n% RF_FULL_WIDTH_FIGURE\n'
                  + r'\includegraphics[width=\textwidth]{multiscale.pdf}'
                  + r'\caption{A source-backed multiscale plate.}\label{fig:plate}\end{figure*}')
        result = prepare_two_column_export(self.document(figure))
        self.assertIn(r'\begin{figure*}[!tp]', result)
        self.assertIn(r'width=\textwidth', result)
        self.assertIn(r'\label{fig:plate}', result)
        self.assertEqual(result, prepare_two_column_export(result))
        marked = mark_wide_material(result)
        self.assertIn('rf-wide-0000-start', marked)
        self.assertIn('rf-wide-0000-end', marked)

    def test_marker_alone_does_not_promote_a_single_column_figure(self):
        figure = (r'\begin{figure}' + '\n% RF_FULL_WIDTH_FIGURE\n'
                  + r'\includegraphics[width=\columnwidth]{small.pdf}\end{figure}')
        result = prepare_two_column_export(self.document(figure))
        self.assertNotIn(r'\begin{figure*}', result)
        self.assertIn(r'width=\columnwidth', result)

    def test_opt_in_is_local_and_exact(self):
        first = (r'\begin{figure*}' + '\n% RF_FULL_WIDTH_FIGURE\n'
                 + r'\includegraphics[width=\textwidth]{wide.pdf}\end{figure*}')
        second = (r'\begin{figure*}' + '\n% RF_FULL_WIDTH_FIGURE_EXAMPLE\n'
                  + r'\includegraphics[width=\textwidth]{ordinary.pdf}\end{figure*}')
        result = prepare_two_column_export(self.document(first + second))
        self.assertEqual(result.count(r'\begin{figure*}'), 1)
        self.assertIn(r'width=\columnwidth]{ordinary.pdf}', result)


if __name__ == '__main__':
    unittest.main()
