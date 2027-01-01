import unittest
from observatory.batch_scheduling_v2 import replay,fixture
def no_ready(*a):return []
class SchedulingV2Test(unittest.TestCase):
    def test_external_earlier_holder_blocks(self):
        rows=[(1,'a','0',('proofs/x.lean',)),(14,'b','1',('proofs/x.lean',))]
        # shard 1 both; use separate shard below
        rows=[(2,'a','0',('proofs/x.lean',)),(14,'b','1',('proofs/x.lean',))]
        r=replay(rows,set(),{2:10,14:10},{},no_ready,'hybrid70',horizon=100)
        self.assertEqual(r['files'],0)
        self.assertEqual(r['useful'],0)
    def test_partial_not_discarded(self):
        rows=[(2,'a','0',('proofs/x.lean',)),(14,'b','1',('proofs/x.lean','proofs/y.lean'))]
        r=replay(rows,set(),{2:10,14:10},{},no_ready,'upstream',horizon=100)
        self.assertEqual(r['files'],1);self.assertEqual(r['useful'],0);self.assertEqual(r['unfinished'],1)
    def test_cost_profiles_deterministic(self):
        rows=[(14,'a','0',('proofs/x.lean',))]
        self.assertEqual(fixture(rows,2,.3,'flat'),fixture(rows,2,.3,'flat'))
    def test_all_stale_not_useful(self):
        rows=[(14,'a','0',('proofs/x.lean',))]
        r=replay(rows,{'proofs/x.lean'},{14:10},{},no_ready,'hybrid30',horizon=100)
        self.assertEqual(r['useful'],0);self.assertEqual(r['unfinished'],0)
