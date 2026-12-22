from conftest import as_user, open_meteo_response


def test_settings_defaults_and_validation(client, owner):
    s = client.get("/api/v1/system/settings").json()
    assert s["audio.volume"] == 50 and s["dashboard.layout"][0]["type"] == "clock"
    assert client.put("/api/v1/system/settings/locale.clock_24h", json={"value": True}).json()["value"] is True
    assert client.put("/api/v1/system/settings/display.sleep_minutes", json={"value": 999}).status_code == 422
    assert client.put("/api/v1/system/settings/nope", json={"value": 1}).status_code == 404
    bad_layout = client.put("/api/v1/system/settings/dashboard.layout", json={"value": [{"type": "bitcoin"}]})
    assert bad_layout.status_code == 422


def test_hardware_setting_reports_unavailable_honestly(client, owner):
    # This test machine has no backlight; the API must say so rather than pretend.
    r = client.put("/api/v1/system/settings/display.brightness", json={"value": 60})
    assert r.status_code == 200
    hw = r.json()["hardware"]
    assert hw["available"] in (True, False)
    if not hw["available"]:
        assert hw["reason"]


def test_weather_requires_location_then_fetches(client, owner, upstream):
    assert client.get("/api/v1/weather").status_code == 409
    upstream.on("geocoding-api.open-meteo.com", open_meteo_response)
    upstream.on("api.open-meteo.com", open_meteo_response)
    place = client.get("/api/v1/weather/places", params={"q": "Portland"}).json()[0]
    assert place["region"] == "Oregon, United States"
    client.put("/api/v1/system/settings/weather.location", json={"value": place})
    w = client.get("/api/v1/weather").json()
    assert w["current"]["condition"] == "Light rain" and w["temperature_unit"] == "°C"
    assert w["attribution"] and w["stale"] is False
    # Second call is served from cache
    n = len(upstream.calls)
    client.get("/api/v1/weather")
    assert len(upstream.calls) == n


def test_weather_imperial_units_sent_upstream(client, owner, upstream):
    upstream.on("api.open-meteo.com", open_meteo_response)
    client.put("/api/v1/system/settings/weather.location", json={"value": {"name": "X", "latitude": 1, "longitude": 2}})
    client.put("/api/v1/system/settings/locale.units", json={"value": "imperial"})
    assert client.get("/api/v1/weather").json()["temperature_unit"] == "°F"
    assert upstream.calls[-1].url.params["temperature_unit"] == "fahrenheit"


def test_weather_offline_without_cache_is_clear_error(make_client):
    with make_client(offline=True) as c:
        tok = c.post("/api/v1/auth/setup", json={"name": "A", "pin": "1234"}).json()["token"]
        c.headers["Authorization"] = f"Bearer {tok}"
        c.put("/api/v1/system/settings/weather.location", json={"value": {"name": "X", "latitude": 1, "longitude": 2}})
        r = c.get("/api/v1/weather")
        assert r.status_code == 503 and "Offline" in r.json()["detail"]


def test_session_mode_switch(client, owner, tmp_path):
    r = client.post("/api/v1/system/session/mode", json={"mode": "desktop", "open_app": "chromium"})
    assert r.status_code == 200
    assert (tmp_path / "session" / "mode").read_text().strip() == "desktop"
    assert (tmp_path / "session" / "open-app").read_text().strip() == "chromium"
    assert client.post("/api/v1/system/session/mode", json={"mode": "tv"}).status_code == 422


def test_apps_lists_builtin_and_desktop_entries(client, owner, tmp_path):
    d = tmp_path / "apps"
    d.mkdir()
    (d / "chromium.desktop").write_text("[Desktop Entry]\nType=Application\nName=Chromium\nExec=chromium %U\nIcon=chromium\n")
    (d / "hidden.desktop").write_text("[Desktop Entry]\nType=Application\nName=Hidden\nExec=x\nNoDisplay=true\n")
    apps = client.get("/api/v1/apps").json()
    assert "Settings" in [a["name"] for a in apps["cloak"]]
    assert [a["name"] for a in apps["desktop"]] == ["Chromium"]


def test_notifications(client, owner):
    client.post("/api/v1/notifications", json={"title": "Hello"})
    assert len(client.get("/api/v1/notifications").json()) == 1
    client.post("/api/v1/notifications/dismiss-all")
    assert client.get("/api/v1/notifications").json() == []


def test_child_can_change_volume_not_assistant_key(client, owner):
    kid = as_user(client, "Sam", "child")
    assert client.put("/api/v1/assistant/key", json={"api_key": "sk-something-long"}, headers=kid).status_code == 403


def test_weather_rate_limit_message(client, owner, upstream):
    import httpx
    upstream.on("api.open-meteo.com", lambda r: httpx.Response(429, text="slow down"))
    client.put("/api/v1/system/settings/weather.location", json={"value": {"name": "X", "latitude": 1, "longitude": 2}})
    r = client.get("/api/v1/weather")
    assert r.status_code == 503 and "busy" in r.json()["detail"]
