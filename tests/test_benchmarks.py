import unittest
from observatory.benchmarks import candidate,overlap,summarize,git_index_trial
class BenchTests(unittest.TestCase):
    def test_candidate(self):
        self.assertTrue(candidate({'title':'[infra] speed up checker'}))
        self.assertFalse(candidate({'title':'Proof: x'}))
    def test_overlap(self):
        self.assertEqual(overlap({'files':['a','b']},{'files':['b','c']}),['b'])
        self.assertIsNone(overlap({'files':None},{'files':['b']}))
    def test_stats(self):
        r=summarize([(2,1),(4,2),(6,3)])
        self.assertEqual(r['median_paired_reduction_pct'],50)
        self.assertEqual(r['bootstrap_95_pct'],[50,50])
        self.assertRaises(ValueError,summarize,[(0,1)])
    def test_real_git(self):
        r=git_index_trial(3,10,3)
        self.assertEqual(r['pairs'],3)
        self.assertEqual(r['evidence'],'mechanism_only')
        self.assertEqual(r['correctness'],'identical synthetic Git tree IDs')
