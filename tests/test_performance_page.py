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

    def test_upstream_pr_links(self):
        s=render({});p=Links();p.feed(s)
        for pr in (407911,407913,329372,344302,161905,162891,401590,311061,188728,164271):
            self.assertIn('https://github.com/lefttosolve2/open-math-agents/pull/'+str(pr),p.links)
        self.assertIn('class="chartrow"><span><a href="https://github.com/lefttosolve2/open-math-agents/pull/',s)

    def test_merged_section_visible(self):
        r={'evidence':'exact_merged_revision_component','pr':334482,'status':'completed','rows':[{'before':{'fetches':5},'after':{'fetches':1}}],'timings':{'baseline_median_s':.07,'treatment_median_s':.06,'median_paired_reduction_pct':14.3}}
        s=render({'reports':[{'run':123,'report':r}]})
        self.assertIn('id="merged-infra"',s)
        self.assertIn('href="#merged-infra"',s)
        self.assertIn('1 independently tested / 15 merged PRs',s)
        self.assertIn('Local Git fetches: 5 → 1',s)
        self.assertIn('Awaiting independent benchmark',s)
        self.assertLess(s.index('id="merged-infra"'),s.index('Measured runtime reductions'))
