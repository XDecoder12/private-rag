"""Device registry stored alongside the local dashboard's existing users."""
import ipaddress
import json
import re
import secrets
from pathlib import Path

from app import access

HOME = Path(__file__).resolve().parents[1] / "output/local-dashboard"
HOST = "10.162.44.65"
NETWORK = ipaddress.ip_network("10.162.44.0/24")
FIELDS = ("Dashboard", *access.ROLES)


def legacy_settings():
    path = HOME / "legacy-access.local.json"
    if not path.exists():
        return {"owner": None, "devices": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def validate(ip):
    if "@" in ip:
        if len(ip) > 254 or not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", ip):
            raise ValueError("Enter a valid lowercase email address.")
        return ip
    addr = ipaddress.IPv4Address(ip)
    if (addr.is_loopback or addr.is_multicast or addr.is_reserved or addr.is_link_local
            or addr in ipaddress.ip_network("0.0.0.0/8")
            or addr in (NETWORK.network_address, NETWORK.broadcast_address)
            or ip in (HOST, "10.162.44.20")):
        raise ValueError("Enter a device IPv4 address, excluding the host and gateway.")
    return ip


def is_hotspot(ip):
    return "@" not in ip and ipaddress.IPv4Address(ip) in NETWORK


def initialize():
    with access.database() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS devices(ip TEXT PRIMARY KEY, label TEXT, flags TEXT, legacy INTEGER);
        CREATE TABLE IF NOT EXISTS device_users(name TEXT PRIMARY KEY, ip TEXT);
        CREATE TABLE IF NOT EXISTS device_sessions(token TEXT PRIMARY KEY, ip TEXT);
        CREATE TABLE IF NOT EXISTS device_version(id INTEGER PRIMARY KEY, version INTEGER);
        """)
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM device_version").fetchone():
            return
        devices = legacy_settings()["devices"]
        old = json.loads((HOME / "device-access.json").read_text(encoding="utf-8")) if devices else {}
        for ip, label in devices.items():
            if not is_hotspot(validate(ip)):
                raise ValueError("Invalid legacy hotspot device.")
            flags = old[ip]
            if set(flags) != set(FIELDS) or any(type(v) is not bool for v in flags.values()):
                raise ValueError("Invalid existing access settings.")
            db.execute("INSERT INTO devices VALUES(?,?,?,1)", (ip, label, json.dumps(flags)))
            for prefix in ("employee", "student"):
                name = prefix + ip.split(".")[-1]
                db.execute("INSERT INTO device_users SELECT name, ? FROM users WHERE name=? AND role!='Admin'", (ip, name))
        db.execute("INSERT INTO device_version VALUES(1,1)")


def snapshot():
    with access.database() as db:
        db.execute("BEGIN")
        version = db.execute("SELECT version FROM device_version").fetchone()[0]
        rows = {r["ip"]: dict(label=r["label"], flags=json.loads(r["flags"]), accounts={}, legacy=r["legacy"])
                for r in db.execute("SELECT * FROM devices ORDER BY rowid")}
        for r in db.execute("SELECT ip,name,role FROM device_users JOIN users USING(name)"):
            rows[r["ip"]]["accounts"][r["name"]] = r["role"]
        return version, rows


def active(rows):
    return {ip for ip, row in rows.items() if is_hotspot(ip) and row["flags"]["Dashboard"]}


def authorized(db, ip, name=None, role=None):
    row = db.execute("SELECT * FROM devices WHERE ip=?", (ip,)).fetchone()
    if not row:
        return False
    flags = json.loads(row["flags"])
    if not flags["Dashboard"] or not any(flags[r] for r in access.ROLES):
        return False
    if name is None:
        return True
    binding = db.execute("SELECT ip FROM device_users WHERE name=?", (name,)).fetchone()
    if not flags.get(role, False):
        return False
    if binding:
        return binding["ip"] == ip
    if not row["legacy"] or role != "Admin":
        return False
    settings = legacy_settings()
    return ip in settings["devices"] and name == settings["owner"]


def edit(version, action, ip="", *, label="", flags=None, name="", role=""):
    """One transaction per confirmed operation. Return newly generated secrets once."""
    credentials = {}
    with access.database() as db:
        if not db.execute("UPDATE device_version SET version=version+1 WHERE version=?", (version,)).rowcount:
            raise ValueError("Settings changed in another window. Reload and retry.")

        def issue(username, kind, reset=False):
            if kind not in access.ROLES or not re.fullmatch(r"[a-zA-Z0-9_.-]{3,40}", username):
                raise ValueError("Use 3–40 letters, digits, underscores, dots or hyphens.")
            password, salt = secrets.token_urlsafe(18), secrets.token_bytes(16)
            hashed = access.digest(password, salt)
            if reset:
                db.execute("UPDATE users SET salt=?,digest=? WHERE name=?", (salt, hashed, username))
            else:
                if db.execute("SELECT 1 FROM users WHERE name=? COLLATE NOCASE", (username,)).fetchone():
                    raise ValueError(f"Username {username} already exists.")
                db.execute("INSERT INTO users VALUES(?,?,?,?)", (username, kind, salt, hashed))
                db.execute("INSERT INTO device_users VALUES(?,?)", (username, ip))
            credentials[username] = password

        def remove(username):
            for table in ("sessions", "grants", "device_users", "users"):
                db.execute(f"DELETE FROM {table} WHERE name=?", (username,))

        def checked(values):
            if set(values) != set(FIELDS) or any(type(v) is not bool for v in values.values()):
                raise ValueError("Invalid device permissions.")
            if values["Dashboard"] and not any(values[r] for r in access.ROLES):
                raise ValueError("Select a role or turn off Allow device.")
            return json.dumps(values)

        if action == "permissions":
            for addr, values in flags.items():
                previous = json.loads(db.execute("SELECT flags FROM devices WHERE ip=?", (addr,)).fetchone()[0])
                if previous == values:
                    continue
                db.execute("UPDATE devices SET flags=? WHERE ip=?", (checked(values), addr))
                for kind in access.ROLES:
                    if not values["Dashboard"] or not values[kind]:
                        db.execute("""DELETE FROM sessions WHERE token IN
                            (SELECT token FROM device_sessions WHERE ip=?) AND name IN
                            (SELECT name FROM users WHERE role=?)""", (addr, kind))
        elif action == "add":
            validate(ip)
            if not 1 <= len(label.strip()) <= 32:
                raise ValueError("Enter a device name of up to 32 characters.")
            if db.execute("SELECT 1 FROM devices WHERE ip=?", (ip,)).fetchone():
                raise ValueError("That IP already belongs to a device.")
            db.execute("INSERT INTO devices VALUES(?,?,?,0)", (ip, label.strip(), checked(flags)))
            suffix = ip.split(".")[-1] if is_hotspot(ip) else secrets.token_hex(4)
            for kind in access.ROLES:
                if flags[kind]:
                    issue(kind.split("/")[0].lower() + suffix, kind)
        else:
            device = db.execute("SELECT * FROM devices WHERE ip=?", (ip,)).fetchone()
            if not device:
                raise ValueError("Device no longer registered.")
            accounts = dict(db.execute("SELECT name,role FROM device_users JOIN users USING(name) WHERE ip=?", (ip,)))
            if action == "delete":
                db.execute("DELETE FROM sessions WHERE token IN (SELECT token FROM device_sessions WHERE ip=?)", (ip,))
                for username in accounts:
                    remove(username)
                db.execute("DELETE FROM devices WHERE ip=?", (ip,))
            elif action == "create":
                issue(name, role)
            elif action in ("reset", "remove") and name in accounts:
                db.execute("DELETE FROM sessions WHERE name=?", (name,))
                if action == "reset":
                    issue(name, accounts[name], True)
                else:
                    remove(name)
            else:
                raise ValueError("Choose an account assigned to this device.")
        db.execute("DELETE FROM device_sessions WHERE token NOT IN (SELECT token FROM sessions)")
    return credentials
