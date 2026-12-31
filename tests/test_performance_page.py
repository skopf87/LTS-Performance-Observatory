import unittest
from observatory.performance_page import render
from observatory.site_publish import Links
class PerformancePage(unittest.TestCase):
    def test_comparison(self):
        s=render({});self.assertIn('91.29%',s);self.assertIn('95.17%',s);self.assertIn('Blocked',s);self.assertIn('Simulated',s)
        p=Links();p.feed(s);self.assertIn('benchmarks.html',p.links);self.assertIn('results.html',p.links)
    def test_worker(self):
        r={'evidence':'actual_upstream_store_real_lean_serial_workload','status':'completed','scenario':'shared','summary':{'baseline':{'total_s':10},'reuse':{'total_s':12}},'rows':[]}
        s=render({'reports':[{'run':123,'report':r}]});self.assertIn('+20.00%',s);self.assertIn('Shared',s)
