import os
import stat

from conftest import as_user


def test_setup_creates_owner_once(client):
    assert client.get("/api/v1/auth/status").json() == {"needs_setup": True, "users": []}
    r = client.post("/api/v1/auth/setup", json={"name": "Alex", "pin": "1234"})
    assert r.status_code == 200
    assert client.post("/api/v1/auth/setup", json={"name": "Eve", "pin": "9999"}).status_code == 409
    assert client.get("/api/v1/auth/status").json()["needs_setup"] is False


def test_setup_refused_from_network(make_client):
    with make_client(local=False) as c:
        r = c.post("/api/v1/auth/setup", json={"name": "Mallory", "pin": "1234"})
        assert r.status_code == 403


def test_pin_rules(client):
    for bad in ("12", "abcd", "123456789"):
        assert client.post("/api/v1/auth/setup", json={"name": "A", "pin": bad}).status_code == 400


def test_endpoints_need_a_token(client, owner):
    assert client.get("/api/v1/tasks", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    client.headers.pop("Authorization")
    assert client.get("/api/v1/tasks").status_code == 401


def test_login_and_lockout(client, owner):
    uid = owner["user_id"]
    assert client.post("/api/v1/auth/login", json={"user_id": uid, "pin": "1234"}).status_code == 200
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"user_id": uid, "pin": "0000"}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"user_id": uid, "pin": "1234"})
    assert r.status_code == 429  # locked even with the right PIN


def test_roles_limit_what_users_can_do(client, owner):
    kid = as_user(client, "Sam", "child")
    assert client.post("/api/v1/tasks", json={"title": "Homework"}, headers=kid).status_code == 201
    assert client.post("/api/v1/users", json={"name": "X", "role": "adult", "pin": "1111"}, headers=kid).status_code == 403
    r = client.put("/api/v1/system/settings/locale.timezone", json={"value": "Europe/London"}, headers=kid)
    assert r.status_code == 403
    guest = as_user(client, "Visitor", "guest")
    assert client.get("/api/v1/tasks", headers=guest).status_code == 200
    assert client.post("/api/v1/tasks", json={"title": "x"}, headers=guest).status_code == 403


def test_last_owner_cannot_be_removed(client, owner):
    assert client.delete(f"/api/v1/users/{owner['user_id']}").status_code == 409


def test_logout_revokes_token(client, owner):
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_tokens_and_pins_not_stored_in_clear(client, owner, tmp_path):
    raw = (tmp_path / "data" / "cloak.db").read_bytes()
    token = client.headers["Authorization"].split()[1]
    assert token.encode() not in raw
    assert b"1234" not in raw


def test_vault_key_permissions_and_encryption(client, owner, tmp_path):
    key = tmp_path / "data" / "secrets" / "vault.key"
    assert stat.S_IMODE(os.stat(key).st_mode) == 0o600
    r = client.put("/api/v1/assistant/key", json={"api_key": "sk-ant-test-SECRET-value-123"})
    assert r.status_code == 200
    assert client.get("/api/v1/assistant/config").json()["has_key"] is True
    raw = b"".join(p.read_bytes() for p in (tmp_path / "data").glob("cloak.db*"))
    assert b"SECRET-value" not in raw
    assert "SECRET" not in client.get("/api/v1/assistant/config").text


def test_event_socket_requires_token_and_streams(client, owner):
    import pytest
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/v1/events?token=wrong") as ws:
            ws.receive_text()
    token = client.headers["Authorization"].split()[1]
    with client.websocket_connect(f"/api/v1/events?token={token}") as ws:
        client.post("/api/v1/tasks", json={"title": "Live"})
        import json
        msg = json.loads(ws.receive_text())
        assert msg["topic"] == "pim.task.created"
