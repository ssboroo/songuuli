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
