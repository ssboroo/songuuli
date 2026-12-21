"""Local application server. No directory listing or public reports endpoint."""
import json, sqlite3, os, uuid, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
DB = os.environ.get("REPORT_DB", str(ROOT / "reports.sqlite3"))

def database():
    db = sqlite3.connect(DB)
    db.execute("""CREATE TABLE IF NOT EXISTS reports(
        id TEXT PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
        kind TEXT, url TEXT, note TEXT, state TEXT DEFAULT 'pending')""")
    return db

class Handler(BaseHTTPRequestHandler):
    def answer(self, status, value, mime="application/json"):
        content = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self.answer(200, (ROOT/"index.html").read_bytes(), "text/html")
        if self.path == "/api/status":
            return self.answer(200, {"reports": True})
        if self.path == "/election.json" and (ROOT/"election.json").exists():
            return self.answer(200, (ROOT/"election.json").read_bytes())
        self.answer(404, {})

    def do_POST(self):
        if self.path != "/api/reports":
            return self.answer(404,{})
        try:
            size = int(self.headers.get("Content-Length",0))
            if not 0 < size <= 16000 or self.headers.get_content_type() != "application/json":
                raise ValueError
            obj = json.loads(self.rfile.read(size))
            kind, url, note = (obj[key].strip() for key in ("kind","url","note"))
            parsed = urlsplit(url)
            if (kind not in ("Зар","Залруулга","Санхүү","Бусад") or
                parsed.scheme != "https" or not parsed.hostname or parsed.username or
                len(url)>1024 or not 10<=len(note)<=2000):
                raise ValueError
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            return self.answer(400,{})
        uid = uuid.uuid4().hex
        with database() as db:
            db.execute("INSERT INTO reports(id,kind,url,note) VALUES(?,?,?,?)",
                       (uid,kind,url,note))
        self.answer(201,{"id":uid})

if __name__=="__main__":
    args=sys.argv[1:]
    if not args:
        ThreadingHTTPServer(("127.0.0.1",8000),Handler).serve_forever()
    elif args==["pending"]:
        with database() as db:
            for row in db.execute("SELECT * FROM reports WHERE state='pending'"):
                print(json.dumps(row,ensure_ascii=False))
    elif len(args)==2 and args[0] in ("reviewed","rejected"):
        with database() as db:
            print(db.execute("UPDATE reports SET state=? WHERE id=?",args).rowcount)
    else:
        sys.exit("server.py [pending | reviewed ID | rejected ID]")
