import unittest
from observatory.worker_lean import proof_path,scenario
class WorkerPaths(unittest.TestCase):
    def test_supported_hypotheses(self):
        for name in ('unrelated','mixed','shared'):
            for i,g in enumerate(scenario(name)):
                self.assertRegex(proof_path(g,i),r'^proofs/p-\d+\.R1\.H[1-4]\.lean$')
    def test_repeated_shared_paths(self):
        p=[proof_path(g,i) for i,g in enumerate(scenario('shared'))]
        self.assertEqual(p[:4],p[4:])
