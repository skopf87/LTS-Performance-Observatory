import unittest
from observatory.explorer import catalogue


class ExplorerTests(unittest.TestCase):
    def test_inventory(self):
        rows = catalogue({})['entries']
        index = {x['id']: x for x in rows}
        self.assertEqual(len(index), len(rows))
        self.assertEqual(index['344302']['state'], 'merged')
        self.assertIn('407911 + 407913', index)
        for key in ('311061', '188728', '164271', '162891'):
            self.assertFalse(any(t['grade'] in ('A','B') for t in index[key]['tests']))

    def test_latest_completed_and_ranking(self):
        def sample(run, status, pct):
            return dict(run=run, report=dict(
                pr=334482, status=status, evidence='exact_merged_revision_component',
                correctness='equivalent', timings=dict(pairs=5, baseline_median_s=2,
                treatment_median_s=1, median_paired_reduction_pct=pct)))
        def latest(reports):
            return next(x for x in catalogue(dict(reports=reports))['entries']
                        if x['id']=='334482')['tests'][0]
        good = sample(2,'completed',50)
        self.assertEqual(latest([sample(3,'blocked',99),good,sample(1,'completed',10)])['run'],2)
        self.assertEqual(latest([good])['grade'],'B')
        self.assertFalse(latest([sample(4,'completed',-5)])['grade'])
