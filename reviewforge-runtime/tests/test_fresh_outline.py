import unittest
from fresh_preparation import _scaffold


class FreshOutlineTests(unittest.TestCase):
    def test_sources_are_assigned_by_scientific_question_not_round_robin(self):
        rows=[{'key':'control','title':'Hybrid model predictive control of fed-batch fermentation'},
              {'key':'sensor','title':'Spectroscopic soft sensors for state estimation'},
              {'key':'kinetics','title':'Mechanistic kinetic formulation and neural rate closures'},
              {'key':'overview','title':'A review of hybrid fermentation models'}]
        text=_scaffold('Hybrid fermentation modelling',rows)
        control=text.split(r'\section{Process decisions and implementation}')[1].split(r'\section')[0]
        sensing=text.split(r'\section{Measurements and inference}')[1].split(r'\section')[0]
        self.assertIn(r'\cite{control}',control)
        self.assertIn(r'\cite{sensor}',sensing)
        self.assertEqual(text.count(r'\cite{control}'),1)
    def test_nonmodelling_topic_has_generic_research_questions(self):
        text=_scaffold('Cancer immune escape',[{'key':'a','title':'Experimental analysis of immune escape'}])
        self.assertNotIn('Process decisions and implementation',text)
        self.assertIn('Mechanisms and explanatory frameworks',text)


if __name__=='__main__':unittest.main()
