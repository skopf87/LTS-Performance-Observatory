import unittest
from observatory.experiments import graph_trial,receipt_trial
class ExperimentTests(unittest.TestCase):
    def test_graph(self):
        r=graph_trial(100,5,3);self.assertEqual(r['pairs'],3);self.assertGreater(r['graph_bytes'],0)
    def test_receipts(self):
        r=receipt_trial(100,3,3);self.assertEqual(r['pairs'],3);self.assertEqual(r['workload']['history'],102)
