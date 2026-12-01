import unittest
from translation_pipeline import validate_unit


class JournalIdentifierTests(unittest.TestCase):
    def test_exact_journal_title_is_not_an_untranslated_claim(self):
        self.assertTrue(validate_unit('ACS Engineering Au', 'ACS Engineering Au')[0])
        self.assertTrue(validate_unit('from ACS Engineering Au', '来自《ACS Engineering Au》期刊')[0])

    def test_unchanged_surrounding_english_and_changed_title_still_rejected(self):
        self.assertFalse(validate_unit('The model predicts biomass in ACS Engineering Au.',
                                       'The model predicts biomass in ACS Engineering Au.')[0])
        self.assertFalse(validate_unit('The model predicts biomass in ACS Engineering Au.',
                                       '该模型 The model predicts biomass in ACS Engineering Au.')[0])
        self.assertFalse(validate_unit('ACS Engineering Au', 'ACS Engineering Wrong')[0])


if __name__ == '__main__': unittest.main()
