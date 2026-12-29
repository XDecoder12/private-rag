"""Admin-only interface to the host's existing access registry."""
import subprocess
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app import access
from deployment import device_access as registry, hotspot_firewall


def require_admin(request: Request, response: Response):
    access.admin(request)
    response.headers["Cache-Control"] = "no-store"
    if request.method == "POST":
        if (request.headers.get("origin") != str(request.base_url).rstrip("/") or
                request.headers.get("content-type", "").split(";")[0].strip() != "application/json"):
            raise HTTPException(403, "Use the dashboard to change permissions.")


router = APIRouter(prefix="/access", dependencies=[Depends(require_admin)])


def local_only(request):
    if (not request.client or request.client.host != "127.0.0.1"
            or request.headers.getlist("host") != ["127.0.0.1:8000"]
            or getattr(request.state,"device_check",None) or getattr(request.state,"website_user",None)):
        raise HTTPException(403)
    with access.database() as db:
        if db.execute("SELECT 1 FROM device_sessions WHERE token=?",
                      (request.cookies.get("rag_session",""),)).fetchone():
            raise HTTPException(403)


class WebsiteGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=3,max_length=40)
    enabled: StrictBool
    networks: list[str] = Field(max_length=32)


@router.get("/website")
def website_list(request: Request):
    from deployment import website_access
    import json
    local_only(request)
    website_access.initialize()
    with access.database() as db:
        rows = db.execute("SELECT name,networks FROM website_grants")
        return {r["name"]:json.loads(r["networks"]) for r in rows}


@router.post("/website")
def website_save(request: Request, change: WebsiteGrant):
    from deployment import website_access
    local_only(request)
    website_access.initialize()
    try:
        website_access.configure(change.name,change.enabled,change.networks)
    except ValueError as exc:
        raise HTTPException(400,"Check the IP ranges and enable the account's role first.") from exc
    return {"ok": True}


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=1, le=2**63-1)
    action: Literal["add", "permissions", "create", "reset", "remove", "delete", "sync"]
    ip: str = Field(default="", max_length=254)
    label: str = Field(default="", max_length=32)
    name: str = Field(default="", max_length=40)
    role: str = Field(default="", max_length=32)
    flags: dict[str, StrictBool] = Field(default_factory=dict)
    changes: dict[str, dict[str, StrictBool]] = Field(default_factory=dict)


@router.get("/devices")
def devices():
    version, rows = registry.snapshot()
    return {"version": version, "devices": rows}


@router.post("/devices")
def update(change: Change):
    version, before = registry.snapshot()
    if version != change.version:
        raise HTTPException(409, "Device settings changed. Reload and try again.")
    secrets = {}
    if change.action != "sync":
        try:
            if change.action == "permissions":
                if not change.changes or not change.changes.keys() <= before.keys():
                    raise ValueError("Choose registered devices.")
                flags = change.changes
            else:
                registry.validate(change.ip)
                flags = change.flags
            secrets = registry.edit(version, change.action, change.ip, flags=flags,
                                    name=change.name, label=change.label, role=change.role)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
    after = registry.active(registry.snapshot()[1])
    status = "unchanged"
    if change.action == "sync" or registry.active(before) != after:
        try:
            hotspot_firewall.sync(after)
            status = "synced" if after == registry.active(registry.snapshot()[1]) else "pending"
        except (OSError, subprocess.SubprocessError, ValueError):
            status = "pending"
    return {"credentials": secrets, "firewall": status}
