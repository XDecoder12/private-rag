"""Dedicated ngrok origin. Never forward ngrok to the local administrator server."""
import json
import os
import re
import sqlite3
import sys
from ipaddress import ip_address
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "app/web"
LOGIN = "/ui/login.html"
PUBLIC = {LOGIN, "/ui/style.css", "/ui/website-login.js"}
ATTRS = dict(secure=True, httponly=True, samesite="strict", path="/")


def deny(status):
    return JSONResponse({"detail": "Request denied."}, status)


def visitor(request, host):
    headers = request.headers
    if not request.client or request.client.host != "127.0.0.1" or headers.getlist("host") != [host]:
        raise ValueError
    for field in ("x-forwarded-for", "x-forwarded-proto"):
        if len(headers.getlist(field)) != 1:
            raise ValueError
    if headers["x-forwarded-proto"].split(",")[-1].strip() != "https":
        raise ValueError
    value = headers["x-forwarded-for"].split(",")[-1].strip()
    if "%" in value:
        raise ValueError
    addr = ip_address(value)
    return str(getattr(addr, "ipv4_mapped", None) or addr)


def create_app(host):
    from app import access, main
    from app.routes import chat, documents
    from deployment import website_access as auth
    if not re.fullmatch(r"[a-z0-9-]+(?:[.][a-z0-9-]+)+", host):
        raise ValueError("Set RAG_PUBLIC_HOST to the exact ngrok hostname")
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)

    @api.middleware("http")
    async def guard(request: Request, call_next):
        try:
            response = await authorize(request, call_next)
        except sqlite3.Error:
            response = deny(503)
        response.headers.update({"Cache-Control":"private, no-store", "X-Frame-Options":"DENY",
            "X-Content-Type-Options":"nosniff", "Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"default-src 'self'; object-src 'none'; base-uri 'none'; "
                "frame-ancestors 'none'; form-action 'self'; style-src 'self' 'unsafe-inline'"})
        return response

    async def authorize(request, call_next):
        try:
            ip = visitor(request,host)
        except ValueError:
            return deny(403)
        path = request.url.path
        method = request.method
        headers = request.headers
        token = request.cookies.get(auth.COOKIE, "")
        if method not in ("GET","HEAD"):
            if method not in ("POST","DELETE") or headers.getlist("origin") != ["https://"+host]:
                return deny(403)
            if headers.get("sec-fetch-site","same-origin") != "same-origin":
                return deny(403)
            sizes = headers.getlist("content-length")
            if "transfer-encoding" in headers or len(sizes)>1 or (method=="POST" and not sizes):
                return deny(411)
            limit = 8388608 if path=="/documents/upload" else 65536
            if sizes and (not re.fullmatch("[0-9]{1,9}",sizes[0]) or int(sizes[0])>limit):
                return deny(413)
        if method=="POST" and path=="/access/login":
            if headers.get("content-type","").split(";")[0].strip().lower()!="application/json":
                return deny(415)
            try:
                data = json.loads(await request.body())
                name,password = data["name"],data["password"]
                role = data.get("role")
                if not (isinstance(name,str) and isinstance(password,str) and
                        0<len(name)<=40 and 0<len(password)<=512):
                    raise ValueError
                (name+password).encode()
            except (ValueError, TypeError, KeyError, RecursionError):
                name=password=""
                role=None
            if await run_in_threadpool(auth.limited,ip,name):
                return deny(429)
            fresh = await run_in_threadpool(auth.authenticate,name,password,role,ip,token)
            if not fresh:
                return deny(401)
            result = JSONResponse({"ok":True})
            result.set_cookie(auth.COOKIE,fresh,max_age=auth.MAX_AGE,**ATTRS)
            return result
        if method in ("GET","HEAD") and path in PUBLIC:
            return await call_next(request)
        user = await run_in_threadpool(auth.resolve,token,ip)
        if not user:
            result = RedirectResponse(LOGIN,303) if path in ("/","/ui") or path.startswith("/ui/") else deny(401)
            if token:
                result.delete_cookie(auth.COOKIE,**ATTRS)
            return result
        if path=="/access/logout" and method=="POST":
            await run_in_threadpool(auth.logout,token)
            result = JSONResponse({"ok":True})
            result.delete_cookie(auth.COOKIE,**ATTRS)
            return result
        if (path=="/documents/upload" or method=="DELETE") and user["role"]!="Admin":
            return deny(403)
        request.state.website_user = user
        return await call_next(request)

    @api.get("/")
    @api.get("/ui")
    def root():
        return RedirectResponse("/ui/",303)

    @api.api_route(LOGIN,methods=["GET","HEAD"])
    def login_page():
        page = (UI/"login.html").read_text(encoding="utf-8")
        # If the script fails to load, never submit credentials in the URL.
        page = page.replace('<form id="login">','<form id="login" method="post" action="/access/login">')
        page = page.replace('<script src="install.js" defer></script>', '')
        page = page.replace('<select name="role">', '<select name="role" required><option value="" disabled selected>Select your role</option>')
        return HTMLResponse(page.split("<script>",1)[0] +
            '<script src="website-login.js" defer></script></body></html>')

    @api.get("/ui/")
    @api.get("/ui/index.html")
    def dashboard():
        page = (UI/"index.html").read_text(encoding="utf-8")
        for script in ("install.js","devices.js"):
            page = page.replace(f'<script src="{script}" defer></script>', "")
        return HTMLResponse(page)

    @api.api_route("/ui/{asset}",methods=["GET","HEAD"])
    def assets(asset: str):
        if asset=="website-login.js":
            return FileResponse(ROOT/"deployment/website-login.js", media_type="text/javascript")
        if asset not in {"style.css","workspace.js","roles.js"}:
            return deny(404)
        if asset=="workspace.js":
            from fastapi.responses import Response
            script = (UI/asset).read_text(encoding="utf-8")
            script = script.replace("if (!response.ok) {",
                'if (response.status === 401) location.replace("/ui/login.html");\n  if (!response.ok) {',1)
            return Response(script,media_type="text/javascript")
        return FileResponse(UI/asset)

    # Explicit list excludes local account management, firewall and legacy login routes.
    for route, endpoint in (("/access/me",access.identity),("/access/requests",access.requests_list),
                            ("/access/grants",access.my_grants),
                            ("/documents",documents.list_documents),("/health",main.health),
                            ("/chat/pipelines",chat.pipeline_choices)):
        api.get(route)(endpoint)
    for route, endpoint in (("/access/request",access.request_access),("/access/decision",access.decide),
                            ("/access/classify",access.classify),("/documents/upload",documents.upload_document),
                            ("/chat/ask",chat.ask_question),("/chat/retrieve",chat.retrieve_chunks)):
        api.post(route)(endpoint)
    api.delete("/documents/{document_id}")(documents.delete_document)
    return api


if __name__ == "__main__":
    sys.path.insert(0,str(ROOT/"output/local-dashboard"))
    import serve_local
    import uvicorn
    from deployment import website_access
    from app.config import CENTRAL_HOST
    if not CENTRAL_HOST:
        raise SystemExit("Central host configuration required")
    app = create_app(os.environ["RAG_PUBLIC_HOST"])
    website_access.initialize()
    uvicorn.run(app,host="127.0.0.1",port=8445,proxy_headers=False,access_log=False,limit_concurrency=16)
