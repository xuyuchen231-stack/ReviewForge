import unittest

from translation_pipeline import TOKEN, identifier_fragment, mask_tex, validate_unit
from translation_surface_repair import detect_residual_prose, repair_surface_prose


class SurfaceTranslationTests(unittest.TestCase):
    def unit(self, text):
        source,saved=mask_tex(text)
        return {'source':source,'saved':saved}

    def test_isolated_residual_modifier_is_detected_amid_chinese(self):
        found=detect_residual_prose('The imposed viable fraction may be wrong.','预设条件下，imposed 活性分数可能有误。')
        self.assertEqual([r['word'] for r in found],['imposed'])
        for word in ['retained','corresponding','formulation','unavailable']:
            self.assertEqual([r['word'] for r in detect_residual_prose('The '+word+' result matters.','该结果 '+word+'，仍需验证。')],[word])

    def test_identifiers_and_latin_names_are_not_prose_leaks(self):
        source='Brunner and Chia use LSTM, RMSE, tanh and pH in Escherichia coli; von Stosch uses fed-batch data in vitro.'
        target='Brunner 与 Chia 使用 LSTM、RMSE、tanh 和 pH 研究 Escherichia coli；von Stosch 采用 fed-batch 数据，并开展 in vitro 研究。'
        self.assertEqual(detect_residual_prose(source,target),[])
        self.assertEqual(detect_residual_prose('Use CC BY for the figure.','该图采用 CC BY 许可。'),[])
        self.assertEqual(detect_residual_prose('Fed-batch data use dFBA, ecc and an arXiv source.','fed-batch 数据使用 dFBA、ecc 及 arXiv 来源。'),[])
        self.assertEqual(detect_residual_prose('Compare fitted-data RMSEs and mean squared errors.','比较拟合数据的 RMSE 和 MSE。'),[])

    def test_uppercase_prose_word_is_not_an_acronym(self):
        self.assertEqual([r['word'] for r in detect_residual_prose('Prediction is evaluated.','模型 PREDICTION 仍待评价。')],['PREDICTION'])

    def test_imposed_fix_requires_exact_source_and_target_scope(self):
        unit=self.unit('At $x=1$, the imposed viable fraction may be wrong.')
        token=TOKEN.search(unit['source']).group()
        candidate=token+' 条件下，imposed 活性分数可能有误。'
        fixed,edits=repair_surface_prose(unit,candidate)
        self.assertEqual(fixed,token+' 条件下，预设的活性分数可能有误。')
        self.assertEqual(TOKEN.findall(fixed),TOKEN.findall(candidate))
        self.assertEqual(edits[0]['kind'],'source_bound_residual_modifier')
        self.assertFalse(edits[0]['accepted'])
        self.assertEqual(detect_residual_prose(unit['source'],fixed),[])
        actual='在 imposed 活性分数有误的条件下，该指标仍需核验。'
        self.assertEqual(repair_surface_prose(self.unit('Where the imposed viable fraction is wrong.'),actual)[0],'在预设的活性分数有误的条件下，该指标仍需核验。')
        for wrong in ['The imposed parameter may be wrong.','The assumed viable fraction may be wrong.']:
            self.assertEqual(repair_surface_prose(self.unit(wrong),'imposed 活性分数可能有误。'),('imposed 活性分数可能有误。',[]))

    def test_unknown_residual_is_detected_but_never_guessed(self):
        unit=self.unit('The corresponding state is unavailable.')
        target='该 corresponding 状态不可获取。'
        self.assertTrue(detect_residual_prose(unit['source'],target))
        self.assertEqual(repair_surface_prose(unit,target),(target,[]))

    def test_dataset_quantifier_moves_without_changing_atoms_or_count(self):
        unit=self.unit('Independent transient comparison in three DS2 experiments (CC BY 4.0).')
        tokens=TOKEN.findall(unit['source'])
        target='DS'+tokens[0]+' 三组实验的独立瞬态比较（CC BY '+tokens[1]+'）。'
        self.assertFalse(validate_unit(unit['source'],target)[0])
        fixed,edits=repair_surface_prose(unit,target)
        self.assertEqual(fixed,'三组DS'+tokens[0]+' 实验的独立瞬态比较（CC BY '+tokens[1]+'）。')
        self.assertTrue(validate_unit(unit['source'],fixed)[0])
        self.assertEqual(TOKEN.findall(fixed),tokens)
        self.assertEqual(edits[0]['kind'],'source_bound_dataset_quantifier')

    def test_wrong_or_unknown_dataset_count_is_not_inferred(self):
        unit=self.unit('Independent comparison in three DS2 experiments.')
        token=TOKEN.search(unit['source']).group()
        target='DS'+token+' 四组实验的独立比较。'
        self.assertEqual(repair_surface_prose(unit,target),(target,[]))
        self.assertFalse(validate_unit(unit['source'],target)[0])

    def test_restored_alias_packet_provides_the_same_source_bound_proof(self):
        from translation_workflow import pack_unit
        unit=self.unit('Independent comparison in three DS2 experiments.')
        token=TOKEN.search(unit['source']).group()
        target='DS'+token+' 三组实验中的独立比较。'
        packed=pack_unit(unit['source'],unit['saved'])
        fixed,edits=repair_surface_prose(packed,target)
        self.assertEqual(fixed,'三组DS'+token+' 实验中的独立比较。')
        self.assertTrue(edits)

    def test_chinese_parenthesis_preserves_exact_abbreviation_only(self):
        self.assertTrue(identifier_fragment('(CC BY ','（CC BY '))
        self.assertTrue(identifier_fragment('(RMSE ','（RMSE '))
        self.assertFalse(identifier_fragment('(not measured ','（not measured '))

    def test_changed_token_or_ambiguous_modifier_is_not_repaired(self):
        unit=self.unit('The imposed viable fraction uses $x=1$.')
        self.assertEqual(repair_surface_prose(unit,'imposed 活性分数使用其他值。'),('imposed 活性分数使用其他值。',[]))
        plain=self.unit('The imposed viable fraction may be wrong.')
        candidate='imposed 活性分数与 imposed 活性分数均可能有误。'
        self.assertEqual(repair_surface_prose(plain,candidate),(candidate,[]))


if __name__=='__main__':unittest.main()
