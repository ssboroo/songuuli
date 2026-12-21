import tempfile, unittest, json, threading
from http.client import HTTPConnection
import server

class TestReports(unittest.TestCase):
    def test_private_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            server.DB=tmp+'/db'
            with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as app:
                threading.Thread(target=app.serve_forever,daemon=True).start()
                client=HTTPConnection(*app.server_address)
                for url,code in [('http://example.org',400),('https://example.org',201)]:
                    payload=json.dumps(dict(kind='Зар',url=url,note='Туршилтын мэдээлэл'))
                    client.request('POST','/api/reports',payload,{'Content-Type':'application/json'})
                    self.assertEqual(client.getresponse().status,code)
                for path in ['/api/reports','/reports.sqlite3','/server.py']:
                    client.request('GET',path)
                    self.assertEqual(client.getresponse().status,404)
                with server.database() as db:
                    self.assertEqual(db.execute('SELECT state FROM reports').fetchall(),[('pending',)])
                app.shutdown()
