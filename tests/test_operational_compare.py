import unittest
from observatory.operational_compare import compare
class OperationalCompare(unittest.TestCase):
    def test_missing_and_merge_day_excluded(self):
        h={'generated_at':'2027-01-05T00:00:00Z','days':[{'day':'2027-01-01','has_checks':True,'accepted_revisions':7},{'day':'2027-01-02','markers':[{'pr':1,'merged_at':'2027-01-02T10:00:00Z'}],'has_checks':True,'accepted_revisions':100},{'day':'2027-01-05','has_checks':True,'accepted_revisions':50}]}
        r=compare(h)[0];self.assertEqual(r['before']['observed_accepted'],7);self.assertIsNone(r['after']['observed_accepted']);self.assertEqual(r['after']['check_days'],0)
