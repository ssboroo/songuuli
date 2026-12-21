import tempfile,unittest
from fastapi.testclient import TestClient
import server

def sample():
    return dict(demo=False,ads=[["А","Facebook","2027-02-01",2400,"https://example.org/1"]],
                finance=[],people=[],promises=[],poll=None)

class Workspaces(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        old=server.DB
        self.addCleanup(setattr,server,"DB",old)
        server.DB=folder.name+'/test.sqlite3'
        self.client=TestClient(server.app)
        self.owner=server.provision("uno","Admin","owner","Team 1")
        self.editor=server.provision("uno","Editor","editor")
        self.viewer=server.provision("uno","Reader","viewer")
        self.other=server.provision("dos","Admin","owner","Team 2")

    def call(self,path,key=None,data=None,code=200):
        h={"Authorization":"Bearer "+key} if key else {}
        response=self.client.request("GET" if data is None else "POST","/api/"+path,headers=h,json=data)
        self.assertEqual(response.status_code,code,response.text)
        return response.json()

    def save(self,key,head=0,code=200,body=None):
        return self.call("versions",key,dict(head=head,data=body or sample()),code)

    def test_versions(self):
        self.call("me",code=401)
        self.save(self.viewer,code=403)
        self.save(self.editor)
        self.save(self.owner,code=409)
        self.call("versions/1",self.other,code=404)
        self.call("public/uno",code=404)
        self.call("publish/1",self.editor,{},403)
        self.call("publish/1",self.owner,{})
        self.save(self.editor,1)
        self.assertEqual(self.call("public/uno")["rev"],1)
        self.assertEqual(self.call("me",self.viewer)["head"],2)
        self.call("publish/0",self.owner,{})
        self.call("public/uno",code=404)

    def test_moderation(self):
        self.save(self.owner)
        self.call("publish/1",self.owner,{})
        tip=dict(kind="Зар",url="https://example.org/tip",note="Туршилтын тайлбар")
        self.call("public/dos/reports",None,tip,404)
        uid=self.call("public/uno/reports",None,tip,201)["id"]
        self.call("reports",self.viewer,code=403)
        self.call("reports",code=401)
        self.assertEqual(self.call("reports",self.other),[])
        self.assertEqual(self.call("reports",self.editor)[0]["id"],uid)
        self.call(f"reports/{uid}/reviewed",self.other,{},404)
        self.call(f"reports/{uid}/reviewed",self.editor,{})
        self.assertFalse(self.call("reports",self.owner))
        self.assertNotIn(tip["note"],str(self.call("public/uno")))

    def test_validation(self):
        self.save(self.owner,code=422,body=dict(sample(),demo=True))
        b=sample()
        b["ads"]*=2
        self.save(self.owner,code=422,body=b)
        for i,v in [(2,"2027-02-30"),(3,-1),(4,"javascript:1")]:
            b=sample()
            b["ads"][0][i]=v
            self.save(self.owner,code=422,body=b)
        self.assertEqual(self.call("me",self.owner)["head"],0)

    def test_daily(self):
        from services import create_reports
        from datetime import date
        b=sample()
        b["checks"]=[["2027-02-01","Мэдэгдэл","Баримт дутуу","Эх сурвалж дутуу",
                      "https://example.org/a","https://example.org/b"]]
        b["ads"].append(["Б","Facebook","2027-01-31",1200,"https://example.org/2"])
        self.save(self.owner,body=b)
        self.call("publish/1",self.owner,{})
        with server.database() as db:
            for _ in range(2):
                create_reports(db,date(2027,2,1))
            create_reports(db,date(2027,2,2))
        days=self.call("public/uno/daily")["days"]
        self.assertEqual(len(days),2)
        self.assertEqual(days[1]["change"],100)
        self.assertEqual(days[1]["checks"],1)
        self.assertIsNone(days[0]["change"])
        self.assertIsNone(days[0]["total"])
        self.call("publish/0",self.owner,{})
        self.call("public/uno/daily",code=404)
        b["checks"][0][4]=b["checks"][0][5]
        self.save(self.editor,1,422,b)

    def test_free_access(self):
        import os
        from unittest.mock import patch
        self.save(self.owner)
        self.call("publish/1",self.owner,{})
        with patch.dict(os.environ,OPENAI_API_KEY="test",ENABLE_PAID_AI="0"),patch("services.httpx.post") as send:
            self.assertEqual(self.call("public/uno")["data"],sample())
            self.assertEqual(self.call("public/uno/daily")["rev"],1)
            for key in (self.owner,self.editor,self.viewer):
                config=self.call("tools",key)
                self.assertFalse(config["ai"])
                self.assertNotIn("invoices",config)
            self.call("analysis/1",self.owner,{},503)
            send.assert_not_called()

    def test_ai(self):
        import os,json
        from unittest.mock import patch
        self.save(self.owner)
        self.call("analysis/1",self.editor,{},403)
        with patch.dict(os.environ,OPENAI_API_KEY="test",ENABLE_PAID_AI="1"),patch("services.httpx.post") as request:
            request.return_value.json.return_value={"status":"completed","output":[
                {"content":[{"type":"output_text","text":"Тайлан"}]}]}
            for _ in range(2):
                self.assertEqual(self.call("analysis/1",self.owner,{})["text"],"Тайлан")
            self.assertEqual(request.call_count,1)
            sent=json.loads(request.call_args.kwargs["json"]["input"])
            self.assertEqual(sent,dict(count=1,platforms={"Facebook":{"ads":1,"MNT":2400,"with_impressions":0}}))

    def test_meta(self):
        from unittest.mock import patch
        import os
        self.call("meta?q=test",self.viewer,code=403)
        with patch.dict(os.environ,META_ACCESS_TOKEN="test"),patch("services.httpx.get") as request:
            ad={"id":"100","currency":"USD","spend":{"lower_bound":"10","upper_bound":"99"},
                "ad_delivery_start_time":"2027-02-02T00:00:00Z"}
            request.return_value.json.return_value={"data":[ad,ad,dict(ad,id="101",ad_delivery_start_time="2026-01-01")]}
            rows=self.call("meta?q=test",self.editor)["ads"]
            self.assertEqual(len(rows),1)
            self.assertEqual((rows[0]["low"],rows[0]["high"]),(10,99))
            self.assertNotIn("Authorization",rows[0])

    def test_public_video_metadata(self):
        import os
        from unittest.mock import patch
        youtube={"url":"https://youtu.be/M3r2XDceM6A?x=1"}
        self.call("video",self.viewer,youtube,403)
        with patch.dict(os.environ,YOUTUBE_API_KEY=""),patch("services.httpx.get") as get:
            self.call("video",self.editor,{"url":"https://example.org/video/12345"},422)
            get.assert_not_called()
            get.return_value.json.return_value={"author_name":"Publisher","title":"Clip","html":"unused"}
            out=self.call("video",self.editor,youtube)
            self.assertEqual(out["platform"],"YouTube")
            self.assertEqual(out["statistics"],{})
            self.assertNotIn("html",out)
            self.assertEqual(get.call_args.args[0],"https://www.youtube.com/oembed")
            out=self.call("video",self.owner,{"url":"https://www.tiktok.com/@sample/video/1000000"})
            self.assertEqual(out["platform"],"TikTok")
            self.assertEqual(get.call_args.args[0],"https://www.tiktok.com/oembed")
            get.return_value.json.return_value={"type":"video","embed_product_id":"1000000"}
            partial=self.call("video",self.owner,{"url":"https://www.tiktok.com/@sample/video/1000000"})
            self.assertEqual(partial["title"],"Гарчиг ирээгүй")

    def test_youtube_statistics(self):
        import os
        from unittest.mock import patch
        with patch.dict(os.environ,YOUTUBE_API_KEY="test"),patch("services.httpx.get") as get:
            get.return_value.json.return_value={"items":[{"snippet":{"channelTitle":"Publisher","title":"Clip"},
                "statistics":{"viewCount":"10","likeCount":"0"}}]}
            result=self.call("video",self.editor,{"url":"https://www.youtube.com/shorts/M3r2XDceM6A"})
            self.assertEqual(result["statistics"],{"viewCount":10,"likeCount":0})
            self.assertNotIn("test",str(result))

    def test_unified_request(self):
        from unittest.mock import patch
        import os
        self.save(self.owner)
        batch={"query":"example","analysis_rev":1,"videos":[
            "https://youtu.be/M3r2XDceM6A","https://www.youtube.com/watch?v=M3r2XDceM6A",
            "https://www.tiktok.com/@sample/video/1000000","https://example.org/bad"]}
        self.call("connect",None,batch,401)
        self.call("connect",self.viewer,batch,403)
        self.call("connect",self.editor,batch,403)
        with patch.dict(os.environ,ENABLE_PAID_AI="1",META_ACCESS_TOKEN="internal"), \
            patch("services.analysis",return_value={"text":"summary"}) as ai, \
            patch("services.meta_ads",return_value={"ads":[],"partial":False}) as meta, \
            patch("services.video_metadata",side_effect=[{"title":"sample"},{"title":"second"}]) as video:
            r=self.call("connect",self.owner,batch)
            self.assertEqual(r["duplicates"],1)
            self.assertEqual(r["succeeded"],4)
            self.assertEqual(video.call_count,2)
            self.assertEqual({x["source"] for x in r["results"]},{"Meta","YouTube","TikTok","AI","URL"})
            self.assertNotIn("internal",str(r))
            ai.assert_called_once()
            meta.assert_called_once_with("example")

    def test_connection_isolation(self):
        import os
        from unittest.mock import patch
        batch={"query":"example","videos":["https://youtu.be/M3r2XDceM6A"]}
        self.call("connect",self.owner,{},422)
        self.call("connect",self.editor,{"videos":batch["videos"]*11},422)
        with patch.dict(os.environ,META_ACCESS_TOKEN=""),patch("services.video_metadata",return_value={"title":"sample"}):
            r=self.call("connect",self.editor,batch)
            self.assertEqual(r["succeeded"],1)
            self.assertEqual(r["results"][0]["code"],503)
            self.assertEqual(r["results"][1]["data"]["title"],"sample")
        with patch.dict(os.environ,META_ACCESS_TOKEN="test"),patch("services.meta_ads",return_value={"ads":[]}),patch("services.video_metadata",side_effect=RuntimeError("secret")):
            for _ in range(6):
                r=self.call("connect",self.editor,batch)
                self.assertEqual(r["succeeded"],1)
                self.assertNotIn("secret",str(r))
            r=self.call("connect",self.editor,batch)
            self.assertIn(429,[item.get("code") for item in r["results"]])
            self.assertEqual(self.call("connect",self.other,batch)["succeeded"],1)

    def test_public_directory_and_admin(self):
        self.assertEqual(self.client.get('/admin').status_code,200)
        self.save(self.owner)
        self.assertEqual(self.call("directory")["reports"],[])
        self.call("publish/1",self.owner,{})
        self.save(self.owner,1)
        rows=self.call("directory")["reports"]
        self.assertEqual([(r["id"],r["rev"]) for r in rows],[("uno",1)])
        self.assertEqual(set(rows[0]),{"id","title","rev","created"})
        self.call("admin/status",code=401)
        self.call("admin/status",self.viewer,code=403)
        self.assertEqual(self.call("admin/status",self.editor)["members"],[])
        self.assertEqual(len(self.call("admin/status",self.owner)["members"]),3)
        self.call("publish/0",self.owner,{})
        self.assertEqual(self.call("directory")["reports"],[])

    def test_membership_management(self):
        body={"label":"Editor"}
        self.call("admin/revoke",self.editor,body,403)
        self.call("admin/revoke",self.other,body,404)
        self.call("admin/revoke",self.owner,{"label":"Admin"},409)
        self.call("me",self.editor)
        self.call("admin/revoke",self.owner,body)
        self.call("me",self.editor,code=401)
        self.call("me",self.owner)

class ApifyTests(unittest.TestCase):
    def test_mn(self):
        import os, services
        from unittest.mock import patch
        row=dict(ad_archive_id="234",start_date="2027-01-05",byline="Test",
                 publisher_platforms=["facebook"],spend=dict(lower_bound=0,upper_bound=99,currency="USD"))
        with patch.dict(os.environ,APIFY_TOKEN="fake"),patch("services.httpx.post") as post:
            self.assertTrue(server.capabilities()["meta"])
            post.return_value.json.return_value=[row,row,dict(row,start_date="2024-01-05")]
            result=services.meta_ads("Test")
            self.assertEqual(post.call_args.kwargs["json"]["countries"],["MN"])
            self.assertEqual(len(result["ads"]),1)
            self.assertEqual(result["ads"][0]["low"],0)
            self.assertNotIn("fake",str(result))
            post.return_value.json.return_value=[]
            self.assertEqual(services.meta_ads("Test")["ads"],[])
            post.return_value.json.return_value={"error":"fake"}
            with self.assertRaises(services.HTTPException):
                services.meta_ads("Test")

class SpendTests(unittest.TestCase):
    def test_daily_breakdown(self):
        b=sample()
        m=dict(kind="Дэмжигч",proof="https://example.org/proof",
               days=[["2027-02-01",400],["2027-02-02",2000]])
        b["ads"][0].extend(["Тодорхойгүй","Topic",100,None,None,None,"MN",m])
        server.validate(b)
        for change in (dict(proof=b["ads"][0][4]),dict(proof="http://example.org"),
                       dict(kind="other"),dict(days=[["2027-02-01",200]]),
                       dict(days=[["2027-01-31",2400]]),
                       dict(days=[["2027-02-01",400],["2027-02-01",2000]])):
            b["ads"][0][12]={**m,**change}
            with self.assertRaises(server.HTTPException):
                server.validate(b)

class ScheduledSpend(unittest.TestCase):
    def test_refresh(self):
        import scheduler,os,services
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, patch.object(server,"DB",tmp+"/spend.db"), \
             patch.dict(os.environ,APIFY_TOKEN="private-key",APIFY_SYNC="1"),patch("services.httpx.post") as post:
            server.initialize()
            r=dict(type="advertiser",country="MN",pageId="123",pageName="Sample",reportDate="2025-04-01",
                   currency="USD",amountSpent=100,amountSpentIsUpperBound=True,numberOfAds=2)
            post.return_value.json.side_effect=[[dict(r,timePreset=p)] for p in services.REPORT_PERIODS]
            scheduler.sync_spend()
            scheduler.sync_spend()
            self.assertEqual(post.call_count,2)
            response=TestClient(server.app).get("/api/mn-spend")
            self.assertNotIn("private-key",response.text)
            self.assertTrue(response.json()[0]["latest"]["rows"][0]["upper"])
            with patch("services.today",return_value=services.today()+services.timedelta(days=1)):
                post.return_value.json.side_effect=[[],[dict(r,country="US",timePreset="last_90_days")]]
                scheduler.sync_spend()
                for item in server.mn_spend():
                    self.assertEqual(item["attempt"]["state"],"failed")
                    self.assertEqual(item["latest"]["date"],"2025-04-01")
