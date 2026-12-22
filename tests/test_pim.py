from datetime import date, datetime, timedelta


def test_tasks_crud_and_persistence(client, owner, make_client):
    r = client.post("/api/v1/tasks", json={"title": "Buy milk", "due_date": "2026-12-20"})
    assert r.status_code == 201
    tid = r.json()["id"]
    assert client.patch(f"/api/v1/tasks/{tid}", json={"done": True}).json()["done"] is True
    assert client.post("/api/v1/tasks", json={"title": "   "}).status_code == 422
    assert client.post("/api/v1/tasks", json={"title": "x", "due_date": "tomorrow"}).status_code == 422
    token = client.headers["Authorization"]
    # A fresh process on the same data directory sees the same tasks (survives reboot).
    with make_client() as c2:
        c2.headers["Authorization"] = token
        tasks = c2.get("/api/v1/tasks").json()
        assert [t["title"] for t in tasks] == ["Buy milk"]
    assert client.delete(f"/api/v1/tasks/{tid}").status_code == 200
    assert client.delete(f"/api/v1/tasks/{tid}").status_code == 404


def test_notes(client, owner):
    n = client.post("/api/v1/notes", json={"title": "Wi-Fi for guests", "body": "Ask Alex"}).json()
    client.post("/api/v1/notes", json={"title": "Pinned", "pinned": True})
    assert client.get("/api/v1/notes").json()[0]["title"] == "Pinned"
    assert client.patch(f"/api/v1/notes/{n['id']}", json={"body": "Changed"}).json()["body"] == "Changed"
    assert client.post("/api/v1/notes", json={}).status_code == 422


def test_events_overlap_query(client, owner):
    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    client.post("/api/v1/events", json={"title": "Dentist", "starts_at": f"{today}T09:30"})
    client.post("/api/v1/events", json={"title": "Holiday", "starts_at": tomorrow, "all_day": True})
    todays = client.get("/api/v1/events").json()
    assert [e["title"] for e in todays] == ["Dentist"]
    assert todays[0]["ends_at"] == f"{today}T10:30:00"
    r = client.get("/api/v1/events", params={"start": f"{tomorrow}T00:00", "end": f"{tomorrow}T23:59"})
    assert [e["title"] for e in r.json()] == ["Holiday"]
    bad = client.post("/api/v1/events", json={"title": "x", "starts_at": f"{today}T10:00", "ends_at": f"{today}T09:00"})
    assert bad.status_code == 422


def test_timers_fire_and_notify(client, owner):
    r = client.post("/api/v1/timers", json={"kind": "timer", "seconds": 60, "label": "Pasta"})
    assert r.status_code == 201
    core = client.app.state.core
    q = core.bus.subscribe("pim.*.fired")
    fired = core.modules["pim"].fire_due(datetime.now() + timedelta(seconds=61))
    assert [t["label"] for t in fired] == ["Pasta"]
    assert q.get_nowait().topic == "pim.timer.fired"
    assert client.get("/api/v1/timers").json() == []


def test_alarm_next_occurrence(client, owner):
    r = client.post("/api/v1/timers", json={"kind": "alarm", "at": "07:15"})
    fires = datetime.fromisoformat(r.json()["fires_at"])
    assert fires > datetime.now() and fires.strftime("%H:%M") == "07:15"
    assert client.post("/api/v1/timers", json={"kind": "alarm", "at": "25:00"}).status_code == 422
