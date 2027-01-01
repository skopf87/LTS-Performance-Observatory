"""Optional Playwright smoke test. Run after site_publish build."""
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright


def smoke():
    handler = partial(SimpleHTTPRequestHandler, directory='public')
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as pw:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{server.server_port}/'
        browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        for width in (320, 360, 390, 430, 768, 1366, 1920):
            page.set_viewport_size(dict(width=width, height=810))
            page.goto(base)
            assert page.locator('.chip').count() == 4
            assert page.locator('#q').bounding_box()['y'] < 320
            page.click('#theme')
            page.click('a[href="prs.html?state=merged"]')
            assert page.input_value('#state') == 'merged'
            page.fill('#q', 'https://github.com/lefttosolve2/open-math-agents/pull/344302')
            page.wait_for_url("**/prs.html?q=*344302&state=merged")
            page.reload()
            assert page.locator('article').count() == 1
            page.click('article summary')
            assert page.get_by_text('Source run ↗').first.is_visible()
            page.click('#reset')
            assert page.locator('article').count() > 20
            page.select_option('#status', 'Pending')
            assert page.locator('article').count() > 0
            for name in ('index','prs','rankings','history','telemetry','performance','benchmarks','results'):
                page.goto(base + name + '.html')
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width, name)
                if name == 'rankings':
                    assert '#311061' not in page.inner_text('main')
                    for metric in ('Storage','Combined','Seconds saved'):
                        page.select_option('#metric', metric)
                        assert page.locator('article').count()
            assert not errors, errors
            print(width, 'passed')
        browser.close()
        server.shutdown()


if __name__ == '__main__':
    smoke()
