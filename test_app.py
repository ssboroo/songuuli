import unittest, os, tempfile, threading
from playwright.sync_api import sync_playwright
import server

class TestSite(unittest.TestCase):
    def test_site(self):
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
            server.DB=folder+'/test.db'
            http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            threading.Thread(target=http.serve_forever,daemon=True).start()
            self.addCleanup(http.shutdown)
            browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'))
            p=browser.new_page()
            p.set_default_timeout(2000)
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.goto('http://127.0.0.1:'+str(http.server_port))
            print(errors)
            self.assertEqual(p.locator('#ranking tr').count(),4)
            for width in [1280,375]:
                p.set_viewport_size({'width':width,'height':850})
                for i in range(7):
                    p.locator('#tabs button').nth(i).click()
                    self.assertFalse(errors,errors)
                    self.assertTrue(p.evaluate('document.documentElement.scrollWidth<=innerWidth'),i)
                    if i==2:
                        p.fill('#query','Эдийн засаг')
                        self.assertEqual(p.locator('#panel tbody tr').count(),25)
                    if i==5:
                        p.fill('[name=url]','https://example.org/evidence')
                        p.fill('[name=note]','Туршилтын тайлбар')
                        p.click('#submitTip')
                        p.wait_for_selector('text=Хүлээн авлаа')
            self.assertEqual(p.request.get(p.url+'reports.sqlite3').status,404)
            with server.database() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM reports WHERE state='pending'").fetchone()[0],2)
            p.click('#tabs button:first-child')
            p.click('#ranking button')
            p.click('dialog .push')
            p.click('footer button:nth-child(2)')
            import json
            ad=['Тест','Facebook','2027-01-01',9100,'https://example.org/a']
            p.fill('#raw',json.dumps([ad,ad]))
            p.click('#content button')
            self.assertTrue(p.locator('#err').inner_text())
            p.fill('#raw',json.dumps([ad]))
            p.click('#content button')
            p.reload()
            self.assertIn('9,100',p.locator('#stats').inner_text())
            self.assertFalse(errors,errors)
            browser.close()
