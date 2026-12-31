import tempfile,unittest
from pathlib import Path
from observatory.site_publish import decorate,local_check,PAGES
class TestSitePublish(unittest.TestCase):
    def test_theme_and_nav(self):
        for source in ('<html><head><title>Test</title></head><body><h1>Test</h1></body></html>','<title>Test</title><main><h1>Test</h1></main>','<title>Test</title><h1>Test</h1>'):
            s=decorate(source,'index.html','a'*40)
            self.assertIn('color-scheme" content="dark"',s)
            self.assertIn('site.css?v=',s)
            self.assertIn('aria-current="page"',s)
    def test_missing_local_link_fails(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for name in PAGES:(p/name).write_text(decorate('<title>Test</title><h1>Test</h1>',name,'a'*40))
            (p/'site.css').write_text('')
            self.assertGreater(local_check(p)['internal_link_occurrences'],0)
            (p/'results.html').unlink()
            with self.assertRaises(ValueError):local_check(p)
