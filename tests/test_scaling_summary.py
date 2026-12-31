import unittest
from observatory.scaling_summary import summarize
class ScalingSummaryTest(unittest.TestCase):
    def test_incomplete(self):
        with self.assertRaises(ValueError):summarize([])
    def test_fixed_workload(self):
        rows=[]
        for n in (1,2,4):
            for a in ('baseline','both'):
                for l in range(4):
                    start=100+(l//n)*10
                    rows.append(dict(parallelism=n,arm=a,lane=l,status='completed',start_epoch=start,end_epoch=start+10,harness_wall_s=10,cpu_count=4,summary=dict(accepted=6,built_modules=0,reused_modules=0),rows=[dict(index=i,group=l,proof_path=str(i),accepted=i%4!=3,rc=int(i%4==3),axioms=None,total_s=1) for i in range(8)],receipt_batches=[dict(decisions_sha256='a',receipts_sha256='b',tree='c')]))
        s=summarize(rows)['summary'];self.assertEqual(len(s),6);self.assertEqual(s[-1]['speedup_vs_one'],4)
        rows[-1]['receipt_batches'][0]['tree']='wrong'
        with self.assertRaises(ValueError):summarize(rows)
