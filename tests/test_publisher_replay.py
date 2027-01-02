import json,unittest
from pathlib import Path
from observatory.publisher_replay import observed,simulate
class PublisherReplay(unittest.TestCase):
    def test_trace_counts(self):
        p=Path(__file__).resolve().parents[1]/'benchmarks/publisher/trace-53157679363.json'
        s,a=observed(json.loads(p.read_text()))
        self.assertEqual((s['attempts'],s['success'],s['main_refused'],s['near20'],len(a)),(163,18,89,72,99))
    def test_no_loss(self):
        a=[(i*10,i%4,i) for i in range(30)]
        for arch in ('single','distributed'):
            r=simulate(a,400,arch,3,93,30,4,0,.3,.3,0,100)
            self.assertEqual(r['published']+r['pending'],30)
    def test_single_groups(self):
        a=[(0,i,i) for i in range(4)]
        r=simulate(a,400,'single',0,0,10,4,0)
        self.assertEqual((r['published'],r['groups'],r['collisions']),(4,1,0))
    def test_outage_retains(self):
        a=[(0,1,1),(190,2,2)]
        r=simulate(a,400,'single',0,0,30,1,0,0,0,0,100)
        self.assertEqual(r['published'],2)
        self.assertEqual(r['recovered_members'],1)
