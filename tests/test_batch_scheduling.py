import unittest
from observatory.batch_scheduling import Batch,load,simulate
class SchedulingTest(unittest.TestCase):
    def test_load(self):
        self.assertEqual(load('1 a 2026-01-01\n','1\tproofs/x.lean\n')[0][3],('proofs/x.lean',))
    def test_filing_order_and_stale(self):
        b=[Batch(1,'a',('proofs/x.lean',),20),Batch(2,'b',('proofs/x.lean',),20),Batch(3,'c',('proofs/y.lean',),20)]
        r=simulate(b,{'proofs/y.lean'},'fifo',lambda *a:[],horizon=300)
        self.assertEqual(r['useful'],1);self.assertEqual(r['files'],1);self.assertEqual(r['attempts'],3)
    def test_unknown_not_closed(self):
        r=simulate([Batch(1,'a',(),20)],set(),'fifo',lambda *a:[],horizon=100)
        self.assertEqual(r['unfinished'],1);self.assertEqual(r['useful'],0)
    def test_same_author_once_per_pass(self):
        b=[Batch(1,'a',('proofs/x.lean',),20),Batch(2,'a',('proofs/y.lean',),20)]
        r=simulate(b,set(),'fifo',lambda *a:[],horizon=100)
        self.assertEqual(r['useful'],2);self.assertEqual(r['passes'],2)
