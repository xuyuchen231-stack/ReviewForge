import unittest
from revision_plan_builder import paragraph_deltas


class ParagraphDeltaTests(unittest.TestCase):
    def test_exact_reconstruction_keeps_unchanged_math_outside_targets(self):
        before='\\section{Rates}\nOld rates \\cite{a}.\n\n\\begin{equation}\nx=y\n\\end{equation}\n\nOld evidence \\cite{b}.\n'
        after=before.replace('Old rates','Clear rates').replace('Old evidence','Detailed evidence')
        rows=paragraph_deltas(before,after)
        self.assertEqual(len(rows),2)
        self.assertFalse(any('x=y' in row['before'] for row in rows))
        self.assertEqual(self.apply(before,rows),after)
    def apply(self,before,rows):
        for row in sorted(rows,key=lambda r:r['start'],reverse=True):before=before[:row['start']]+row['after']+before[row['end']:]
        return before
    def test_duplicate_layout_tokens_expand_to_unique_anchors(self):
        before='\\section{Figures}\n\n\\centering\n\nFigure A.\n\n\\centering\n\nFigure B.\n'
        after=before.replace('Figure A.','Figure A with caption.').replace('\\centering\n\nFigure B.','Figure B with source.')
        rows=paragraph_deltas(before,after)
        self.assertTrue(all(before.count(r['before'])==1 for r in rows))
        self.assertEqual(self.apply(before,rows),after)
    def test_insertions_deletions_and_inline_heading_newline_are_exact(self):
        before='\\section*{Abstract}\nSame abstract.\\section{Introduction}\n\nOld opening.\n\nRemove this.\n\nKept ending.\n'
        after='\\section*{Abstract}\nSame abstract.\n\n\\section{Introduction}\n\nBetter opening.\n\nNew paragraph.\n\nKept ending.\n'
        rows=paragraph_deltas(before,after)
        self.assertEqual(self.apply(before,rows),after)
        self.assertTrue(all(r['before']!=r['after'] for r in rows))


if __name__=='__main__':unittest.main()
