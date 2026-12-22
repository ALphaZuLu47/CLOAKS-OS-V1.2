"""Themes, wallpapers, layout options, podcasts, Now Playing and web apps."""
import io
import json
from pathlib import Path

import httpx
import pytest
from PIL import Image

from cloak.modules import media as media_mod
from cloak.modules.assistant import parse_local
from conftest import as_user


# ---- appearance --------------------------------------------------------------
def test_looks_catalogue(client, owner):
    looks = client.get("/api/v1/system/looks").json()
    assert len(looks["themes"]) >= 30 and len(looks["accents"]) >= 10
    names = {t["name"] for t in looks["themes"]}
    assert {"Futuristic", "Luxury", "Cyberpunk", "Brutalist"} <= names
    for t in looks["themes"]:
        assert t["font"] in {f["id"] for f in looks["fonts"]} and t["style"] in {s["id"] for s in looks["styles"]}
    shell_fonts = Path(__file__).resolve().parents[1] / "shell" / "fonts"
    for f in looks["fonts"]:
        if "file" in f:   # bundled OFL fonts ship with the shell, with their licence
            assert (shell_fonts / f["file"]).is_file() and (shell_fonts / f"{f['id']}-LICENSE.txt").is_file()


def test_appearance_settings_validated(client, owner):
    put = lambda k, v: client.put(f"/api/v1/system/settings/{k}", json={"value": v})
    assert put("appearance.theme", "paper").status_code == 200
    assert put("appearance.theme", "neon-dreams").status_code == 422
    assert put("appearance.accent", "#e86f9a").json()["value"] == "#E86F9A"
    assert put("appearance.accent", "pink").status_code == 422
    assert put("appearance.accent", None).json()["value"] is None
    assert put("appearance.theme", "futuristic").status_code == 200
    assert put("appearance.font", "eb-garamond").status_code == 404      # fonts follow the theme now
    assert put("appearance.card_style", "glass").status_code == 404      # so do widget shapes
    assert put("appearance.wallpaper", "dusk").status_code == 200
    assert put("appearance.wallpaper", "photo:../../etc").status_code == 422
    assert put("appearance.wallpaper_dim", 90).status_code == 422
    assert put("dashboard.columns", 4).status_code == 200
    assert put("dashboard.columns", 5).status_code == 422
    layout = [{"type": "clock", "size": "w"}, {"type": "nowplaying", "size": "m"}, {"type": "podcasts", "size": "s"}]
    assert put("dashboard.layout", layout).status_code == 200


def test_child_can_restyle_but_guest_cannot(client, owner):
    kid, guest = as_user(client, "Sam", "child"), as_user(client, "Visitor", "guest")
    # children have no system:basic in CLOAK's roles, guests neither
    assert client.put("/api/v1/system/settings/appearance.theme", json={"value": "playful"}, headers=kid).status_code == 403
    assert client.put("/api/v1/system/settings/appearance.theme", json={"value": "playful"}, headers=guest).status_code == 403
    adult = as_user(client, "Jo", "adult")
    assert client.put("/api/v1/system/settings/appearance.theme", json={"value": "playful"}, headers=adult).status_code == 200


def _jpeg(w=3000, h=2000, exif_gps=False) -> bytes:
    img = Image.new("RGB", (w, h), (40, 90, 140))
    buf = io.BytesIO()
    kw = {}
    if exif_gps:
        ex = Image.Exif()
        ex[0x8825] = {2: (37.0, 46.0, 30.0)}   # GPS latitude
        kw["exif"] = ex
    img.save(buf, "JPEG", **kw)
    return buf.getvalue()


def test_wallpaper_upload_shrinks_strips_and_serves(client, owner):
    r = client.post("/api/v1/system/wallpapers", content=_jpeg(exif_gps=True), headers={"content-type": "image/jpeg"})
    assert r.status_code == 201
    wid = r.json()["id"]
    assert wid.startswith("photo:")
    assert client.put("/api/v1/system/settings/appearance.wallpaper", json={"value": wid}).status_code == 200
    token = client.headers["Authorization"].split()[1]
    img_bytes = client.get(f"/api/v1/system/wallpapers/{wid[6:]}.jpg", params={"token": token}).content
    img = Image.open(io.BytesIO(img_bytes))
    assert max(img.size) == 2560 and not img.getexif().get(0x8825)   # resized, location removed
    assert client.get(f"/api/v1/system/wallpapers/{wid[6:]}.jpg", headers={"Authorization": ""}).status_code == 401
    assert client.get("/api/v1/system/wallpapers").json() == [wid]
    client.delete(f"/api/v1/system/wallpapers/{wid[6:]}")
    assert client.get("/api/v1/system/settings").json()["appearance.wallpaper"] == "none"


def test_wallpaper_rejects_non_images_and_outside_paths(client, owner, tmp_path, monkeypatch):
    bad = client.post("/api/v1/system/wallpapers", content=b"<?php echo 1; ?>", headers={"content-type": "image/png"})
    assert bad.status_code == 422
    usb = tmp_path / "usb"
    usb.mkdir()
    (usb / "beach.jpg").write_bytes(_jpeg(800, 600))
    monkeypatch.setenv("CLOAK_IMPORT_ROOTS", str(usb))
    assert client.post("/api/v1/system/wallpapers/import", json={"path": str(usb / "beach.jpg")}).status_code == 201
    secret = tmp_path / "data" / "secrets" / "vault.key"
    assert client.post("/api/v1/system/wallpapers/import", json={"path": str(secret)}).status_code == 403
    assert client.post("/api/v1/system/wallpapers/import", json={"path": str(usb / ".." / "data" / "cloak.db")}).status_code == 403


# ---- podcasts ----------------------------------------------------------------
FEED = b"""<?xml version="1.0"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel><title>Kitchen Table Science</title>
<item><title>Why bread rises</title><guid>ep-2</guid><pubDate>Fri, 18 Dec 2026 06:00:00 GMT</pubDate>
  <itunes:duration>31:05</itunes:duration><enclosure url="https://cdn.example.com/ep2.mp3" type="audio/mpeg"/><description>&lt;p&gt;Yeast!&lt;/p&gt;</description></item>
<item><title>Coffee</title><guid>ep-1</guid><itunes:duration>2210</itunes:duration><enclosure url="https://cdn.example.com/ep1.mp3" type="audio/mpeg"/></item>
<item><title>No audio</title><guid>ep-0</guid></item>
</channel></rss>"""


def test_parse_feed():
    f = media_mod.parse_feed(FEED)
    assert f["title"] == "Kitchen Table Science"
    assert [e["guid"] for e in f["episodes"]] == ["ep-2", "ep-1"]
    assert f["episodes"][0]["duration"] == 1865 and f["episodes"][0]["summary"] == "Yeast!"


def test_parse_feed_blocks_xml_attacks():
    bomb = b"""<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]><rss><channel><title>&b;</title></channel></rss>"""
    xxe = b"""<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss><channel><title>&x;</title></channel></rss>"""
    for doc in (bomb, xxe):
        with pytest.raises(media_mod.MediaError):
            media_mod.parse_feed(doc)


def test_podcast_search_subscribe_episodes(client, owner, upstream):
    upstream.on("itunes.apple.com", lambda r: httpx.Response(200, json={"results": [
        {"collectionId": 9, "collectionName": "Kitchen Table Science", "artistName": "Sample Studios",
         "feedUrl": "https://feeds.example.com/kts.xml", "artworkUrl600": "https://img.example.com/a.jpg"},
        {"collectionId": 10, "collectionName": "No feed show"}]}))
    upstream.on("feeds.example.com", lambda r: httpx.Response(200, content=FEED))
    found = client.get("/api/v1/media/podcasts/search", params={"q": "science"}).json()
    assert [f["title"] for f in found] == ["Kitchen Table Science"]
    assert upstream.calls[-1].url.params["media"] == "podcast"
    sub = client.post("/api/v1/media/podcasts", json=found[0]).json()
    assert client.post("/api/v1/media/podcasts", json=found[0]).json()["id"] == sub["id"]   # no duplicates
    eps = client.get(f"/api/v1/media/podcasts/{sub['id']}/episodes").json()
    assert eps["episodes"][0]["title"] == "Why bread rises"
    n = len(upstream.calls)
    client.get(f"/api/v1/media/podcasts/{sub['id']}/episodes")
    assert len(upstream.calls) == n   # cached
    assert client.post("/api/v1/media/podcasts", json={"feed": "file:///etc/passwd", "title": "x"}).status_code == 422
    client.delete(f"/api/v1/media/podcasts/{sub['id']}")
    assert client.get("/api/v1/media/podcasts").json() == []


def test_playing_without_mpv_is_a_clear_error(client, owner, upstream, monkeypatch):
    monkeypatch.setattr(media_mod.shutil, "which", lambda name: None)
    upstream.on("feeds.example.com", lambda r: httpx.Response(200, content=FEED))
    sub = client.post("/api/v1/media/podcasts", json={"feed": "https://feeds.example.com/kts.xml", "title": "KTS"}).json()
    r = client.post("/api/v1/media/play", json={"podcast_id": sub["id"], "guid": "ep-2"})
    assert r.status_code == 409 and "mpv isn't installed" in r.json()["detail"]
    now = client.get("/api/v1/media/now").json()
    assert now["current"] is None and now["available"] == {"cloak_audio": False, "mpris": False}


# ---- now playing / web apps ----------------------------------------------------
def test_parse_playerctl_output():
    out = "chromium.instance4521\tPlaying\tSample Artist\tMorning Light\t\t214000000\t12500000\nmpv\tPaused\t\tEpisode 3\t\t\t\n"
    p = media_mod.parse_playerctl(out)
    assert p[0] == {**p[0], "player": "chromium.instance4521", "playing": True, "title": "Morning Light",
                    "length": 214.0, "position": 12.5, "source": "browser"}
    assert p[1]["playing"] is False and p[1]["source"] == "cloak"


def test_web_apps_need_chrome_for_drm(client, owner, monkeypatch, tmp_path):
    which = {"chromium": "/usr/bin/chromium"}
    monkeypatch.setattr(media_mod.shutil, "which", lambda n: which.get(n))
    apps = {a["id"]: a for a in client.get("/api/v1/media/apps").json()["apps"]}
    assert apps["youtube"]["ready"] and not apps["spotify"]["ready"] and "Google Chrome" in apps["spotify"]["note"]
    assert client.post("/api/v1/media/apps/spotify/open").status_code == 409
    r = client.post("/api/v1/media/apps/youtube/open")
    assert r.status_code == 200
    req = json.loads(next((tmp_path / "session" / "launch").iterdir()).read_text())
    assert req == {"app": "youtube", "url": "https://www.youtube.com/"}
    which["google-chrome-stable"] = "/usr/bin/google-chrome-stable"
    assert client.post("/api/v1/media/apps/apple-music/open").status_code == 200
    assert client.post("/api/v1/media/apps/netflix/open").status_code == 404


@pytest.mark.parametrize("text,tool,args", [
    ("pause", "media_control", {"action": "pause"}),
    ("Resume the music", "media_control", {"action": "play"}),
    ("skip this", "media_control", {"action": "next"}),
    ("open Apple Music", "open_media_app", {"app": "apple-music"}),
    ("open spotify", "open_media_app", {"app": "spotify"}),
    ("play Quiet Hours podcast", "play_podcast", {"query": "Quiet Hours"}),
    ("play the latest episode of Long Way Round", "play_podcast", {"query": "Long Way Round"}),
])
def test_media_voice_commands(text, tool, args):
    assert parse_local(text) == (tool, args)


def test_assistant_opens_app_and_reports_missing_chrome(client, owner, monkeypatch):
    monkeypatch.setattr(media_mod.shutil, "which", lambda n: None)
    r = client.post("/api/v1/assistant/message", json={"text": "open spotify"}).json()
    assert "Google Chrome" in r["reply"]


# ---- session agent (opens app windows inside the display session) ------------------
def test_session_agent_commands(tmp_path):
    from cloak import session_agent as sa
    only_chromium = {"chromium": "/usr/bin/chromium"}.get
    with_chrome = {"google-chrome-stable": "/usr/bin/google-chrome-stable", "chromium": "/usr/bin/chromium"}.get
    prof = tmp_path / "profile"
    assert sa.build_command("spotify", "https://open.spotify.com/", prof, only_chromium) is None     # needs DRM
    yt = sa.build_command("youtube", "https://www.youtube.com/", prof, only_chromium)
    assert yt[0] == "chromium" and "--app=https://www.youtube.com/" in yt and f"--user-data-dir={prof}" in yt
    sp = sa.build_command("spotify", "https://open.spotify.com/", prof, with_chrome)
    assert sp[0] == "google-chrome-stable" and sp[-1] == "--app=https://open.spotify.com/"
    assert sa.build_command("chrome", "https://www.google.com/", prof, with_chrome)[-1] == "https://www.google.com/"
    # Only known apps and https URLs: a stray file can't launch anything else
    assert sa.build_command("bash", "https://x.example/", prof, with_chrome) is None
    assert sa.build_command("youtube", "file:///etc/passwd", prof, with_chrome) is None
    assert sa.build_command("youtube", "javascript:alert(1)", prof, with_chrome) is None
    assert sa.app_id_for("https://open.spotify.com/") == "chrome-open.spotify.com__-Default"
