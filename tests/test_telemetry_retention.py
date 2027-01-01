import unittest,datetime as dt
from observatory.telemetry_retention import plan
class RetentionTest(unittest.TestCase):
    def test_keep_daily_and_recent(self):
        day=dt.datetime.now(dt.timezone.utc).date().isoformat()
        runs=[dict(databaseId=i,conclusion='success',createdAt=day+f'T0{i}:00:00Z') for i in range(1,6)]
        artifacts=[dict(id=i*10+j,name=n,expired=False,workflow_run={'id':i},size_in_bytes=10) for i in range(1,6) for j,n in enumerate(('telemetry-state','telemetry-public'))]
        artifacts.append(dict(id=999,name='benchmark',expired=False,workflow_run={'id':1},size_in_bytes=99))
        delete,keep=plan(runs,artifacts,5)
        self.assertEqual(keep,{30,31,40,41,50,51})
        self.assertEqual({a['id'] for a in delete},{10,11,20,21})
        with self.assertRaises(ValueError):plan(runs,artifacts[:-2],5)
    def test_preserve_old_daily_state(self):
        today=dt.datetime.now(dt.timezone.utc).date()
        runs=[];artifacts=[]
        for i in range(1,6):
            day=(today-dt.timedelta(days=5-i)).isoformat()
            runs.append(dict(databaseId=i,conclusion='success',createdAt=day+'T00:00:00Z'))
            for j,n in enumerate(('telemetry-state','telemetry-public')):
                artifacts.append(dict(id=i*10+j,name=n,expired=False,workflow_run={'id':i},size_in_bytes=10))
        delete,keep=plan(runs,artifacts,5)
        self.assertEqual({a['id'] for a in delete},{11,21})
