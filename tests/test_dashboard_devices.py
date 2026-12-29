from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app import access
from app.routes import devices
from deployment import device_access as registry
from tests.test_device_manager import manager, IP, FLAGS


@pytest.fixture
def panel(manager, monkeypatch):
    api = FastAPI()
    api.include_router(access.router)
    api.include_router(devices.router)
    monkeypatch.setattr(devices.hotspot_firewall, "sync", lambda ips: None)
    with access.database() as db:
        for role in access.ROLES:
            db.execute("INSERT INTO users VALUES(?,?,?,?)", (role, role, b"x", access.digest("demo",b"x")))
    return TestClient(api, headers={"Origin":"http://testserver"})


URL = "/access/devices"


def login(panel, role):
    assert panel.post("/access/login", json=dict(role=role,name=role,password="demo")).is_success


@pytest.mark.parametrize("role", [None, "Employee", "Student/Researcher"])
def test_only_admin(panel,role):
    if role:
        login(panel,role)
    for response in [panel.get(URL), panel.post(URL,json=dict(version=1,action="sync"))]:
        assert response.status_code == (403 if role else 401)


def test_admin_lifecycle(panel,monkeypatch):
    login(panel,"Admin")
    def change(action,**args):
        v = panel.get(URL).json()["version"]
        return panel.post(URL,json=dict(version=v,action=action,ip=IP,**args))
    assert panel.post(URL,json=dict(version=1,action="sync"),headers={"Origin":"https://other.invalid"}).status_code==403
    added=change("add",label="Example",flags=FLAGS)
    assert added.headers["cache-control"]=="no-store"
    assert len(added.json()["credentials"])==3
    assert "credentials" not in panel.get(URL).json()
    assert change("create",name="demoUser",role="Employee").is_success
    assert change("reset",name="demoUser").is_success
    assert change("remove",name="demoUser").is_success
    assert change("permissions",changes={IP:dict(FLAGS, Dashboard=False)}).is_success
    assert change("delete").is_success
    assert change("sync").json()["firewall"]=="synced"
    def failed(ips):
        raise OSError()
    monkeypatch.setattr(devices.hotspot_firewall, "sync",failed)
    assert change("sync").json()["firewall"]=="pending"


def test_email_independent_of_ip_firewall(panel,monkeypatch):
    login(panel, "Admin")
    monkeypatch.setattr(devices.hotspot_firewall, "sync",lambda ips: pytest.fail("unexpected Windows rule"))
    email="test@example.org"
    result=panel.post(URL,json=dict(action="add",version=1,ip=email,label="Person",flags=FLAGS))
    assert result.is_success
    assert email not in registry.active(registry.snapshot()[1])
    assert len(result.json()["credentials"])==3
