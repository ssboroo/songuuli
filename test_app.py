"""Optional Chromium end-to-end tests against a temporary workspace."""
import os, socket, tempfile, threading, time, unittest
import server, uvicorn
from playwright.sync_api import sync_playwright

class TestSite(unittest.TestCase):
    def test_site(self):
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
            old=server.DB
            self.addCleanup(setattr,server,'DB',old)
            server.DB=folder+'/test.db'
            key=server.provision("test","user","owner","Test")
            sock=socket.socket()
            sock.bind(('127.0.0.1',0))
            base='http://127.0.0.1:'+str(sock.getsockname()[1])
            app=uvicorn.Server(uvicorn.Config(server.app,log_level='warning'))
            thread=threading.Thread(target=app.run,kwargs={'sockets':[sock]},daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if app.started: break
                    time.sleep(.03)
                browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'))
                page=browser.new_page()
                page.set_default_timeout(4000)
                errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                import json
                with server.database() as db:
                    row=dict(pageId="123",page="Test",payer="",amount=100,upper=True,currency="USD",ads=2)
                    db.execute("INSERT INTO spend_reports VALUES(?,?,?)",("yesterday","2026-01-01",
                               json.dumps(dict(date="2026-01-01",rows=[row]))))
                page.goto(base+'/?spend=mn')
                page.wait_for_selector('#mnRows tbody tr')
                self.assertIn('≤ 100 USD',page.locator('#mnRows').inner_text())
                page.fill('#mnQuery','no match')
                self.assertEqual(page.locator('#mnRows tbody tr').count(),0)
                page.goto(base)
                page.wait_for_selector('.demoLink')
                self.assertFalse(page.locator('#teamButton').is_visible())
                page.click('.demoLink')
                page.wait_for_selector('#ranking tr')
                self.assertEqual(page.locator('#ranking tr').count(),4)
                self.assertEqual(page.locator('.editOnly:visible').count(),0)
                self.assertFalse(page.locator('#teamButton').is_visible())
                for width in [1280,375]:
                    page.set_viewport_size({'width':width,'height':850})
                    for i in range(10):
                        if width==375:
                            page.click('#menu')
                        page.locator('#tabs button').nth(i).click()
                        self.assertFalse(errors,errors)
                        self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth'),i)
                        if i==4:
                            page.fill('#query','Эдийн засаг')
                            self.assertEqual(page.locator('#archiveList > section:last-child table tbody tr').count(),25)
                            self.assertEqual(page.locator("#costRows tbody tr").count(),4)
                            page.select_option("#payFilter","pending")
                            page.select_option("#payFilter","")
                page.click('#menu')
                page.locator('#tabs button').first.click()
                page.click('#pie button:has-text("Facebook")')
                self.assertEqual(page.input_value('#platform'),'Facebook')
                page.click('#trend .mark.peak')
                page.wait_for_selector('#allDay')
                page.click('#allDay')
                self.assertEqual(page.input_value('#dayInput')[:4],"2027")
                page.goto(base+'/admin')
                page.wait_for_selector('#access')
                self.assertFalse(page.locator('main').is_visible())
                page.fill('#access',key)
                page.click('#signIn')
                page.wait_for_selector('#pendingCount')
                page.wait_for_selector('#staff table')
                page.wait_for_selector('#feedback',state='attached')
                page.click('#menu')
                page.locator('#tabs button').last.click()
                page.fill('#netVideos','https://example.org/invalid')
                with page.expect_response('**/api/connect') as response:
                    page.click('#checkAll')
                self.assertEqual(response.value.status,200)
                page.wait_for_selector('#connectionResults .down')
                page.click('#teamButton')
                page.click('#panel button:has-text("Бүртгэх")')
                page.fill('[name=name]','Тест')
                page.fill('[name=party]','Жишээ')
                page.fill('[name=url]','https://example.org/candidate')
                page.click('#entryForm button')
                page.click('text=Хувилбар хадгалах')
                page.wait_for_selector('text=v1 хадгалагдлаа')
                page.on('dialog',lambda d:d.accept())
                page.click('button:text-is("Нийтлэх")')
                page.wait_for_selector('text=Нийтийн тайлан v1')
                page.goto(base)
                page.wait_for_selector('#ranking tr')
                self.assertEqual(page.locator('#ranking tr').count(),1)
                self.assertIn('Тест',page.locator('#ranking').inner_text())
                self.assertEqual(page.locator('.editOnly:visible').count(),0)
                self.assertFalse(page.locator('#teamButton').is_visible())
                self.assertEqual(page.locator('#tabs button').count(),10)
                page.goto(base+'/?space=test')
                page.wait_for_selector('#ranking tr')
                page.click('#menu')
                page.locator('#tabs').get_by_text('Иргэдийн хяналт').click()
                page.fill('[name=url]','https://example.org/evidence')
                page.fill('[name=note]','Туршилтын тайлбар')
                page.click('#submitTip')
                page.wait_for_selector('text=Хүлээн авлаа')
                self.assertFalse(errors,errors)
                browser.close()
            finally:
                app.should_exit=True
                thread.join(3)
