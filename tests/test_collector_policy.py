import pathlib,unittest,urllib.request
from observatory.collector_guard import audit
from observatory.collector import Client,Budget
from unittest.mock import patch
from urllib.error import HTTPError

class CollectorPolicy(unittest.TestCase):
    def test_process_gate(self):
        for event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn'):
            with self.assertRaises(PermissionError):audit(event,())
    def test_rest_scope(self):
        audit('urllib.Request',('https://api.github.com/repos/lefttosolve2/open-math-agents/pulls/1',None,{},'GET'))
        for url,method in [('https://api.github.com/graphql','GET'),('https://github.com/lefttosolve2/open-math-agents.git','GET'),('https://api.github.com/repos/lefttosolve2/open-math-agents/pulls/1','POST')]:
            with self.assertRaises(PermissionError):audit('urllib.Request',(url,None,{},method))
    def test_throttle_stops(self):
        c=Client(80)
        with patch.object(c.opener,'open',side_effect=HTTPError('https://api.github.com',429,'throttled',{'Retry-After':'3600'},None)) as p:
            with self.assertRaises(Budget):c.get('/repos/lefttosolve2/open-math-agents/pulls/1')
            with self.assertRaises(Budget):c.get('/repos/lefttosolve2/open-math-agents/pulls/2')
            self.assertEqual(p.call_count,1)
            self.assertEqual(c.remaining,0)
            self.assertGreater(c.cooldown_until,0)
    def test_no_other_scheduled_workflow(self):
        root=pathlib.Path(__file__).resolve().parents[1]
        scheduled=[p.name for p in (root/'.github/workflows').glob('*.yml') if any(l.strip()=='schedule:' for l in p.read_text().splitlines())]
        self.assertEqual(scheduled,['phase9.yml'])
        self.assertIn('python -m observatory.collector_guard', (root/'.github/workflows/phase9.yml').read_text())
