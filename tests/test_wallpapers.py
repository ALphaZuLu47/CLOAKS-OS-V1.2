"""The wallpaper browser: the collection, searching, downloading, recents, and what it refuses."""
import asyncio
import io
import time

import httpx
import pytest
from PIL import Image

from cloak.modules import wallpapers as W


def jpg(color=(20, 30, 60), size=(1920, 1200)):
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "JPEG")
    return b.getvalue()


@pytest.fixture
def net(client, owner, monkeypatch):
    """The three libraries, answered here: url part -> (status, body or json, headers)"""
    core, seen, answers = client.app.state.core, [], {}

    def answer(req):
        seen.append(str(req.url))
        for part, (status, body, head) in answers.items():
            if part in str(req.url):
                return httpx.Response(status, json=body, headers=head) if isinstance(body, dict) else httpx.Response(status, content=body, headers=head)
        return httpx.Response(404)
    monkeypatch.setattr(core, "http", httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    return seen, answers


def test_collection_is_complete():
    cat = W.catalogue()
    ids = [x["id"] for x in cat["items"]]
    assert len(ids) == len(set(ids))
    for c in cat["categories"]:
        shelf = [x for x in cat["items"] if x["cat"] == c["id"]]
        assert len(shelf) >= 18, c["id"]
    for x in cat["items"]:
        W.allowed(x["url"])
        assert x["title"] and x["by"] and x["lic"] and x["page"].startswith("https://") and x["tone"] in ("dark", "light")
        assert (W.DATA / "walls" / f"{x['id']}.jpg").is_file(), x["id"]
    dark = sum(x["tone"] == "dark" for x in cat["items"])
    assert len(ids) * 0.5 < dark < len(ids) * 0.8            # more dark than light, but both


def test_live_wallpapers_have_previews_and_files():
    from cloak import looks
    ui = W.DATA.parents[2] / "shell/ui/walls"
    for w in looks.looks()["wallpapers"]:
        if w.get("live"):
            assert (ui / f"{w['live']}.qml").is_file() and (W.DATA / "walls" / f"{w['id']}.jpg").is_file(), w["id"]


@pytest.mark.parametrize("url", ["http://upload.wikimedia.org/a.jpg", "https://evil.example/a.jpg", "https://upload.wikimedia.org.evil.example/a", "https://upload.wikimedia.org:8443/a",
                                 "https://x@upload.wikimedia.org/a", "file:///etc/passwd", "http://127.0.0.1:8470/api/v1/users"])
def test_only_the_three_libraries(url):
    with pytest.raises(ValueError):
        W.allowed(url)


def test_choose_download_recent_and_delete(client, net):
    seen, answers = net
    it = W.catalogue()["items"][0]
    answers[it["url"].split("//")[1][:40]] = (200, jpg(), {})
    r = client.post("/api/v1/system/walls/get", json={"id": it["id"]})
    assert r.status_code == 200, r.text
    photo = r.json()["photo"]
    n = len(seen)
    assert client.post("/api/v1/system/walls/get", json={"id": it["id"]}).json()["photo"] == photo and len(seen) == n      # kept, not fetched twice
    put = lambda k, v: client.put(f"/api/v1/system/settings/{k}", json={"value": v})
    assert put("appearance.wallpaper", photo).status_code == 200
    assert put("appearance.wallpaper", "live-aurora").status_code == 200
    assert put("appearance.sleep_wallpaper", photo).status_code == 200
    assert put("appearance.sleep_wallpaper", "same").status_code == 200
    d = client.get("/api/v1/system/walls").json()
    assert d["recent"][:2] == [photo, "live-aurora"]
    assert next(x for x in d["items"] if x["id"] == it["id"])["photo"] == photo
    assert d["mine"][0]["credit"] == it["by"] and "url" not in d["items"][0]
    put("appearance.sleep_wallpaper", photo), put("appearance.wallpaper_night", photo)
    assert client.delete(f"/api/v1/system/wallpapers/{photo[6:]}").status_code == 200
    s = client.get("/api/v1/system/settings").json()
    assert s["appearance.sleep_wallpaper"] == "black" and s["appearance.wallpaper_night"] == ""
    assert photo not in client.get("/api/v1/system/walls").json()["recent"]


def test_redirects_stay_inside_the_libraries(client, net):
    _, answers = net
    it = W.catalogue()["items"][0]
    answers[it["url"].split("//")[1][:40]] = (302, b"", {"location": "http://127.0.0.1:8470/api/v1/system/settings"})
    assert client.post("/api/v1/system/walls/get", json={"id": it["id"]}).status_code == 422
    assert client.post("/api/v1/system/walls/get", json={"id": "nope"}).status_code == 404


def test_search_photos_keeps_free_wide_family_pictures(client, net):
    _, answers = net
    page = lambda i, title, w=4000, h=2500, lic="CC BY-SA 4.0": {"pageid": i, "index": i, "title": f"File:{title}.jpg", "imageinfo": [{"width": w, "height": h, "mime": "image/jpeg",
        "thumburl": f"https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ab/{i}.jpg/1920px-{i}.jpg?utm_source=x", "descriptionurl": "https://commons.wikimedia.org/wiki/x",
        "extmetadata": {"LicenseShortName": {"value": lic}, "Artist": {"value": "<a href='x'>Ann &amp; Bo</a>"}}}]}
    answers["commons.wikimedia.org"] = (200, {"query": {"pages": [page(1, "Foggy_forest at dawn 2019-10-03"), page(2, "Tall", 2000, 4000), page(3, "Not free", lic="Fair use"), page(4, "Nude in forest")]}}, {})
    r = client.get("/api/v1/system/walls/search", params={"q": "foggy forest"}).json()
    assert [x["title"] for x in r] == ["Foggy forest at dawn"] and r[0]["by"] == "Ann & Bo"
    answers["thumb.wikimedia.org"] = (200, jpg(), {})
    assert client.get("/api/v1/system/walls/preview", params={"id": r[0]["id"]}).status_code == 200
    assert client.post("/api/v1/system/walls/get", json={"id": r[0]["id"]}).status_code == 200


def test_search_says_when_a_library_is_busy(client, net):
    _, answers = net
    answers["commons.wikimedia.org"] = (200, {"error": {"code": "cirrussearch-too-busy-error"}}, {})
    r = client.get("/api/v1/system/walls/search", params={"q": "forest"})
    assert r.status_code == 503 and "busy" in r.json()["detail"]
    assert client.get("/api/v1/system/walls/search", params={"q": "f"}).status_code == 422
    assert client.get("/api/v1/system/walls/search", params={"q": "naked people"}).json() == []


def test_previews_need_a_sign_in(client, owner):
    it = W.catalogue()["items"][0]["id"]
    assert client.get("/api/v1/system/walls/preview", params={"id": it}).status_code == 200
    assert client.get("/api/v1/system/walls/preview", params={"id": it, "token": "wrong"}, headers={"Authorization": ""}).status_code == 401
    assert client.get("/api/v1/system/walls/preview", params={"id": "../themes"}).status_code in (404, 503)


def test_shuffle_picks_one_not_seen_lately(client):
    core = client.app.state.core
    from cloak.modules.system import store_wallpaper
    a, b = store_wallpaper(core, jpg((1, 2, 3))), store_wallpaper(core, jpg((200, 2, 3)))
    w, s = core.modules["wallpapers"], core.modules["settings"]
    s.store("appearance.wallpaper", a)
    w.shuffle()
    assert s.get("appearance.wallpaper") == a                                       # off
    s.store("appearance.wallpaper_shuffle", "hour")
    w.shuffle()
    assert s.get("appearance.wallpaper") == a                                       # not an hour yet
    core.storage.execute("UPDATE wall_recent SET used=?", (time.time() - 3601,))
    w.shuffle()
    assert s.get("appearance.wallpaper") == b


def test_get_all_reports_and_stops_when_the_library_is_down(client, net, monkeypatch):
    _, answers = net
    w, told = client.app.state.core.modules["wallpapers"], []
    monkeypatch.setattr(w.core.bus, "publish", lambda t, d: told.append((t, dict(d))))
    real = asyncio.sleep
    monkeypatch.setattr(W.asyncio, "sleep", lambda s: real(0))
    asyncio.run(w.fetch_all(W.catalogue()["categories"][0]["id"]))
    assert told[-1][1]["finished"] and told[-1][1]["failed"] == 3 and told[-1][1]["error"] and w.job is None


def test_new_home_screen_settings(client, owner):
    put = lambda k, v: client.put(f"/api/v1/system/settings/{k}", json={"value": v}).status_code
    assert client.get("/api/v1/system/settings").json()["dashboard.tiles"] is None
    assert put("dashboard.tiles", [{"type": "home", "size": "x"}, {"type": "foryou", "size": "t"}]) == 200
    assert put("dashboard.tiles", [{"type": "live", "size": "x", "look": "clear"}, {"type": "app:spotify", "size": "s", "look": ""}]) == 200
    assert client.get("/api/v1/system/settings").json()["dashboard.tiles"] == [{"type": "live", "size": "x", "look": "clear"}, {"type": "app:spotify", "size": "s"}]
    assert put("dashboard.tiles", [{"type": "live", "size": "x", "look": "upside-down"}]) == 422
    assert put("dashboard.tiles_previous", {"tiles": [{"type": "home", "size": "x"}]}) == 200 and put("dashboard.tiles_previous", {"tiles": None}) == 200
    assert put("dashboard.tiles_previous", [{"type": "home"}]) == 422 and put("dashboard.tiles_previous", {"tiles": "x"}) == 422
    assert put("dashboard.tiles", None) == 200
    assert put("dashboard.tiles", [{"type": "home", "size": "huge"}]) == 422
    assert put("dashboard.layout", [{"type": "home", "size": "x"}]) == 422             # the original look keeps its own sizes
    assert put("dashboard.nav", "side") == 200 and put("dashboard.nav", "top") == 422
    assert put("appearance.interface", "original") == 200 and put("appearance.interface", "") == 422


def test_plan_needs_a_house(client, owner):
    assert client.get("/api/v1/live/plan").status_code == 404
