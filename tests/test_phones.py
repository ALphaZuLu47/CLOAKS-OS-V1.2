"""Phones: pairing, the phone-only server, task sync, and Web Push notifications.

Push messages are checked end to end: the test plays the phone, decrypts what CLOAK
sent to the (fake) push service with the phone's own keys, and reads the message.
"""
import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import as_user
from cloak.modules.phones import create_companion_app


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


@pytest.fixture
def phone_client(client, owner):
    return TestClient(create_companion_app(client.app.state.core), client=("127.0.0.1", 50001))


def pair(client, phone_client, headers=None):
    code = client.post("/api/v1/phones/pair", headers=headers).json()
    r = phone_client.post("/api/v1/companion/pair", json={"secret": code["secret"], "name": "iPhone", "platform": "ios"})
    assert r.status_code == 200, r.text
    return r.json(), {"Authorization": "Bearer " + r.json()["token"]}


class PhoneKeys:
    """What a browser's PushManager holds for one subscription."""

    def __init__(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        import os
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)
        self.p256dh = self.key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)

    def sub(self, endpoint):
        return {"endpoint": endpoint, "keys": {"p256dh": b64u(self.p256dh), "auth": b64u(self.auth)}}

    def read(self, body: bytes) -> dict:
        import http_ece
        return json.loads(http_ece.decrypt(body, private_key=self.key, auth_secret=self.auth, version="aes128gcm"))


class PushService:
    def __init__(self, upstream, host="web.push.apple.com", status=201):
        self.got, self.status = [], status
        upstream.on(host, self)

    def __call__(self, req: httpx.Request):
        self.got.append(req)
        return httpx.Response(self.status)


def test_pairing_and_phone_only_server(client, owner, phone_client):
    code = client.post("/api/v1/phones/pair").json()
    assert code["expires_in"] == 600 and "<svg" in code["qr_svg"]
    assert code["access"]["away"] is False          # no tunnel set up yet
    r = phone_client.post("/api/v1/companion/pair", json={"secret": code["secret"], "name": "Alex's iPhone"})
    tok = {"Authorization": "Bearer " + r.json()["token"]}
    assert r.json()["user"]["name"] == "Alex"
    # single use
    assert phone_client.post("/api/v1/companion/pair", json={"secret": code["secret"]}).status_code == 401
    me = phone_client.get("/api/v1/companion/me", headers=tok).json()
    assert me["phone"]["name"] == "Alex's iPhone" and len(me["vapid_public_key"]) > 80
    assert "home:locks" not in me["scopes"] and "system:admin" not in me["scopes"]
    # only phone-safe routes exist on the phone server
    assert phone_client.get("/api/v1/system/settings", headers=tok).status_code == 404
    assert phone_client.get("/api/v1/users", headers=tok).status_code == 404
    # a normal (screen) token can't use the phone server
    assert phone_client.get("/api/v1/tasks", headers=client.headers).status_code == 401
    assert phone_client.get("/api/v1/tasks").status_code == 401
    assert phone_client.get("/app/").status_code == 200 and "CLOAK" in phone_client.get("/app/").text
    assert phone_client.get("/app/sw.js").headers["service-worker-allowed"] == "/app/"
    # listed on the screen, removable, and removal signs the phone out
    phones = client.get("/api/v1/phones").json()["phones"]
    assert phones[0]["name"] == "Alex's iPhone"
    assert client.delete(f"/api/v1/phones/{phones[0]['id']}").status_code == 204
    assert phone_client.get("/api/v1/tasks", headers=tok).status_code == 401


def test_pairing_rate_limit(client, owner, phone_client):
    for _ in range(10):
        phone_client.post("/api/v1/companion/pair", json={"secret": "wrong-code-xxxx"}, headers={"CF-Connecting-IP": "203.0.113.9"})
    r = phone_client.post("/api/v1/companion/pair", json={"secret": "wrong-code-xxxx"}, headers={"CF-Connecting-IP": "203.0.113.9"})
    assert r.status_code == 429


def test_tasks_from_phone(client, owner, phone_client):
    _, tok = pair(client, phone_client)
    jo = client.post("/api/v1/users", json={"name": "Jo", "role": "adult", "pin": "5678"}).json()["id"]
    lists = phone_client.get("/api/v1/tasks/lists", headers=tok).json()
    assert [l["name"] for l in lists] == ["Home", "Shopping", "Errands"]
    garden = phone_client.post("/api/v1/tasks/lists", json={"name": "Garden"}, headers=tok).json()
    t = phone_client.post("/api/v1/tasks", json={"title": "Plant tulips", "list_id": garden["id"], "assigned_to": jo}, headers=tok).json()
    assert t["list_id"] == garden["id"] and t["assigned_to"] == jo and t["created_by"] == 1
    # the CLOAK screen sees it straight away
    assert any(x["title"] == "Plant tulips" for x in client.get("/api/v1/tasks").json())
    assert phone_client.patch(f"/api/v1/tasks/{t['id']}", json={"assigned_to": None}, headers=tok).json()["assigned_to"] is None
    assert phone_client.patch(f"/api/v1/tasks/{t['id']}", json={"assigned_to": 999}, headers=tok).status_code == 422
    done = phone_client.patch(f"/api/v1/tasks/{t['id']}", json={"done": True}, headers=tok).json()
    assert done["done"] and done["completed_by"] == 1
    assert phone_client.get(f"/api/v1/tasks?since={done['updated_at']}", headers=tok).json() == []
    # deleting a list moves its tasks rather than losing them
    phone_client.delete(f"/api/v1/tasks/lists/{garden['id']}", headers=tok)
    assert next(x for x in client.get("/api/v1/tasks").json() if x["id"] == t["id"])["list_id"] == lists[0]["id"]


def test_phone_cannot_unlock_or_administer(client, owner, phone_client):
    from cloak.home.model import DeviceInfo, cap
    from test_home import EchoAdapter
    home = client.app.state.core.modules["home"]
    home.add_adapter(EchoAdapter(home))
    home.upsert(DeviceInfo("test", "front", "Front door", {"lock": cap("lock")}))
    home.update_state("test:front", {"lock": "locked"})
    _, tok = pair(client, phone_client)
    r = phone_client.post("/api/v1/home/devices/test:front/set", json={"changes": {"lock": "unlocked"}, "pin": "1234"}, headers=tok)
    assert r.status_code == 403
    assert phone_client.post("/api/v1/home/devices/test:front/set", json={"changes": {"lock": "locked"}}, headers=tok).status_code == 200
    assert phone_client.post("/api/v1/home/pair/zigbee", json={}, headers=tok).status_code == 403
    assert phone_client.post("/api/v1/phones/pair", headers=tok).status_code == 404


def test_push_notifications_end_to_end(client, owner, phone_client, upstream):
    core = client.app.state.core
    ph = core.modules["phones"]
    service = PushService(upstream)
    keys = PhoneKeys()
    _, tok = pair(client, phone_client)
    assert phone_client.post("/api/v1/companion/push", json=keys.sub("https://web.push.apple.com/send/abc"), headers=tok).json() == {"ok": True}

    # Jo finishes a task Alex made: Alex's phone hears about it
    jo_h = as_user(client, "Jo", "adult")
    t = client.post("/api/v1/tasks", json={"title": "Buy milk"}).json()
    client.patch(f"/api/v1/tasks/{t['id']}", json={"done": True}, headers=jo_h)
    client.portal.call(ph.route, "pim.task.completed", {"id": t["id"], "title": "Buy milk", "by": 2, "created_by": 1, "assigned_to": None})
    req = service.got[-1]
    assert req.headers["content-encoding"] == "aes128gcm" and req.headers["ttl"] == "86400"
    assert req.headers["authorization"].startswith("vapid t=") and ",k=" in req.headers["authorization"].replace(" ", "")
    msg = keys.read(req.content)
    assert msg["title"] == "✓ Jo finished a task" and msg["body"] == "Buy milk" and msg["url"] == "/app/#tasks"

    # finishing your own task doesn't notify you
    n = len(service.got)
    client.portal.call(ph.route, "pim.task.completed", {"id": 9, "title": "x", "by": 1, "created_by": 1, "assigned_to": None})
    assert len(service.got) == n
    # a task given to you does
    client.portal.call(ph.route, "pim.task.assigned", {"id": 5, "title": "Walk the dog", "by": 2, "assigned_to": 1})
    assert keys.read(service.got[-1].content)["title"] == "New task from Jo"
    # anything CLOAK announces on its screen, e.g. a timer
    client.portal.call(ph.route, "notify.created", {"title": "Timer done: Bread", "priority": "high"})
    assert keys.read(service.got[-1].content)["title"] == "Timer done: Bread" and service.got[-1].headers["urgency"] == "high"
    # turning a kind off is respected
    phone_client.patch("/api/v1/companion/prefs", json={"cloak": False}, headers=tok)
    n = len(service.got)
    client.portal.call(ph.route, "notify.created", {"title": "Ignored"})
    assert len(service.got) == n
    assert phone_client.post("/api/v1/companion/test-push", headers=tok).json() == {"sent": 0}   # "cloak" kind is off
    phone_client.patch("/api/v1/companion/prefs", json={"cloak": True}, headers=tok)
    assert phone_client.post("/api/v1/companion/test-push", headers=tok).json() == {"sent": 1}

    # the phone uninstalled the app: the push service answers 410 and CLOAK forgets that subscription
    service.status = 410
    client.portal.call(ph.route, "notify.created", {"title": "x"})
    assert core.storage.query("SELECT * FROM push_subs") == []


def test_push_rejects_bad_subscriptions(client, owner, phone_client):
    _, tok = pair(client, phone_client)
    keys = PhoneKeys()
    bad = keys.sub("http://insecure.example.com/x")
    assert phone_client.post("/api/v1/companion/push", json=bad, headers=tok).status_code == 422
    short = keys.sub("https://web.push.apple.com/x")
    short["keys"]["auth"] = "AAAA"
    assert phone_client.post("/api/v1/companion/push", json=short, headers=tok).status_code == 422


def test_public_url_setting(client, owner):
    assert client.put("/api/v1/system/settings/phones.public_url", json={"value": "http://cloak.example.com"}).status_code == 422
    assert client.put("/api/v1/system/settings/phones.public_url", json={"value": "https://cloak.example.com/"}).status_code == 200
    code = client.post("/api/v1/phones/pair").json()
    assert code["link"].startswith("https://cloak.example.com/app/#pair=") and code["access"]["away"]
    link = client.get("/api/v1/phones/app-link").json()
    assert link["url"] == "https://cloak.example.com/app/" and "<svg" in link["qr_svg"]
    kid = as_user(client, "Sam", "child")
    assert client.put("/api/v1/system/settings/phones.public_url", json={"value": ""}, headers=kid).status_code == 403
