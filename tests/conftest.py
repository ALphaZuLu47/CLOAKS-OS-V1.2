import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))

from cloak.app import create_app  # noqa: E402
from cloak.common.config import Config  # noqa: E402


class FakeUpstream:
    """Records outbound HTTP calls and answers them from canned handlers.

    Used only in tests: weather and AI calls in the product go to the real services.
    """

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.handlers = {}

    def on(self, host: str, fn):
        self.handlers[host] = fn

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        fn = self.handlers.get(request.url.host)
        if fn is None:
            return httpx.Response(599, text="no handler")
        return fn(request)


@pytest.fixture
def upstream():
    return FakeUpstream()


@pytest.fixture
def make_client(tmp_path, upstream, monkeypatch):
    monkeypatch.setenv("CLOAK_SESSION_DIR", str(tmp_path / "session"))
    monkeypatch.setenv("CLOAK_APP_DIRS", str(tmp_path / "apps"))

    def make(offline=False, local=True):
        app = create_app(Config(data_dir=tmp_path / "data", offline=offline),
                         transport=httpx.MockTransport(upstream), start_background=False)
        client_addr = ("127.0.0.1", 50000) if local else ("192.168.1.50", 50000)
        return TestClient(app, client=client_addr)

    return make


@pytest.fixture
def client(make_client):
    with make_client() as c:
        yield c


@pytest.fixture
def owner(client):
    r = client.post("/api/v1/auth/setup", json={"name": "Alex", "pin": "1234"})
    assert r.status_code == 200, r.text
    client.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return r.json()


def as_user(client, name, role, pin="5678"):
    """Create a household member and return auth headers for them."""
    r = client.post("/api/v1/users", json={"name": name, "role": role, "pin": pin})
    assert r.status_code == 201, r.text
    uid = r.json()["id"]
    tok = client.post("/api/v1/auth/login", json={"user_id": uid, "pin": pin}).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def open_meteo_response(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/v1/search":
        return httpx.Response(200, json={"results": [
            {"name": "Portland", "admin1": "Oregon", "country": "United States", "latitude": 45.52, "longitude": -122.68}]})
    return httpx.Response(200, json={
        "current": {"time": "2026-12-19T15:00", "temperature_2m": 7.4, "apparent_temperature": 5.1,
                    "relative_humidity_2m": 81, "weather_code": 61, "wind_speed_10m": 12.0, "is_day": 1},
        "hourly": {"time": ["2026-12-19T15:00", "2026-12-19T16:00"], "temperature_2m": [7.4, 7.0],
                   "weather_code": [61, 3], "precipitation_probability": [70, 40]},
        "daily": {"time": ["2026-12-19", "2026-12-20"], "weather_code": [61, 3],
                  "temperature_2m_max": [8.9, 9.5], "temperature_2m_min": [3.2, 4.0],
                  "precipitation_probability_max": [80, 30],
                  "sunrise": ["2026-12-19T07:49", "2026-12-20T07:50"], "sunset": ["2026-12-19T16:29", "2026-12-20T16:30"]},
    })


def json_body(request: httpx.Request) -> dict:
    return json.loads(request.content)
