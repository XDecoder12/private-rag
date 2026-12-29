import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import access
from app.routes import devices
from deployment import website_access as auth
from deployment.website import create_app
from tests.test_device_manager import manager, mutate, FLAGS

HOST = "sample.ngrok-free.app"
URL = "https://"+HOST
IP = "203.0.113.8"


@pytest.fixture
def site(manager):
    secrets = mutate("add",label="Example",flags=FLAGS)
    auth.initialize()
    client = TestClient(create_app(HOST), base_url=URL, client=("127.0.0.1",1111),
                        headers={"Origin":URL,"X-Forwarded-For":IP,"X-Forwarded-Proto":"https"},
                        follow_redirects=False)
    return client,dict(name="student73",password=secrets["student73"],role="Student/Researcher")


def test_public_and_private(site):
    c,creds = site
    assert c.get("/").status_code==303
    page = c.get("/ui/login.html")
    assert page.status_code==200 and '<select name="role" required>' in page.text
    assert all(f"<option>{role}</option>" in page.text for role in access.ROLES)
    assert 'method="post"' in page.text
    for asset in ("style.css","website-login.js"):
        assert c.get("/ui/"+asset).status_code==200
    for route in ("/documents","/health","/access/me","/access/devices","/openapi.json"):
        assert c.get(route).status_code==401
    for route in ("/documents/upload","/chat/retrieve","/chat/ask","/access/decision"):
        assert c.post(route,json={}).status_code==401
    assert c.post("/access/login",json=creds).status_code==401
    auth.configure(creds["name"],True,[])
    assert c.post("/access/login",json=creds,headers={"Origin":"https://other.invalid"}).status_code==403
    assert c.post("/access/login",json=dict(creds,password="wrong")).status_code==401
    assert c.post("/access/login",json=dict(creds,role="Admin")).status_code==401
    assert c.post("/access/login",json={k:v for k,v in creds.items() if k!="role"}).status_code==401
    assert auth.COOKIE not in c.cookies
    r=c.post("/access/login",json=creds)
    assert r.status_code==200
    assert all(s in r.headers["set-cookie"] for s in ("Secure","HttpOnly","SameSite=strict","Path=/"))
    assert c.get("/access/me").json()["role"]=="Student/Researcher"
    assert c.get("/ui/").status_code==200
    for asset in ("workspace.js","roles.js"):
        assert c.get("/ui/"+asset).status_code==200
    assert c.get("/access/devices").status_code==404
    assert c.get("/access/website").status_code==404
    assert c.get("/access/requests").status_code==403
    assert c.post("/documents/upload",json={}).status_code==403
    assert c.delete("/documents/test").status_code==403
    assert c.post("/chat/ask",json={"question":"test","pipeline":"shared"}).status_code==403
    assert c.post("/chat/retrieve",json={"query":"test","document_ids":[]}).json()["results"]==[]
    assert c.post("/access/logout",json={}).status_code==200
    assert c.get("/access/me").status_code==401


def test_restrict_and_revoke(site):
    c,data=site
    auth.configure(data["name"],True,[IP])
    c.headers["X-Forwarded-For"]=IP+", 192.0.2.9"
    assert c.post("/access/login",json=data).status_code==401
    c.headers["X-Forwarded-For"]="192.0.2.9, "+IP
    assert c.post("/access/login",json=data).status_code==200
    token=c.cookies[auth.COOKIE]
    assert auth.resolve(token,"192.0.2.9") is None
    auth.configure(data["name"],False,[])
    assert auth.resolve(token,IP) is None
    auth.configure(data["name"],True,[])
    assert auth.resolve(token,IP) is None
    assert c.post("/access/login",json=data).status_code==200
    mutate("reset",name=data["name"])
    assert c.get("/access/me").status_code==401


def test_limit_and_headers(site):
    c,data=site
    assert c.get("/",headers={"Host":"other.invalid"}).status_code==403
    assert c.get("/",headers={"X-Forwarded-Proto":"https,http"}).status_code==403
    assert c.post("/access/login",content=b"x"*65537).status_code==413
    for _ in range(5):
        assert c.post("/access/login",json=data).status_code==401
    assert c.post("/access/login",json=data).status_code==429


def test_local_control_and_isolation(site):
    c,data=site
    api=FastAPI()
    api.include_router(access.router)
    api.include_router(devices.router)
    local="http://127.0.0.1:8000"
    a=TestClient(api,base_url=local,client=("127.0.0.1",3333),headers={"Origin":local})
    assert a.get("/access/website").status_code==401
    with access.database() as db:
        db.execute("INSERT INTO sessions VALUES(?,?,?)",("demo","admin73",9999999999))
    a.cookies.set("rag_session","demo")
    assert a.post("/access/website",json=dict(name=data["name"],enabled=True,networks=[])).status_code==200
    assert data["name"] in a.get("/access/website").json()
    c.cookies.set("rag_session","demo")
    assert c.get("/access/me").status_code==401
    assert c.post("/access/login",json=data).status_code==200
    a.cookies.set("rag_session",c.cookies[auth.COOKIE])
    assert a.get("/access/me").status_code==401
    with access.database() as db:
        db.execute("UPDATE website_sessions SET seen=0")
    assert c.get("/access/me").status_code==401


def test_document_scope(site,monkeypatch):
    from app import scoped_chat
    from app.routes import documents
    c,data=site
    auth.configure(data["name"],True,[])
    assert c.post("/access/login",json=data).status_code==200
    def inventory():
        return {"documents":[{"document_id":k,"filename":k+".pdf"} for k in ("open","private")]}
    monkeypatch.setattr(documents,"CENTRAL_HOST",True)
    monkeypatch.setattr(documents,"indexed_documents",inventory)
    monkeypatch.setattr(scoped_chat,"indexed_documents",inventory)
    with access.database() as db:
        db.execute("INSERT INTO catalog VALUES('open','annual',1)")
    docs=c.get("/documents").json()["documents"]
    assert [d["document_id"] for d in docs]==["open","private"]
    assert docs[0]["selectable"] and not docs[1]["selectable"]
    assert not docs[1]["allowed"] and "collection" not in docs[1]
    assert c.post("/access/request?doc=private",content=b"").is_success
    assert c.get("/access/grants").json()=={"private":"pending"}
    for path,field in (("ask","question"),("retrieve","query")):
        assert c.post("/chat/"+path,json={field:"test","document_ids":["private"]}).status_code==403


def test_expiry_and_pause(site):
    c,data=site
    auth.configure(data["name"],True,[])
    assert c.post("/access/login",json=data).status_code==200
    with access.database() as db:
        db.execute("UPDATE website_sessions SET created=0")
    assert c.get("/ui/").status_code==303
    assert c.post("/access/login",json=data).status_code==200
    from tests.test_device_manager import IP as device
    mutate("permissions",flags={device:dict(FLAGS,Dashboard=False)})
    mutate("permissions",flags={device:FLAGS})
    assert c.get("/access/me").status_code==401
