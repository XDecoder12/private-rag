import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import contextmanager
from getpass import getpass

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from app.config import CENTRAL_HOST, DOCUMENT_DB_PATH

router = APIRouter(prefix="/access")
ROLES = ("Admin", "Employee", "Student/Researcher")
CORPORA = ("annual", "manuals", "research")

@contextmanager
def database():
    path = DOCUMENT_DB_PATH.parent / "access.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, role TEXT, salt BLOB, digest BLOB);
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, name TEXT, expires REAL);
            CREATE TABLE IF NOT EXISTS grants(name TEXT, doc TEXT, status TEXT, PRIMARY KEY(name,doc));
            CREATE TABLE IF NOT EXISTS catalog(doc TEXT PRIMARY KEY, corpus TEXT, shared INTEGER);
            """)
            yield db
    finally:
        db.close()

def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)

class Credentials(BaseModel):
    name: str
    password: str
    role: str

@router.post("/login")
def login(payload: Credentials, response: Response, request: Request):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        check_device(request, payload.name, payload.role, db)
        row = db.execute("SELECT * FROM users WHERE name=?", (payload.name,)).fetchone()
        if not row or not hmac.compare_digest(row["digest"], digest(payload.password,row["salt"])) or row["role"] != payload.role:
            raise HTTPException(401,"Check your username, password and role.")
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES(?,?,?)",(token,row["name"],time.time()+28800))
        if getattr(request.state, "device_check", None):
            db.execute("INSERT INTO device_sessions VALUES(?,?)", (token, device_key(request)))
        response.set_cookie("rag_session",token,httponly=True,samesite="strict",max_age=28800,secure=bool(LAN_USERS))
        return {"role":row["role"], "name":row["name"]}

LAN_USERS = {}

def device_key(request):
    # Only the separate verified identity gateway sets this ASGI state.
    return getattr(request.state, "verified_email", None) or request.client.host

def check_device(request, name, role, db):
    device_check = getattr(request.state, "device_check", None)
    if device_check:
        if not device_check(db, device_key(request), name, role):
            raise HTTPException(403, "This account or role is disabled for this device.")
        return
    if LAN_USERS and role != "Admin" and LAN_USERS.get(request.client.host, {}).get(name) != role:
        raise HTTPException(403, "Use the account and role assigned to this hotspot device.")

@router.get("/me")
def identity(request: Request):
    # Set only by the website gateway after validating its isolated session.
    if getattr(request.state, "website_user", None) is not None:
        return dict(request.state.website_user)
    with database() as db:
        row=db.execute("SELECT users.name,role FROM sessions JOIN users USING(name) WHERE token=? AND expires>?",(request.cookies.get("rag_session",""),time.time())).fetchone()
        if not row:
            raise HTTPException(401,"Sign in to continue.")
        if getattr(request.state, "device_check", None) and not db.execute(
            "SELECT 1 FROM device_sessions WHERE token=? AND ip=?",
            (request.cookies.get("rag_session",""), device_key(request))
        ).fetchone():
            raise HTTPException(401, "Sign in again on this device.")
        check_device(request, row["name"], row["role"], db)
    user=dict(row)
    user["can_upload"]=user["role"]=="Admin"
    if CENTRAL_HOST and user["role"] == "Admin":
        user["manage_devices"] = True
    return user

@router.post("/logout")
def logout(request: Request,response: Response):
    with database() as db:
        if getattr(request.state, "device_check", None):
            db.execute("DELETE FROM device_sessions WHERE token=?", (request.cookies.get("rag_session",""),))
        db.execute("DELETE FROM sessions WHERE token=?",(request.cookies.get("rag_session",""),))
    response.delete_cookie("rag_session")

def admin(request):
    if identity(request)["role"] != "Admin":
        raise HTTPException(403,"Administrator access required.")

def catalog(user, docs):
    with database() as db:
        settings={r["doc"]:r for r in db.execute("SELECT * FROM catalog")}
        grants={r["doc"]:r["status"] for r in db.execute("SELECT * FROM grants WHERE name=?",(user["name"],))}
    for d in docs:
        key=d["document_id"]
        setting=settings.get(key)
        filename=(d.get("filename") or "").lower()
        d["corpus"]=setting["corpus"] if setting else ("manuals" if "manual" in filename or "discipline" in filename else "annual")
        d["shared"]=bool(setting and setting["shared"])
        d["status_request"]=grants.get(key,"")
        d["allowed"]=user["role"]=="Admin" or d["shared"] or grants.get(key)=="approved"
    return docs

@router.post("/request")
def request_access(request:Request, doc:str):
    from app.scoped_chat import indexed_documents
    user=identity(request)
    if user["role"] not in ("Student/Researcher","Employee"):
        raise HTTPException(403,"Only viewers can request access.")
    if not any(d["document_id"] == doc for d in indexed_documents()["documents"]):
        raise HTTPException(404,"Document not found.")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM catalog WHERE doc=? AND shared=1",(doc,)).fetchone():
            raise HTTPException(409,"Already shared. Refresh your documents.")
        db.execute("INSERT INTO grants VALUES(?,?,'pending') ON CONFLICT(name,doc) DO UPDATE SET status='pending' WHERE status='rejected'",(user["name"],doc))

@router.get("/grants")
def my_grants(request:Request):
    user=identity(request)
    with database() as db:
        return dict(db.execute("SELECT doc,status FROM grants WHERE name=?",(user["name"],)))

@router.get("/requests")
def requests_list(request:Request):
    admin(request)
    with database() as db:
        return [dict(r) for r in db.execute("""SELECT g.name,g.doc,g.status,u.role
            FROM grants g JOIN users u ON u.name=g.name
            WHERE g.status='pending' ORDER BY g.rowid""")]

@router.post("/decision")
def decide(request:Request,name:str,doc:str,approve:bool):
    admin(request)
    with database() as db:
        if not db.execute("UPDATE grants SET status=? WHERE name=? AND doc=? AND status='pending'",("approved" if approve else "rejected",name,doc)).rowcount:
            raise HTTPException(409,"Request already handled. Refresh Requests.")

@router.post("/classify")
def classify(request:Request,doc:str,corpus:str,shared:bool=False):
    admin(request)
    if corpus not in CORPORA:
        raise HTTPException(422,"Unknown collection.")
    with database() as db:
        db.execute("INSERT OR REPLACE INTO catalog VALUES(?,?,?)",(doc,corpus,int(shared)))
        if shared:
            db.execute("DELETE FROM grants WHERE doc=? AND status='pending'",(doc,))

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="Create a local Private RAG account")
    parser.add_argument("username")
    parser.add_argument("role", choices=ROLES)
    args=parser.parse_args()
    password=getpass("New password (12 or more characters): ")
    if len(password)<12 or password!=getpass("Confirm password: "):
        parser.error("Passwords must match and contain at least 12 characters.")
    salt=secrets.token_bytes(16)
    with database() as db:
        db.execute("INSERT INTO users VALUES(?,?,?,?)",(args.username,args.role,salt,digest(password,salt)))

