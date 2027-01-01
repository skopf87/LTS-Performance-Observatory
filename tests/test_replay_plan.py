import unittest
from observatory.replay_plan import plan
class ReplayPlanTest(unittest.TestCase):
    def test_insufficient(self):self.assertEqual(plan({})['status'],'blocked')
    def test_blocks(self):
        checks=[]
        for i in range(24):
            g=i if i<8 else i%4 if i<16 else 0
            checks.append(dict(ts=f'2027-01-01T00:00:{i:02}Z',id=str(i),source='https://github.com/example',payload=dict(pr=i+1,head=f'{i:040x}',path=f'proofs/p-{g}.R1.H1.lean',verdict='accepted' if i%4 else 'rejected')))
        p=plan({'checks':checks});self.assertEqual(p['status'],'completed');self.assertEqual([p['plans'][x]['observed_repeated_reductions'] for x in ('low','median','high')],[0,4,7]);self.assertEqual(p['eligible_revisions'],24)
