import json
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from app import access
from deployment import device_access as registry
from deployment.hotspot_firewall import addresses

IP = "10.162.44.73"
FLAGS = {k:True for k in registry.FIELDS}


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "HOME", tmp_path)
    monkeypatch.setattr(access, "DOCUMENT_DB_PATH", tmp_path / "documents.sqlite3")
    devices = {"10.162.44.41":"A","10.162.44.151":"B"}
    (tmp_path/"legacy-access.local.json").write_text(json.dumps({"owner":"test-owner","devices":devices}))
    (tmp_path/"device-access.json").write_text(json.dumps({ip:FLAGS for ip in devices}))
    registry.initialize()
    api = FastAPI()
    api.include_router(access.router)

    @api.middleware("http")
    async def restrict(request: Request, call_next):
        request.state.device_check = registry.authorized
        return await call_next(request)

    return lambda ip: TestClient(api, base_url="https://testserver", client=(ip, 41000))


def mutate(action, **kwargs):
    return registry.edit(registry.snapshot()[0], action, IP, **kwargs)


def test_full_lifecycle(manager):
    credentials = mutate("add", label="Test", flags=FLAGS)
    assert len(credentials)==3
    c=manager(IP)
    other=manager("10.162.44.151")
    def login(client, password):
        return client.post("/access/login", json={"name":"admin73","role":"Admin","password":password})
    pw=credentials["admin73"]
    assert login(other,pw).status_code==403
    assert login(c,pw).is_success
    assert c.get("/access/me").is_success
    other.cookies.update(c.cookies)
    assert other.get("/access/me").status_code==401
    mutate("permissions",flags={IP:dict(FLAGS,Admin=False)})
    mutate("permissions",flags={IP:FLAGS})
    assert c.get("/access/me").status_code==401
    assert login(c,pw).is_success
    new=mutate("reset",name="admin73")["admin73"]
    assert c.get("/access/me").status_code==401
    assert login(c,pw).status_code==401
    assert login(c,new).is_success
    mutate("permissions",flags={IP:dict(FLAGS,Dashboard=False)})
    assert login(c,new).status_code==403
    mutate("permissions",flags={IP:FLAGS})
    assert c.get("/access/me").status_code==401
    mutate("create",name="sample",role="Employee")
    mutate("remove",name="sample")
    with pytest.raises(ValueError):
        mutate("remove",name="test-owner")
    mutate("delete")
    registry.initialize()
    assert IP not in registry.snapshot()[1]
    with access.database() as db:
        assert db.execute("SELECT count(*) FROM users").fetchone()[0]==0


def test_firewall_and_stale_updates(manager):
    for ip in ["10.162.44.65","10.162.44.20","10.162.44.0","10.162.44.255","192.168.1.1","*"]:
        with pytest.raises(ValueError):
            addresses({ip})
    v=registry.snapshot()[0]
    mutate("add",label="Test",flags=FLAGS)
    with pytest.raises(ValueError):
        registry.edit(v,"delete",IP)
    allowed, blocked=addresses(registry.active(registry.snapshot()[1]))
    assert allowed==["10.162.44.41",IP,"10.162.44.151"]
    assert "10.162.44.42-10.162.44.72" in blocked
    assert "10.162.44.74-10.162.44.150" in blocked
    assert addresses(set())[0]==[]


def test_legacy_access_requires_local_config(manager, tmp_path):
    with access.database() as db:
        assert registry.authorized(db,"10.162.44.41","test-owner","Admin")
        assert not registry.authorized(db,"10.162.44.41","other","Admin")
        (tmp_path/"legacy-access.local.json").unlink()
        assert not registry.authorized(db,"10.162.44.41","test-owner","Admin")


def test_other_networks_do_not_expand_firewall(manager):
    before = registry.active(registry.snapshot()[1])
    names = set()
    for ip in ("203.0.113.49", "192.168.1.49"):
        created = registry.edit(registry.snapshot()[0],"add",ip,label="Test",flags=FLAGS)
        assert len(created)==3 and names.isdisjoint(created)
        names.update(created)
        assert ip in registry.snapshot()[1]
        assert registry.active(registry.snapshot()[1]) == before
        with pytest.raises(ValueError):
            addresses({ip})
    for invalid in ("0.0.0.0","127.0.0.1","224.1.1.1","255.255.255.255","*"):
        with pytest.raises(ValueError):
            registry.validate(invalid)
