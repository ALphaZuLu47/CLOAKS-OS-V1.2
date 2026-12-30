"""/api/v1/auth and /api/v1/users: first-run setup, sign-in, household users."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..common.auth import AuthError, Principal
from ..core import Core, get_core, is_local_request, principal, require

router = APIRouter(tags=["identity"])


class SetupIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    pin: str


class LoginIn(BaseModel):
    user_id: int
    pin: str


class UserIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    role: str = "adult"
    pin: str


def _auth_error(e: AuthError) -> HTTPException:
    return HTTPException(e.status, str(e))


@router.get("/auth/status")
def status(core: Core = Depends(get_core)):
    """Public: tells the shell whether first-run setup is needed and who can sign in."""
    has = core.identity.has_users()
    return {
        "needs_setup": not has,
        "users": [{"id": u["id"], "name": u["name"]} for u in core.identity.list_users()],
    }


@router.post("/auth/setup")
def setup(body: SetupIn, request: Request, core: Core = Depends(get_core)):
    """Create the first owner. Only allowed once, and only from the device itself."""
    if not is_local_request(request):
        raise HTTPException(403, "Setup can only be done on the CLOAK device")
    if core.identity.has_users():
        raise HTTPException(409, "Setup is already complete")
    try:
        uid = core.identity.create_user(body.name, "owner", body.pin)
    except AuthError as e:
        raise _auth_error(e) from e
    core.bus.publish("identity.setup.complete", {"user_id": uid})
    return {"user_id": uid, "token": core.identity.issue_token(uid, "shell")}


@router.post("/auth/login")
def login(body: LoginIn, core: Core = Depends(get_core)):
    try:
        core.identity.verify_pin(body.user_id, body.pin)
        token = core.identity.issue_token(body.user_id, "shell")
    except AuthError as e:
        raise _auth_error(e) from e
    return {"token": token}


@router.get("/auth/me")
def me(p: Principal = Depends(principal)):
    return {"id": p.user_id, "name": p.name, "role": p.role, "scopes": sorted(p.scopes)}


@router.post("/auth/logout")
def logout(request: Request, p: Principal = Depends(principal), core: Core = Depends(get_core)):
    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    core.identity.revoke(token)
    if p.label == "shell":
        core.modules["live"].sign_out()         # the 3D view belongs to whoever is signed in on the screen
    return {"ok": True}


@router.get("/users")
def list_users(p: Principal = Depends(require("system:read")), core: Core = Depends(get_core)):
    return core.identity.list_users()


@router.post("/users", status_code=201)
def add_user(body: UserIn, p: Principal = Depends(require("users:admin")), core: Core = Depends(get_core)):
    try:
        uid = core.identity.create_user(body.name, body.role, body.pin)
    except AuthError as e:
        raise _auth_error(e) from e
    return {"id": uid}


@router.delete("/users/{user_id}")
def remove_user(user_id: int, p: Principal = Depends(require("users:admin")), core: Core = Depends(get_core)):
    try:
        core.identity.delete_user(user_id)
    except AuthError as e:
        raise _auth_error(e) from e
    return {"ok": True}
