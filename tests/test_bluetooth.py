"""home/bluez.py against a stand-in for BlueZ on a private message bus (tests/fake_bluez.py).

It behaves as a JBL Charge 5 does: the same name twice, once as a beacon for its phone app and once as the speaker
itself. Real radios still need checking on hardware."""
import asyncio
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from cloak.home.bluez import BlueZ, BlueZError, describe, explain, tidy

BEACON, SPEAKER, KEYBOARD = "55:AA:BB:CC:DD:5F", "90:AA:BB:CC:DD:35", "AA:00:00:00:00:01"


@pytest.fixture(params=["0"])
def bluez(tmp_path, monkeypatch, request):
    if not shutil.which("dbus-daemon"):
        pytest.skip("needs dbus-daemon")
    pytest.importorskip("dbus_fast")
    address = f"unix:path={tmp_path}/bus"
    monkeypatch.setenv("DBUS_SYSTEM_BUS_ADDRESS", address)
    d = subprocess.Popen(["dbus-daemon", "--session", f"--address={address}", "--nofork", "--nopidfile"], stderr=subprocess.DEVNULL)
    for _ in range(50):
        if (tmp_path / "bus").exists():
            break
        time.sleep(0.05)
    f = subprocess.Popen([sys.executable, str(Path(__file__).with_name("fake_bluez.py")), request.param], env=dict(os.environ),
                         stdout=subprocess.PIPE, text=True)
    assert f.stdout.readline().strip() == "ready"
    yield f
    f.terminate()
    d.terminate()
    f.wait(5)
    d.wait(5)


def test_each_device_once_by_its_name_sound_side_first(bluez):
    async def go():
        b = BlueZ()
        said = []
        b.say = said.append
        nearby, unnamed = tidy(await b.search(3))
        assert [(d["name"], d["address"], d["kind"]) for d in nearby] == [("JBL Charge 5", SPEAKER, "speaker"), ("Old keyboard", KEYBOARD, "keyboard")]
        assert unnamed == 1
        d = await b.pair(SPEAKER, patience=3)
        assert d["paired"] and d["connected"] and d["battery"] == 80
        assert not tidy(await b.devices())[0][0]["name"].startswith("JBL")           # its beacon isn't offered again
        await b.pair(KEYBOARD, patience=3)
        assert "Type 000042 on the keyboard, then Enter" in said
    asyncio.run(go())
    bluez.terminate()
    log = bluez.stdout.read()
    assert "Pair dev_55" not in log and log.index("StartDiscovery hci0 bredr") < log.index("StartDiscovery hci0 le")


def test_when_only_the_beacon_was_heard_it_looks_for_the_speaker(bluez):
    async def go():
        b = BlueZ()
        b.known = {BEACON: {"address": BEACON, "name": "JBL Charge 5", "beacon": True, "sound": False, "paired": False}}
        assert (await b.pair(BEACON, patience=3))["address"] == SPEAKER
        with pytest.raises(BlueZError, match="pairing mode again"):
            await b.pair("11:11:11:11:11:11", patience=1)
    asyncio.run(go())


@pytest.mark.parametrize("bluez", ["1"], indirect=True)
def test_a_first_failed_try_is_repeated(bluez):
    async def go():
        b = BlueZ()
        await b.search(3)
        assert (await b.pair(SPEAKER, patience=3))["connected"]
    asyncio.run(go())


def test_words():
    assert "phone" in explain("org.bluez.Error.AuthenticationFailed: Authentication Failed")
    assert explain("something new") == "Pairing didn't work"
    d = describe("/p", {"org.bluez.Device1": {"Address": "5e:11:22:33:44:55", "Alias": "5E-11-22-33-44-55", "RSSI": -77}})
    assert d["name"] == "" and d["address"] == "5E:11:22:33:44:55" and d["beacon"]
    assert describe("/p", {"org.bluez.Device1": {"Address": "A", "Name": "JBL Charge 5\x1b[0m"}})["name"] == "JBL Charge 5[0m"
