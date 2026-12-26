"""AI-built extensions: static checks, owner approval, install, update, rollback."""
import json

import httpx
import pytest

from cloak.extensions import check_extension
from conftest import as_user, json_body

WIDGET_QML = """import QtQuick
Item {
    property var theme
    property var api
    property string target: ""
    Component.onCompleted: api.get("/ext/holiday-countdown/target", function(ok, d) { if (ok) target = d.date })
    Text { text: target ? "Holiday: " + target : "No date set"; color: theme.textPrimary
           font.family: theme.fontFamily; font.pixelSize: theme.sizeTitle }
}
"""


def backend(greeting="days to go"):
    return f'''from datetime import date
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class Target(BaseModel):
    date: str


@router.get("/target")
def get_target():
    d = kv.get("date")
    if not d:
        return {{"date": None, "days": None, "label": "{greeting}"}}
    return {{"date": d, "days": (date.fromisoformat(d) - date.today()).days, "label": "{greeting}"}}


@router.put("/target")
def set_target(t: Target):
    date.fromisoformat(t.date)
    kv.set("date", t.date)
    return {{"date": t.date}}
'''


def files(version="1.0.0", greeting="days to go", extra=None):
    f = {
        "manifest.json": json.dumps({"id": "holiday-countdown", "name": "Holiday countdown", "version": version,
                                     "description": "Counts down to the next family holiday.",
                                     "widgets": [{"id": "countdown", "title": "Holiday", "file": "Countdown.qml"}],
                                     "backend": "backend.py"}),
        "Countdown.qml": WIDGET_QML,
        "backend.py": backend(greeting),
    }
    f.update(extra or {})
    return f


# ---- static checks -----------------------------------------------------------
def test_good_extension_passes():
    manifest, res = check_extension(files())
    assert res.ok, res.problems
    assert "backend imported cleanly in a separate process" in res.notes


@pytest.mark.parametrize("bad_backend,expect", [
    ("import os\nfrom fastapi import APIRouter\nrouter = APIRouter()\n", "import of 'os'"),
    ("import subprocess\nfrom fastapi import APIRouter\nrouter = APIRouter()\n", "import of 'subprocess'"),
    ("from fastapi import APIRouter\nrouter = APIRouter()\nx = open('/etc/shadow')\n", "'open' is not allowed"),
    ("from fastapi import APIRouter\nrouter = APIRouter()\ny = ().__class__.__bases__\n", "'__class__'"),
    ("from fastapi import APIRouter\nrouter = APIRouter()\neval('1')\n", "'eval'"),
    ("from fastapi import APIRouter\nr = APIRouter()\n", "must define `router"),
    ("from fastapi import APIRouter\nrouter = APIRouter(\n", "syntax error"),
    ("from fastapi import APIRouter\nrouter = APIRouter()\nraise RuntimeError('boom')\n", "failed to load"),
])
def test_bad_backends_rejected(bad_backend, expect):
    _, res = check_extension(files(extra={"backend.py": bad_backend}))
    assert not res.ok and any(expect in p for p in res.problems), res.problems


@pytest.mark.parametrize("qml,expect", [
    (WIDGET_QML.replace("import QtQuick", "import QtQuick\nimport Qt.labs.platform"), "import of 'Qt.labs.platform'"),
    (WIDGET_QML.replace("api.get(", "var x = new XMLHttpRequest(); api.get("), "XMLHttpRequest"),
    (WIDGET_QML.replace('"No date set"', '"file:///etc/passwd"'), "file:"),
    (WIDGET_QML.replace("property var api\n", ""), "must declare"),
    (WIDGET_QML.replace("import QtQuick", 'import "../../client"'), "not allowed"),
])
def test_bad_qml_rejected(qml, expect):
    _, res = check_extension(files(extra={"Countdown.qml": qml}))
    assert not res.ok and any(expect in p for p in res.problems), res.problems


def test_bad_file_names_rejected():
    _, res = check_extension(files(extra={"../escape.py": "x"}))
    assert any("not allowed" in p for p in res.problems)


# ---- full flow ---------------------------------------------------------------
def _ai_returns(upstream, *submissions):
    """Fake Claude: each call returns the next set of files via submit_extension."""
    it = iter(submissions)

    def handler(req):
        body = json_body(req)
        assert body["tools"][0]["name"] == "submit_extension" and body["max_tokens"] == 16000
        return httpx.Response(200, json={"content": [{"type": "tool_use", "id": "t1", "name": "submit_extension",
                                                      "input": {"summary": "A countdown widget.", "files": next(it)}}]})
    upstream.on("api.anthropic.com", handler)


def _setup(client):
    client.put("/api/v1/assistant/key", json={"api_key": "sk-ant-test-key-0000"})
    client.put("/api/v1/system/settings/assistant.provider", json={"value": "anthropic"})


def test_build_needs_developer_mode_and_owner(client, owner, upstream):
    _setup(client)
    r = client.post("/api/v1/developer/proposals", json={"request": "a holiday countdown"})
    assert r.status_code == 409 and "turned off" in r.json()["detail"]
    adult = as_user(client, "Jo", "adult")
    assert client.put("/api/v1/system/settings/developer.ai_changes", json={"value": True}, headers=adult).status_code == 403
    assert client.post("/api/v1/developer/proposals", json={"request": "a holiday countdown"}, headers=adult).status_code == 403


def test_propose_review_install_update_rollback(client, owner, upstream):
    _setup(client)
    client.put("/api/v1/system/settings/developer.ai_changes", json={"value": True})
    _ai_returns(upstream, files("1.0.0"), files("1.1.0", greeting="sleeps left"))

    # 1. The AI writes it; nothing is installed yet.
    p = client.post("/api/v1/developer/proposals", json={"request": "count down to our holiday"}).json()
    assert p["ok"] and p["summary"] == "A countdown widget." and p["source"] == "cloud"
    assert client.get("/api/v1/ext/holiday-countdown/target").status_code == 404
    full = client.get(f"/api/v1/developer/proposals/{p['id']}").json()
    assert set(full["files"]) == {"manifest.json", "Countdown.qml", "backend.py"}

    # 2. Installing needs the owner's PIN.
    assert client.post(f"/api/v1/developer/proposals/{p['id']}/install", json={"pin": "0000"}).status_code == 403
    r = client.post(f"/api/v1/developer/proposals/{p['id']}/install", json={"pin": "1234"})
    assert r.json() == {"id": "holiday-countdown", "version": "1.0.0", "previous": None}

    # 3. It's live straight away: backend mounted, signed-in only, storage works.
    token = client.headers.pop("Authorization")
    assert client.get("/api/v1/ext/holiday-countdown/target").status_code == 401
    client.headers["Authorization"] = token
    assert client.put("/api/v1/ext/holiday-countdown/target", json={"date": "2027-07-01"}).status_code == 200
    assert client.get("/api/v1/ext/holiday-countdown/target").json()["label"] == "days to go"
    ext = client.get("/api/v1/developer/extensions").json()[0]
    assert ext["widgets"][0]["type"] == "ext:holiday-countdown:countdown" and ext["widgets"][0]["qml_url"].startswith("file://")
    layout = client.get("/api/v1/system/settings").json()["dashboard.layout"] + [{"type": "ext:holiday-countdown:countdown", "size": "m"}]
    assert client.put("/api/v1/system/settings/dashboard.layout", json={"value": layout}).status_code == 200

    # 4. Update: a second request produces 1.1.0, hot-swapped with no restart; data kept.
    p2 = client.post("/api/v1/developer/proposals", json={"request": "say sleeps left", "extension_id": "holiday-countdown"}).json()
    assert p2["replaces"] == "1.0.0"
    client.post(f"/api/v1/developer/proposals/{p2['id']}/install", json={"pin": "1234"})
    got = client.get("/api/v1/ext/holiday-countdown/target").json()
    assert got == {**got, "label": "sleeps left", "date": "2027-07-01"}

    # 5. Roll back to 1.0.0 instantly.
    client.post("/api/v1/developer/extensions/holiday-countdown/rollback", json={"pin": "1234"})
    assert client.get("/api/v1/ext/holiday-countdown/target").json()["label"] == "days to go"

    # 6. Turning it off takes it offline; removing needs the PIN.
    client.post("/api/v1/developer/extensions/holiday-countdown/disable")
    assert client.get("/api/v1/ext/holiday-countdown/target").status_code == 404
    assert client.post("/api/v1/developer/extensions/holiday-countdown/remove", json={"pin": "9"}).status_code == 403
    assert client.post("/api/v1/developer/extensions/holiday-countdown/remove", json={"pin": "1234"}).status_code == 200
    assert client.get("/api/v1/developer/extensions").json() == []


def test_ai_gets_one_chance_to_fix_failed_checks(client, owner, upstream):
    _setup(client)
    client.put("/api/v1/system/settings/developer.ai_changes", json={"value": True})
    bad = files(extra={"backend.py": "import os\n" + backend()})
    _ai_returns(upstream, bad, files())
    p = client.post("/api/v1/developer/proposals", json={"request": "count down to our holiday"}).json()
    assert p["ok"]
    retry = json_body(upstream.calls[-1])["messages"][-1]["content"][0]
    assert retry["type"] == "tool_result" and "import of 'os'" in retry["content"]
    assert len(client.get("/api/v1/developer/proposals").json()) == 1


def test_failed_proposal_cannot_be_installed(client, owner, upstream):
    _setup(client)
    client.put("/api/v1/system/settings/developer.ai_changes", json={"value": True})
    bad = files(extra={"backend.py": "import os\n" + backend()})
    _ai_returns(upstream, bad, bad)
    p = client.post("/api/v1/developer/proposals", json={"request": "count down to our holiday"}).json()
    assert not p["ok"]
    r = client.post(f"/api/v1/developer/proposals/{p['id']}/install", json={"pin": "1234"})
    assert r.status_code == 409 and "fails CLOAK's checks" in r.json()["detail"]


def test_ask_the_assistant_to_build_it(client, owner, upstream):
    _setup(client)
    client.put("/api/v1/system/settings/developer.ai_changes", json={"value": True})
    submit = {"content": [{"type": "tool_use", "id": "t1", "name": "submit_extension",
                           "input": {"summary": "Countdown.", "files": files()}}]}
    chat = iter([
        {"content": [{"type": "tool_use", "id": "a1", "name": "build_extension",
                      "input": {"request": "a widget counting down to our summer holiday"}}]},
        submit,
        {"content": [{"type": "text", "text": "I've written it. Review and install it in Settings › Developer."}]},
    ])
    upstream.on("api.anthropic.com", lambda req: httpx.Response(200, json=next(chat)))
    r = client.post("/api/v1/assistant/message", json={"text": "can you add a holiday countdown to my home screen"}).json()
    assert r["actions"][0]["tool"] == "build_extension" and r["actions"][0]["result"]["passed_checks"]
    assert client.get("/api/v1/developer/extensions").json() == []        # still not installed


def test_crashing_extension_disabled_on_next_start(make_client, upstream, tmp_path):
    with make_client() as c:
        tok = c.post("/api/v1/auth/setup", json={"name": "A", "pin": "1234"}).json()["token"]
        c.headers["Authorization"] = f"Bearer {tok}"
        _setup(c)
        c.put("/api/v1/system/settings/developer.ai_changes", json={"value": True})
        _ai_returns(upstream, files())
        p = c.post("/api/v1/developer/proposals", json={"request": "count down to our holiday"}).json()
        c.post(f"/api/v1/developer/proposals/{p['id']}/install", json={"pin": "1234"})
    # Simulate cloakd dying while loading this extension's backend.
    (tmp_path / "data" / "extensions" / "loading.json").write_text('["holiday-countdown"]')
    with make_client() as c:
        c.headers["Authorization"] = f"Bearer {tok}"
        assert c.get("/api/v1/developer/extensions").json()[0]["enabled"] is False
        assert "turned off" in c.get("/api/v1/notifications").json()[0]["title"]
        assert c.get("/api/v1/ext/holiday-countdown/target").status_code == 404
