import unittest,io,zipfile,json
from observatory.result_ingest import unpack,render,trusted
class TestImport(unittest.TestCase):
    def archive(self,items):
        f=io.BytesIO()
        with zipfile.ZipFile(f,'w') as z:
            for n,r in items:z.writestr(n,json.dumps(r))
        return f.getvalue()
    def test_import(self):
        rows=unpack(self.archive([('benchmarks/x.json',{'evidence':'fixture'})]),{'x.json'})
        self.assertEqual(rows[0][0],'x.json')
    def test_missing(self):
        with self.assertRaises(ValueError):unpack(self.archive([]),{'x.json'})
    def test_html_escape(self):
        s=render([{'name':'<script>','run':1,'report':{'evidence':'<script>'}}],[])
        self.assertNotIn('<script>',s)
    def test_untrusted(self):
        self.assertFalse(trusted({'head_branch':'fork'},'phase8.yml'))
