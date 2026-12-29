"""Optional, loopback-only origin for an approved Cloudflare Access application."""
import asyncio
import os
import re
import sys
import time
from pathlib import Path

import httpx
from jose import jwt, JOSEError
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse


class IdentityGateway:
    def __init__(self, app, hostname, team, audience):
        if (not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", hostname)
                or not re.fullmatch(r"[a-z0-9-]+", team)
                or not audience.strip()):
            raise ValueError("Set the approved hostname, Access team and application audience.")
        self.app = app
        self.hostname = hostname
        self.issuer = f"https://{team}.cloudflareaccess.com"
        self.audience = audience
        self.keys = {}
        self.expires = 0
        self.refresh = asyncio.Lock()

    async def public_keys(self):
        async with self.refresh:
            if time.monotonic() >= self.expires:
                async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
                    response = await client.get(self.issuer + "/cdn-cgi/access/certs")
                    response.raise_for_status()
                    self.keys = {key["kid"]:key for key in response.json()["keys"]
                                 if key["kty"] == "RSA" and key.get("use", "sig") == "sig"}
                    self.expires = time.monotonic() + 300
            return self.keys

    async def verify(self, token):
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256":
            raise ValueError("Invalid token")
        key = (await self.public_keys())[header["kid"]]
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=self.audience,
                            issuer=self.issuer, options={"require_exp":True, "require_aud":True,
                                                       "require_iss":True, "require_sub":True})
        email = claims["email"]
        if not isinstance(email, str) or "@" not in email or len(email)>254:
            raise ValueError("User email required")
        return email.lower()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type":"websocket.close", "code":1008})
        headers = Headers(scope=scope)
        tokens = headers.getlist("cf-access-jwt-assertion")
        try:
            if (scope["client"][0] != "127.0.0.1" or headers.getlist("host") != [self.hostname]
                    or len(tokens) != 1 or len(tokens[0]) > 16384):
                raise ValueError("Invalid connection")
            email = await self.verify(tokens[0])
        except (JOSEError, httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            deny = PlainTextResponse("Access denied.", 403, headers={"Cache-Control":"no-store"})
            return await deny(scope, receive, send)
        state = dict(scope.get("state", {}), verified_email=email, verified_host=self.hostname)
        # The shared middleware checks the email registry before serving even /ui/.
        return await self.app(dict(scope, state=state, scheme="https"), receive, send)


if __name__ == "__main__":
    if os.environ.get("RAG_ENABLE_IDENTITY_GATEWAY") != "1":
        raise SystemExit("Identity gateway disabled.")
    import uvicorn
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"output/local-dashboard"))
    import shared
    origin = IdentityGateway(shared.app, os.environ["RAG_PUBLIC_HOST"],
                             os.environ["RAG_ACCESS_TEAM"], os.environ["RAG_ACCESS_AUD"])
    uvicorn.run(origin, host="127.0.0.1", port=8444, proxy_headers=False, access_log=False)
