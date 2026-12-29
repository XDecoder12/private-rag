import time
from unittest.mock import AsyncMock

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from jose import jwt

from deployment.identity_gateway import IdentityGateway

HOST = "rag.example.org"
EMAIL = "demo@example.org"


@pytest.fixture(scope="module")
def gateway():
    app = FastAPI()

    @app.get("/ui/")
    def dashboard(request: Request):
        return [request.state.verified_email, request.state.verified_host, request.url.scheme]

    key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
    guard = IdentityGateway(app, HOST, "example", "demo-app")
    guard.public_keys = AsyncMock(return_value={"local":key.public_key()})

    def headers(**changes):
        claims = dict(email=EMAIL,sub="local-test",iss=guard.issuer,aud=["demo-app"],exp=int(time.time())+300)
        claims.update(changes)
        return {"Cf-Access-Jwt-Assertion":jwt.encode(claims,key,algorithm="RS256",headers={"kid":"local"})}
    return guard,headers


def test_verified_email_only(gateway):
    guard,headers=gateway
    c=TestClient(guard,base_url="http://"+HOST,client=("127.0.0.1",1234))
    assert c.get("/ui/",headers=headers()).json()==[EMAIL,HOST,"https"]
    for h in [{},{"Cf-Access-Authenticated-User-Email":EMAIL},headers(iss="other"),
              headers(aud=["other"]),headers(exp=1),headers(email=None)]:
        assert c.get("/ui/",headers=h).status_code==403
    assert c.get("/ui/",headers=dict(headers(),host="other.example.org")).status_code==403
    remote=TestClient(guard,base_url="http://"+HOST,client=("192.0.2.1",1234))
    assert remote.get("/ui/",headers=headers()).status_code==403
