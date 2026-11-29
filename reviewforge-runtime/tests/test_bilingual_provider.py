import unittest
from types import SimpleNamespace
from bilingual_provider import prepare_free_client
class ProviderTests(unittest.TestCase):
 def test_invalid_header_removed_without_resetting_health(self):
  p=SimpleNamespace(base='https://tokenharbor.ai/v1',model='x:free',reviewer_model='x:free',fallback_model='x:free',keys=['a','坏','c'],key_cooldowns={0:100,2:300},key_statuses={2:'temporary_rate_limit'},providers=[],provider_name='primary')
  weekly=object();p.weekly_accounts=weekly
  skipped=prepare_free_client(p)
  self.assertEqual(p.keys,['a','c']);self.assertEqual(p.key_cooldowns,{0:100,1:300});self.assertEqual(p.key_statuses,{1:'temporary_rate_limit'});self.assertIs(p.weekly_accounts,weekly);self.assertEqual(skipped[0]['original_slot'],2)
 def test_paid_effective_override_rejected(self):
  p=SimpleNamespace(base='https://tokenharbor.ai/v1',model='x:free',reviewer_model='x:free',fallback_model='x:free',request_model='paid')
  with self.assertRaises(ValueError):prepare_free_client(p)
 def test_paid_primary_rejected(self):
  p=SimpleNamespace(base='https://tokenharbor.ai/v1',model='paid',reviewer_model='paid',fallback_model='paid')
  with self.assertRaises(ValueError):prepare_free_client(p)
if __name__=='__main__':unittest.main()
