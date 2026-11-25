import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]))
from translation_pipeline import validate_unit

class SIUnitsTests(unittest.TestCase):
 def test_table_units_are_not_english_prose(self):
  units='g S g XRFPROTECT000001TOKEN hRFPROTECT000002TOKEN; g P g XRFPROTECT000003TOKEN hRFPROTECT000004TOKEN; g ORFPROTECT000005TOKEN g XRFPROTECT000006TOKEN h'
  self.assertTrue(validate_unit('Specific rates '+units,'比速率 '+units)[0])
 def test_unchanged_unit_triplet_is_not_untranslated_phrase(self):
  self.assertTrue(validate_unit('g S; h; g L','g S; h; g L')[0])
 def test_altered_scientific_units_rejected(self):
  self.assertFalse(validate_unit('g S g X','g P g X')[0])
 def test_actual_prose_is_still_checked(self):
  text='The model learns the specific uptake rate and predicts the product concentration'
  self.assertFalse(validate_unit(text,'模型 '+text)[0])
 def test_protected_math_order_still_checked(self):
  self.assertFalse(validate_unit('g RFPROTECT000001TOKEN L RFPROTECT000002TOKEN','g RFPROTECT000002TOKEN L RFPROTECT000001TOKEN')[0])
 def test_literal_species_name_is_not_untranslated_prose(self):
  self.assertTrue(validate_unit('Penicillium chrysogenum','Penicillium chrysogenum')[0])
 def test_species_cannot_change(self):
  self.assertFalse(validate_unit('Penicillium chrysogenum','Penicillium rubens')[0])
 def test_ordinary_two_word_prose_still_needs_translation(self):
  self.assertFalse(validate_unit('process response','process response')[0])

if __name__=='__main__':unittest.main()
