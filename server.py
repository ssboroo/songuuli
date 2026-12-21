"""Election workspaces. Run locally with python server.py."""
import argparse
from contextlib import contextmanager
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parent
DB = os.getenv("SONGUULI_DB", str(ROOT / "workspaces.sqlite3"))
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
ROLES = ("owner", "editor", "viewer")
SCHEMA = """
CREATE TABLE IF NOT EXISTS spaces(
 id TEXT PRIMARY KEY, title TEXT NOT NULL, published INTEGER, head INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS members(
 digest TEXT PRIMARY KEY, space TEXT, label TEXT, role TEXT, UNIQUE(space,label));
CREATE TABLE IF NOT EXISTS versions(
 space TEXT, rev INTEGER, body TEXT, actor TEXT, created DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(space,rev));
CREATE TABLE IF NOT EXISTS tips(
 id TEXT PRIMARY KEY, space TEXT, kind TEXT, url TEXT, note TEXT,
 state TEXT DEFAULT 'pending', created DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS queue ON tips(space,state,created);
CREATE TABLE IF NOT EXISTS events(
 space TEXT, actor TEXT, action TEXT, created DEFAULT CURRENT_TIMESTAMP);
"""

@contextmanager
def database():
    conn = sqlite3.connect(DB, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def initialize():
    with database() as conn:
        conn.executescript(SCHEMA)

def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()

def event(db, user, action):
    db.execute("INSERT INTO events(space,actor,action) VALUES(?,?,?)",
               (user["space"], user["label"], action))

def provision(space, label, role, title=None):
    if not re.fullmatch("[a-z0-9-]{1,48}", space) or role not in ROLES or not label.strip():
        raise ValueError("Invalid slug, label or role")
    key = secrets.token_urlsafe(32)
    initialize()
    with database() as db:
        if title:
            db.execute("INSERT INTO spaces(id,title) VALUES(?,?)", (space,title))
        elif not db.execute("SELECT 1 FROM spaces WHERE id=?", (space,)).fetchone():
            raise ValueError("Unknown workspace")
        db.execute("INSERT INTO members VALUES(?,?,?,?)", (digest(key),space,label,role))
        event(db,dict(space=space,label="CLI"),f"add {label} ({role})")
    return key

def require(condition, status=422):
    if not condition:
        raise HTTPException(status)

def member(db, request, roles=ROLES):
    auth = request.headers.get("authorization","")
    require(auth.startswith("Bearer "),401)
    user = db.execute("SELECT space,label,role FROM members WHERE digest=?",
                      (digest(auth[7:]),)).fetchone()
    require(user,401)
    require(user["role"] in roles,403)
    return user

def text(value):
    return isinstance(value,str) and 0 < len(value) <= 2048 and value.strip()==value

def url(value):
    if not text(value) or not value.startswith("https://") or any(c.isspace() for c in value):
        return False
    parsed = urlsplit(value)
    return parsed.hostname and not parsed.username and '\\' not in value

def day(value):
    return text(value) and date.fromisoformat(value).isoformat()==value

def count(value):
    return type(value) is int and 0 <= value <= 10**12

def validate(b):
    require(isinstance(b,dict) and set(b)=={"demo","ads","people","poll","promises","finance"})
    require(b["demo"] is False)
    for k in ("ads","people","promises","finance"):
        require(isinstance(b[k],list) and len(b[k])<=5000)
    names=set()
    for p in b["people"]:
        require(set(p)=={"name","party","url"} and text(p["name"]) and text(p["party"]) and url(p["url"]))
        require(p["name"] not in names)
        names.add(p["name"])
    seen=set()
    for a in b["ads"]:
        require(isinstance(a,list) and len(a) in (5,12) and text(a[0]))
        require(a[1] in ("Facebook","Instagram","YouTube","TikTok") and day(a[2])
                and a[2].startswith(("2027-01","2027-02")))
        require(count(a[3]) and a[3]>0 and url(a[4]) and a[4] not in seen)
        if len(a)==12:
            require(all(text(a[i]) for i in (5,6,11)) and all(x is None or count(x) for x in a[7:11]))
        names.add(a[0])
        seen.add(a[4])
    p=b["poll"]
    if p is not None:
        require(set(p)=={"org","url","size","date","previous","results"})
        require(text(p["org"]) and url(p["url"]) and count(p["size"]) and p["size"]>0)
        require(day(p["date"]) and day(p["previous"]) and p["date"]>p["previous"])
        results=p["results"]
        require(isinstance(results,list) and results)
        for row in results:
            require(isinstance(row,list) and len(row)==3 and text(row[0]) and
                    all(type(x) in (float,int) and 0<=x<=100 for x in row[1:]))
            names.add(row[0])
        require(len(set(r[0] for r in results))==len(results))
        require(all(sum(r[i] for r in results)<=100.00001 for i in (1,2)))
    require(0<len(names)<=100)
    for r in b["finance"]:
        require(isinstance(r,list) and len(r)==6 and r[0] in names and day(r[1]) and
                r[2] in ("Хандив","Зарлага") and text(r[3]) and count(r[4]) and url(r[5]))
    for r in b["promises"]:
        require(isinstance(r,list) and len(r)==5 and r[0] in names and all(map(text,r[:4])) and url(r[4]))

async def payload(request,limit=2000000):
    require(request.headers.get("content-type","").split(";")[0]=="application/json",415)
    raw=bytearray()
    async for part in request.stream():
        require(len(raw)+len(part)<=limit,413)
        raw.extend(part)
    body=json.loads(raw)
    require(isinstance(body,dict))
    return body

@app.middleware("http")
async def headers(request,call_next):
    response=await call_next(request)
    response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
        "Referrer-Policy":"no-referrer","X-Frame-Options":"DENY",
        "Content-Security-Policy":"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"})
    return response

async def invalid(request,exc):
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail":"Invalid data"},422)

for error in (ValueError,KeyError,TypeError,RecursionError,IndexError):
    app.add_exception_handler(error,invalid)

@app.get("/")
@app.get("/index.html")
def index():
    return FileResponse(ROOT/"index.html")

def snapshot(db,space,rev):
    row=db.execute("SELECT body,created FROM versions WHERE space=? AND rev=?",(space,rev)).fetchone()
    require(row,404)
    return dict(rev=rev,data=json.loads(row["body"]),created=row["created"])

@app.get("/api/public/{space}")
def published(space:str):
    with database() as db:
        s=db.execute("SELECT title,published FROM spaces WHERE id=?",(space,)).fetchone()
        require(s and s["published"],404)
        return dict(title=s["title"],**snapshot(db,space,s["published"]))

@app.get("/api/me")
def profile(request:Request):
    with database() as db:
        u=member(db,request)
        space=u["space"]
        s=db.execute("SELECT * FROM spaces WHERE id=?",(space,)).fetchone()
        versions=db.execute("SELECT rev,actor,created FROM versions WHERE space=? ORDER BY rev DESC LIMIT 50",(space,))
        events=db.execute("SELECT actor,action,created FROM events WHERE space=? ORDER BY rowid DESC LIMIT 30",(space,))
        return dict(**dict(u),**dict(s),versions=list(map(dict,versions)),events=list(map(dict,events)))

@app.get("/api/versions/{rev}")
def get_version(rev:int,request:Request):
    with database() as db:
        return snapshot(db,member(db,request)["space"],rev)

@app.post("/api/versions")
async def save_version(request:Request):
    with database() as db:
        u=member(db,request,ROLES[:2])
        b=await payload(request)
        validate(b["data"])
        require(count(b["head"]))
        rev=b["head"]+1
        require(db.execute("UPDATE spaces SET head=? WHERE id=? AND head=?",
                           (rev,u["space"],b["head"])).rowcount,409)
        db.execute("INSERT INTO versions(space,rev,body,actor) VALUES(?,?,?,?)",
                   (u["space"],rev,json.dumps(b["data"],ensure_ascii=False),u["label"]))
        event(db,u,f"save v{rev}")
        return {"rev":rev}

@app.post("/api/publish/{rev}")
def publish(rev:int,request:Request):
    with database() as db:
        u=member(db,request,("owner",))
        if rev:
            snapshot(db,u["space"],rev)
        db.execute("UPDATE spaces SET published=? WHERE id=?",(rev or None,u["space"]))
        event(db,u,f"publish v{rev}" if rev else "unpublish")
        return {"published":rev}

@app.post("/api/public/{space}/reports",status_code=201)
async def report(space:str,request:Request):
    b=await payload(request,16000)
    require(b["kind"] in ("Зар","Санхүү","Залруулга","Бусад") and url(b["url"])
            and text(b["note"]) and 10<=len(b["note"])<=2000)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        require(db.execute("SELECT 1 FROM spaces WHERE id=? AND published IS NOT NULL",(space,)).fetchone(),404)
        recent=db.execute("SELECT COUNT(*) FROM tips WHERE space=? AND created>=datetime('now','-1 minute')",(space,)).fetchone()[0]
        require(recent<60,429)
        uid=secrets.token_hex(12)
        db.execute("INSERT INTO tips(id,space,kind,url,note) VALUES(?,?,?,?,?)",
                   (uid,space,b["kind"],b["url"],b["note"]))
        return {"id":uid}

@app.get("/api/reports")
def inbox(request:Request):
    with database() as db:
        u=member(db,request,ROLES[:2])
        return [dict(r) for r in db.execute("SELECT * FROM tips WHERE space=? AND state='pending' ORDER BY rowid LIMIT 100",(u["space"],))]

@app.post("/api/reports/{uid}/{state}")
def review(uid:str,state:str,request:Request):
    require(state in ("reviewed","rejected"))
    with database() as db:
        u=member(db,request,ROLES[:2])
        require(db.execute("UPDATE tips SET state=? WHERE space=? AND id=? AND state='pending'",
                           (state,u["space"],uid)).rowcount,404)
        event(db,u,state+" "+uid)
        return {"state":state}

initialize()
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["create","add","revoke","serve"],default="serve",nargs="?")
    parser.add_argument("space",nargs="?")
    parser.add_argument("label",nargs="?")
    parser.add_argument("--title")
    parser.add_argument("--role",choices=ROLES,default="viewer")
    args=parser.parse_args()
    if args.action=="serve":
        import uvicorn
        uvicorn.run(app,host="127.0.0.1",port=8000)
    elif not args.space or not args.label:
        parser.error("Specify space and label")
    elif args.action=="revoke":
        with database() as conn:
            if conn.execute("DELETE FROM members WHERE space=? AND label=?",(args.space,args.label)).rowcount:
                event(conn,dict(space=args.space,label="CLI"),"revoke "+args.label)
    elif args.action=="create":
        print(provision(args.space,args.label,"owner",args.title or args.space))
    else:
        print(provision(args.space,args.label,args.role))
