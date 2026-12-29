"""Opt-in website grants and sessions in the central account database."""
import hashlib
import hmac
import ipaddress
import json
import secrets
import time

from app import access
from deployment.device_access import authorized

COOKIE = "__Host-rag_web"
MAX_AGE = 8 * 3600
IDLE = 30 * 60


def initialize():
    with access.database() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS website_grants(
            name TEXT PRIMARY KEY, role TEXT NOT NULL, device TEXT NOT NULL, networks TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS website_sessions(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, created INTEGER NOT NULL, seen INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS website_accounts ON website_sessions(name);
        CREATE TABLE IF NOT EXISTS website_attempts(bucket TEXT, stamp INTEGER);
        CREATE INDEX IF NOT EXISTS website_limits ON website_attempts(bucket,stamp);
        CREATE TRIGGER IF NOT EXISTS website_reset AFTER UPDATE ON users BEGIN
          DELETE FROM website_sessions WHERE name=OLD.name;
          DELETE FROM website_grants WHERE name=OLD.name AND OLD.role!=NEW.role;
        END;
        CREATE TRIGGER IF NOT EXISTS website_delete AFTER DELETE ON users BEGIN
          DELETE FROM website_grants WHERE name=OLD.name;
          DELETE FROM website_sessions WHERE name=OLD.name;
        END;
        CREATE TRIGGER IF NOT EXISTS website_unbind AFTER DELETE ON device_users BEGIN
          DELETE FROM website_grants WHERE name=OLD.name;
        END;
        CREATE TRIGGER IF NOT EXISTS website_flags AFTER UPDATE OF flags ON devices BEGIN
          DELETE FROM website_sessions WHERE name IN
            (SELECT name FROM website_grants WHERE device=OLD.ip);
        END;
        CREATE TRIGGER IF NOT EXISTS website_revoke AFTER DELETE ON website_grants BEGIN
          DELETE FROM website_sessions WHERE name=OLD.name;
        END;
        """)


def configure(name, enabled, networks):
    allowed = []
    for value in networks:
        if not value.strip() or "%" in value:
            raise ValueError
        allowed.append(str(ipaddress.ip_network(value.strip())))
    with access.database() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM website_grants WHERE name=?", (name,))
        if enabled:
            row = db.execute("SELECT role,ip FROM users JOIN device_users USING(name) WHERE name=?",
                             (name,)).fetchone()
            if not row or row["role"] not in access.ROLES or not authorized(db,row["ip"],name,row["role"]):
                raise ValueError
            db.execute("INSERT INTO website_grants VALUES(?,?,?,?)",
                       (name,row["role"],row["ip"],json.dumps(allowed)))


def role_for(db, name, ip):
    row = db.execute("""SELECT u.role,d.ip,g.networks FROM users u
        JOIN device_users d ON d.name=u.name
        JOIN website_grants g ON g.name=u.name AND g.role=u.role AND g.device=d.ip
        WHERE u.name=?""", (name,)).fetchone()
    if not row or row["role"] not in access.ROLES or not authorized(db,row["ip"],name,row["role"]):
        return None
    nets = json.loads(row["networks"])
    if nets and not any(ipaddress.ip_address(ip) in ipaddress.ip_network(n) for n in nets):
        return None
    return row["role"]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def limited(ip, name):
    # Serialize check and increment across processes. Count attempts even on failure.
    with access.database() as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        db.execute("DELETE FROM website_attempts WHERE stamp<=?", (now-300,))
        for bucket, limit, window in (("global",100,60), ("ip:"+ip,10,60),
                                      ("account:"+digest(name.casefold()),5,300)):
            count = db.execute("SELECT count(*) FROM website_attempts WHERE bucket=? AND stamp>?",
                               (bucket,now-window)).fetchone()[0]
            if count >= limit:
                return True
            db.execute("INSERT INTO website_attempts VALUES(?,?)", (bucket,now))
        return False


def authenticate(name, password, role, ip, previous):
    if role not in access.ROLES:
        return None
    with access.database() as db:
        row = db.execute("SELECT salt,digest FROM users WHERE name=?", (name,)).fetchone()
        candidate = access.digest(password, row["salt"] if row else bytes(16))
        if not row or not hmac.compare_digest(candidate,row["digest"]):
            return None
        # Recheck after the expensive password calculation in case of a concurrent reset.
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM users WHERE name=? AND digest=?", (name,candidate)).fetchone():
            return None
        if role_for(db,name,ip) != role:
            return None
        now = int(time.time())
        token = secrets.token_urlsafe(32)
        db.execute("DELETE FROM website_sessions WHERE id=? OR created<=? OR seen<=?",
                   (digest(previous),now-MAX_AGE,now-IDLE))
        db.execute("INSERT INTO website_sessions VALUES(?,?,?,?)", (digest(token),name,now,now))
        return token


def resolve(token, ip):
    if not token:
        return None
    with access.database() as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        sid = digest(token)
        row = db.execute("SELECT name FROM website_sessions WHERE id=? AND created>? AND seen>?",
                         (sid,now-MAX_AGE,now-IDLE)).fetchone()
        role = role_for(db,row["name"],ip) if row else None
        if not role:
            return None
        db.execute("UPDATE website_sessions SET seen=? WHERE id=?", (now,sid))
        return dict(name=row["name"],role=role,can_upload=role=="Admin")


def logout(token):
    with access.database() as db:
        db.execute("DELETE FROM website_sessions WHERE id=?", (digest(token),))
