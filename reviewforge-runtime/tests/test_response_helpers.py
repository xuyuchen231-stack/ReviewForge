import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]))
from response_helpers import cached_text,parse_json_response

class ResponseTests(unittest.TestCase):
 def test_truncated_cache_is_never_reused(self):
  with self.assertRaisesRegex(ValueError,'truncated'):cached_text({'text':'{}','finish_reason':'length'})
 def test_missing_property_quote_repaired_without_touching_values(self):
  raw='{\n"translations":[{\nid": "abc",\n"text":"值 id\\\": unchanged"}]} '
  value,repair=parse_json_response(raw)
  self.assertEqual(value['translations'][0]['text'],'值 id\": unchanged');self.assertTrue(repair)
 def test_normal_json_unmodified(self):
  self.assertEqual(parse_json_response('{"units":[]}'),({'units':[]},False))
 def test_other_json_damage_is_not_guessed(self):
  with self.assertRaises(ValueError):parse_json_response('{"translations":[{"id":"x","text":"lost')
 def test_semicolon_property_separator_preserves_translation(self):
  value,repair=parse_json_response('{\n"translations":[{\n"id":"a",\n"text";"科学原文；保留"}]}')
  self.assertEqual(value['translations'][0]['text'],'科学原文；保留');self.assertTrue(repair)

if __name__=='__main__':unittest.main()
