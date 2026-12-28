"""Dashboard entry point. No local ingestion, disk cache or database."""
import os
import re
import ssl
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response


def origin(value, local=False):
    u = urlsplit(value)
    if not u.hostname or u.username or u.password or u.path not in ("", "/") or u.query or u.fragment:
        raise ValueError("Expected a single origin with no path or credentials")
    if u.scheme != "https" and not (local and u.scheme == "http" and u.hostname in {"localhost", "127.0.0.1"}):
        raise ValueError("Use HTTPS outside loopback")
    return value.rstrip("/")


CENTRAL = origin(os.getenv("RAG_CENTRAL_ORIGIN", "https://10.162.44.65:8443"))
PUBLIC = os.getenv("RAG_DASHBOARD_ORIGIN")
if PUBLIC:
    PUBLIC = origin(PUBLIC)
TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
TLS.load_verify_locations(cadata=Path(os.getenv("RAG_CA_FILE", Path(__file__).with_name("dashboard.crt"))).read_bytes())
app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)


@app.api_route("/{path:path}", methods=["GET", "HEAD", "POST", "DELETE"])
async def gateway(path: str, request: Request):
    headers = request.headers
    host = headers.get("host", "")
    if PUBLIC:
        if host != urlsplit(PUBLIC).netloc:
            return Response(status_code=403)
        expected = PUBLIC
    elif re.fullmatch(r"(localhost|127\.0\.0\.1)(:\d{1,5})?", host):
        expected = "http://" + host
    else:
        return Response(status_code=403)
    if headers.get("origin", expected) != expected or headers.get("sec-fetch-site") == "cross-site" and request.method not in ("GET", "HEAD"):
        return Response(status_code=403)
    if path in ("", "ui"):
        return RedirectResponse("/ui/")
    if not re.fullmatch(r"(ui/([a-zA-Z0-9_-]+\.(html|css|js))?|access/[a-z]+|chat/[a-z]+|documents(/(upload|[a-zA-Z0-9_-]+))?|health)", path):
        return Response(status_code=404)
    forwarded = {"accept-encoding":"identity"}
    if "rag_session" in request.cookies:
        token = request.cookies["rag_session"]
        if re.fullmatch(r"[A-Za-z0-9_-]+", token):
            forwarded["cookie"] = "rag_session=" + token
    body = None
    if request.method == "POST":
        size = headers.get("content-length", "")
        limit = 52445184 if path == "documents/upload" else 65536
        if not size.isdigit() or len(size)>9 or int(size)>limit or "transfer-encoding" in headers:
            return JSONResponse({"detail":"Missing or oversized upload length."}, 413)
        forwarded.update({"content-length":size, "content-type":headers.get("content-type",""), "origin":CENTRAL})
        if int(size):
            body = request.stream()
    try:
        # Per-request client keeps upstream session cookies isolated across browsers.
        async with httpx.AsyncClient(verify=TLS, trust_env=False, timeout=httpx.Timeout(600, connect=5)) as client:
            result = await client.request(request.method, CENTRAL+"/"+path,
                params=request.query_params.multi_items(), headers=forwarded, content=body)
    except httpx.HTTPError:
        return JSONResponse({"detail":"Central laptop unavailable. No local fallback. Refresh the library before retrying an interrupted upload."}, 503)
    out = {"cache-control":"no-store","x-content-type-options":"nosniff","x-frame-options":"DENY"}
    if "content-type" in result.headers:
        out["content-type"] = result.headers["content-type"]
    if path in ("access/login","access/logout") and "set-cookie" in result.headers:
        cookie = result.headers["set-cookie"]
        if not PUBLIC:
            cookie = re.sub(r";\s*secure(?=;|$)", "", cookie, flags=re.I)
        out["set-cookie"] = cookie
    return Response(result.content, status_code=result.status_code, headers=out)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8080, proxy_headers=False, access_log=False)
