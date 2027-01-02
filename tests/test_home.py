"""Smart home: device model, each protocol adapter (against protocol fakes), the hub API, scenes,
automations, permissions and voice control.

The fakes speak the same messages as Zigbee2MQTT, Z-Wave JS Server, the Matter server, bluetoothctl and
Shelly/WLED, so these tests check CLOAK's side of each conversation. They don't prove the real services
or radios behave; see DEVELOPMENT_STATUS.md for what still needs hardware.
"""
import asyncio
import json

import httpx
import pytest

from conftest import as_user
from cloak.home.adapters.base import Adapter
from cloak.home.adapters.bluetooth import BluetoothAdapter, parse_bthome
from cloak.home.bluez import BlueZError
from cloak.home.adapters.lan import LanAdapter, shelly_caps, wled_body
from cloak.home.adapters.matter import MatterAdapter, commands_for, map_endpoints, read_state
from cloak.home.adapters.zigbee import ZigbeeAdapter, map_exposes, state_from_z2m, z2m_command
from cloak.home.adapters.zwave import ZWaveAdapter, convert_write, map_node
from cloak.home.model import DeviceInfo, cap, coerce, kind_for

# --------------------------------------------------------------------------- fixtures

Z2M_BULB = {
    "ieee_address": "0x00178801aaaa0001", "friendly_name": "hue_bulb", "type": "Router",
    "definition": {"vendor": "Philips", "model": "9290022166", "description": "Hue white and color ambiance E26",
                   "exposes": [{"type": "light", "features": [
                       {"type": "binary", "name": "state", "property": "state", "access": 7, "value_on": "ON", "value_off": "OFF"},
                       {"type": "numeric", "name": "brightness", "property": "brightness", "access": 7, "value_max": 254},
                       {"type": "numeric", "name": "color_temp", "property": "color_temp", "access": 7, "value_min": 153, "value_max": 500},
                       {"type": "composite", "name": "color_xy", "property": "color", "access": 7,
                        "features": [{"name": "x", "property": "x"}, {"name": "y", "property": "y"}]}]},
                       {"type": "numeric", "name": "linkquality", "property": "linkquality", "access": 1}]}}
Z2M_SENSOR = {
    "ieee_address": "0x00158d0001bbbb02", "friendly_name": "aqara_th", "type": "EndDevice",
    "definition": {"vendor": "Aqara", "model": "WSDCGQ11LM", "description": "Temperature and humidity sensor",
                   "exposes": [{"type": "numeric", "name": "temperature", "property": "temperature", "access": 1},
                               {"type": "numeric", "name": "humidity", "property": "humidity", "access": 1},
                               {"type": "numeric", "name": "battery", "property": "battery", "access": 1}]}}
Z2M_DOOR = {
    "ieee_address": "0x00158d0001cccc03", "friendly_name": "door", "type": "EndDevice",
    "definition": {"vendor": "Aqara", "model": "MCCGQ11LM", "description": "Door and window sensor",
                   "exposes": [{"type": "binary", "name": "contact", "property": "contact", "access": 1}]}}
Z2M_LOCK = {
    "ieee_address": "0x000d6f0001dddd04", "friendly_name": "front_lock", "type": "EndDevice",
    "definition": {"vendor": "Yale", "model": "YRD226HA2619", "description": "Assure lock",
                   "exposes": [{"type": "lock", "features": [
                       {"type": "binary", "name": "state", "property": "state", "access": 7, "value_on": "LOCK", "value_off": "UNLOCK"},
                       {"type": "enum", "name": "lock_state", "property": "lock_state", "access": 1}]},
                       {"type": "numeric", "name": "battery", "property": "battery", "access": 1}]}}
Z2M_COORD = {"ieee_address": "0x00124b0000000000", "friendly_name": "Coordinator", "type": "Coordinator", "definition": None}


class FakeLink:
    """Stands in for MqttLink: records publishes."""

    def __init__(self):
        self.published = []

    async def connect(self, handler, subs):
        pass

    def publish(self, topic, payload):
        self.published.append((topic, payload))

    async def close(self):
        pass


class EchoAdapter(Adapter):
    """A protocol that reports back whatever it was told to set."""
    protocol = "test"
    label = "Test"

    def __init__(self, hub):
        super().__init__(hub)
        self.state = "connected"
        self.sent = []

    async def set(self, native_id, changes):
        self.sent.append((native_id, changes))
        self.hub.update_state(f"test:{native_id}", changes)


def zigbee_up(home):
    z = ZigbeeAdapter(home, link=FakeLink())
    home.add_adapter(z)
    z.on_message("zigbee2mqtt/bridge/state", b'{"state":"online"}')
    z.on_message("zigbee2mqtt/bridge/devices", json.dumps([Z2M_COORD, Z2M_BULB, Z2M_SENSOR, Z2M_DOOR, Z2M_LOCK]).encode())
    return z


@pytest.fixture
def home(client, owner):
    return client.app.state.core.modules["home"]


# --------------------------------------------------------------------------- model

def test_coerce_and_kind():
    assert coerce("brightness", cap("brightness"), 140) == 100
    assert coerce("power", cap("power"), "off") is False
    assert coerce("target_temp", cap("target_temp"), 21.3) == 21.5
    with pytest.raises(ValueError):
        coerce("temperature", cap("temperature"), 20)          # sensors can't be set
    with pytest.raises(ValueError):
        coerce("color", cap("color"), "red")
    assert kind_for({"power": cap("power"), "brightness": cap("brightness")}) == "light"
    assert kind_for({"lock": cap("lock"), "battery": cap("battery")}) == "lock"
    assert kind_for({"temperature": cap("temperature")}) == "sensor"


# --------------------------------------------------------------------------- Zigbee

def test_zigbee_exposes_recognised():
    caps, how = map_exposes(Z2M_BULB["definition"]["exposes"])
    assert set(caps) == {"power", "brightness", "color_temp", "color"}
    assert caps["color_temp"]["min"] == 2000 and caps["color_temp"]["max"] == 6550
    st = state_from_z2m(how, {"state": "ON", "brightness": 127, "color_temp": 370, "color": {"x": 0.7, "y": 0.29}})
    assert st["power"] is True and st["brightness"] == 50 and st["color_temp"] == 2700
    assert st["color"].startswith("#ff")
    assert z2m_command(how, {"brightness": 100, "color_temp": 4000}) == {"brightness": 254, "color_temp": 250}
    caps, how = map_exposes(Z2M_DOOR["definition"]["exposes"])
    assert state_from_z2m(how, {"contact": True}) == {"contact": False}   # Z2M: contact=true means closed
    caps, how = map_exposes(Z2M_LOCK["definition"]["exposes"])
    assert "lock" in caps and z2m_command(how, {"lock": "locked"}) == {"state": "LOCK"}
    assert state_from_z2m(how, {"lock_state": "unlocked", "state": "UNLOCK"})["lock"] == "unlocked"


def test_zigbee_end_to_end(client, home):
    z = zigbee_up(home)
    r = client.get("/api/v1/home")
    devs = {d["id"]: d for d in r.json()["devices"]}
    assert set(devs) == {"zigbee:0x00178801aaaa0001", "zigbee:0x00158d0001bbbb02", "zigbee:0x00158d0001cccc03",
                         "zigbee:0x000d6f0001dddd04"}
    bulb = devs["zigbee:0x00178801aaaa0001"]
    assert bulb["kind"] == "light" and bulb["manufacturer"] == "Philips"
    assert devs["zigbee:0x00158d0001bbbb02"]["kind"] == "sensor"

    z.on_message("zigbee2mqtt/aqara_th", b'{"temperature": 21.4, "humidity": 48, "battery": 91}')
    assert client.get("/api/v1/home/devices/zigbee:0x00158d0001bbbb02").json()["state"] == \
        {"temperature": 21.4, "humidity": 48, "battery": 91}

    r = client.post("/api/v1/home/devices/zigbee:0x00178801aaaa0001/set", json={"changes": {"brightness": 40}})
    assert r.status_code == 200, r.text
    topic, payload = z.link.published[-1]
    assert topic == "zigbee2mqtt/hue_bulb/set" and payload == {"brightness": 102, "state": "ON"}
    assert client.post("/api/v1/home/devices/zigbee:0x00158d0001bbbb02/set",
                       json={"changes": {"temperature": 30}}).status_code == 400

    r = client.post("/api/v1/home/pair/zigbee", json={"seconds": 120})
    assert r.json()["status"] == "listening"
    assert z.link.published[-1] == ("zigbee2mqtt/bridge/request/permit_join", {"time": 120})

    z.on_message("zigbee2mqtt/hue_bulb/availability", b'{"state":"offline"}')
    assert client.get("/api/v1/home/devices/zigbee:0x00178801aaaa0001").json()["available"] is False
    # Z2M stops listing a device: CLOAK forgets it
    z.on_message("zigbee2mqtt/bridge/devices", json.dumps([Z2M_COORD, Z2M_BULB]).encode())
    assert len(client.get("/api/v1/home").json()["devices"]) == 1


def test_adapter_not_running_is_reported(client, home):
    z = ZigbeeAdapter(home, link=FakeLink())
    home.add_adapter(z)
    r = client.post("/api/v1/home/pair/zigbee", json={})
    assert r.status_code == 502 and "isn't running" in r.json()["detail"]


# --------------------------------------------------------------------------- Z-Wave

ZW_NODE = {
    "nodeId": 7, "status": 4, "name": "", "deviceConfig": {"manufacturer": "Zooz", "label": "ZEN77", "description": "S2 Dimmer"},
    "deviceClass": {"generic": {"label": "Multilevel Switch"}, "specific": {"label": "Multilevel Power Switch"}},
    "values": [
        {"endpoint": 0, "commandClass": 38, "property": "targetValue", "metadata": {"writeable": True}, "value": 0},
        {"endpoint": 0, "commandClass": 38, "property": "currentValue", "metadata": {}, "value": 50},
        {"endpoint": 0, "commandClass": 50, "property": "value", "propertyKey": 66049, "metadata": {"unit": "W"}, "value": 6.2},
    ]}
ZW_THERMO = {
    "nodeId": 9, "status": 4, "deviceConfig": {"manufacturer": "Honeywell", "label": "T6 Pro", "description": "Thermostat"},
    "deviceClass": {"generic": {"label": "Thermostat"}, "specific": {"label": "Thermostat General V2"}},
    "values": [
        {"endpoint": 0, "commandClass": 49, "property": "Air temperature", "metadata": {"unit": "°F"}, "value": 68},
        {"endpoint": 0, "commandClass": 64, "property": "mode", "metadata": {"states": {"0": "Off", "1": "Heat", "2": "Cool"}}, "value": 1},
        {"endpoint": 0, "commandClass": 67, "property": "setpoint", "propertyKey": 1, "metadata": {"unit": "°F"}, "value": 70},
    ]}


class FakeZwaveRpc:
    def __init__(self):
        self.calls = []

    async def call(self, command, **args):
        self.calls.append((command, args))
        return {}


def test_zwave_mapping_and_commands(client, home):
    caps, writes, reads = map_node(ZW_NODE)
    assert set(caps) == {"power", "brightness", "power_w"}
    assert convert_write(writes["brightness"], 100) == 99
    caps, writes, _ = map_node(ZW_THERMO)
    assert caps["mode"]["options"] == ["off", "heat", "cool"]
    assert convert_write(writes["target_temp"], 21) == 70          # °F device: CLOAK always speaks °C

    zw = ZWaveAdapter(home, connect=None)
    home.add_adapter(zw)
    zw.rpc = FakeZwaveRpc()
    zw.state = "connected"
    zw.load_state({"nodes": [{"nodeId": 1, "isControllerNode": True, "values": []}, ZW_NODE, ZW_THERMO]})
    therm = client.get("/api/v1/home/devices/zwave:9").json()
    assert therm["state"] == {"temperature": 20.0, "mode": "heat", "target_temp": 21.1}
    dim = client.get("/api/v1/home/devices/zwave:7").json()
    assert dim["state"]["brightness"] == 51 and dim["state"]["power"] is True and dim["name"] == "S2 Dimmer"

    zw.on_event({"type": "event", "event": {"source": "node", "event": "value updated", "nodeId": 7,
                                            "args": {"commandClass": 38, "endpoint": 0, "property": "currentValue", "newValue": 0}}})
    assert client.get("/api/v1/home/devices/zwave:7").json()["state"]["power"] is False

    r = client.post("/api/v1/home/devices/zwave:7/set", json={"changes": {"brightness": 30}})
    assert r.status_code == 200, r.text
    assert zw.rpc.calls[-2:] == [
        ("node.set_value", {"nodeId": 7, "valueId": {"commandClass": 38, "endpoint": 0, "property": "targetValue"}, "value": 30}),
        ("node.set_value", {"nodeId": 7, "valueId": {"commandClass": 38, "endpoint": 0, "property": "targetValue"}, "value": 255}),
    ]
    zw.on_event({"type": "event", "event": {"source": "controller", "event": "validate dsk and enter pin", "dsk": "-12345-6789"}})
    assert client.get("/api/v1/home/pairing").json()[0]["needs"] == "pin"
    assert client.post("/api/v1/home/pair/zwave", json={"pin": "12345"}).json() == {"status": "verifying"}
    assert zw.rpc.calls[-1] == ("controller.validate_dsk_and_enter_pin", {"pin": "12345"})


def test_zwave_connects_to_server_protocol():
    """Run the real connection code against a fake Z-Wave JS server socket."""
    class FakeWs:
        def __init__(self):
            self.inbox = asyncio.Queue()
            self.inbox.put_nowait(json.dumps({"type": "version", "maxSchemaVersion": 40}))
            self.sent = []

        async def send(self, text):
            m = json.loads(text)
            self.sent.append(m)
            res = {"state": {"nodes": [ZW_NODE]}} if m["command"] == "start_listening" else {}
            await self.inbox.put(json.dumps({"type": "result", "messageId": m["messageId"], "success": True, "result": res}))

        async def recv(self):
            return await self.inbox.get()

        async def close(self):
            pass

    class Hub:
        def __init__(self):
            self.devices = {}

        def upsert(self, info):
            self.devices[info.id] = info

        def sync_protocol(self, *a, **k):
            pass

    async def go():
        ws, hub = FakeWs(), Hub()

        async def connect(url):
            return ws
        zw = ZWaveAdapter(hub, url="ws://x", connect=connect)
        task = asyncio.create_task(zw.run())
        for _ in range(50):
            await asyncio.sleep(0.01)
            if zw.state == "connected":
                break
        task.cancel()
        return ws, hub, zw
    ws, hub, zw = asyncio.run(go())
    assert [m["command"] for m in ws.sent] == ["set_api_schema", "start_listening"]
    assert ws.sent[0]["schemaVersion"] == 35
    assert "zwave:7" in hub.devices and zw.state == "connected"


# --------------------------------------------------------------------------- Matter

MATTER_BULB = {"node_id": 4, "available": True, "is_bridge": False, "attributes": {
    "0/40/1": "Nanoleaf", "0/40/3": "Essentials A19", "0/40/5": "",
    "1/29/0": [{"0": 269, "1": 1}],
    "1/6/0": True, "1/8/0": 127, "1/768/7": 250, "1/768/0": 0, "1/768/1": 0, "1/768/16394": 0x19,
    "1/768/16395": 153, "1/768/16396": 370}}
MATTER_BRIDGE = {"node_id": 5, "available": True, "is_bridge": True, "attributes": {
    "0/40/1": "Aqara", "0/40/3": "Hub M2",
    "2/57/5": "Hallway motion", "2/57/1": "Aqara", "2/1030/0": 1, "2/47/12": 180,
    "3/57/5": "Back door", "3/69/0": True, "3/29/0": [{"0": 21, "1": 1}],
    "4/57/5": "Basement leak", "4/69/0": False, "4/29/0": [{"0": 67, "1": 1}]}}
MATTER_LOCK = {"node_id": 6, "available": True, "attributes": {"0/40/1": "Yale", "0/40/3": "Assure Lock 2",
                                                               "1/257/0": 1, "1/47/12": 150}}


class FakeMatterRpc:
    def __init__(self, node=None):
        self.calls = []
        self.node = node

    async def call(self, command, **args):
        self.calls.append((command, args))
        if command == "commission_with_code":
            return self.node
        return None


def test_matter_clusters_recognised():
    caps, where = map_endpoints(MATTER_BULB["attributes"], [1])
    assert set(caps) == {"power", "brightness", "color_temp", "color"}
    st = read_state(MATTER_BULB["attributes"], where)
    assert st["power"] is True and st["brightness"] == 50 and st["color_temp"] == 4000
    cmds = commands_for(where, MATTER_BULB["attributes"], 4, {"brightness": 100, "power": False})
    assert cmds[0] == ("device_command", {"node_id": 4, "endpoint_id": 1, "cluster_id": 8, "command_name": "MoveToLevelWithOnOff",
                                          "payload": {"level": 254, "transitionTime": 0, "optionsMask": 0, "optionsOverride": 0}})
    assert cmds[1][1]["command_name"] == "Off"
    caps, where = map_endpoints(MATTER_LOCK["attributes"], [1])
    cmd = commands_for(where, MATTER_LOCK["attributes"], 6, {"lock": "unlocked"})[0][1]
    assert cmd["command_name"] == "UnlockDoor" and cmd["timed_request_timeout_ms"] == 10000


def test_matter_bridge_and_events(client, home):
    m = MatterAdapter(home, connect=None)
    home.add_adapter(m)
    m.rpc, m.state = FakeMatterRpc(), "connected"
    m.load_nodes([MATTER_BULB, MATTER_BRIDGE, MATTER_LOCK])
    devs = {d["id"]: d for d in client.get("/api/v1/home").json()["devices"]}
    assert devs["matter:5-2"]["name"] == "Hallway motion" and devs["matter:5-2"]["state"] == {"motion": True, "battery": 90}
    assert devs["matter:5-3"]["state"] == {"contact": False}             # contact made = closed
    assert devs["matter:5-4"]["kind"] == "sensor" and "leak" in devs["matter:5-4"]["caps"]
    assert devs["matter:4"]["name"] == "Essentials A19" and devs["matter:4"]["kind"] == "light"
    assert devs["matter:6"]["state"]["lock"] == "locked"

    m.on_event({"event": "attribute_updated", "data": [5, "3/69/0", False]})
    assert client.get("/api/v1/home/devices/matter:5-3").json()["state"]["contact"] is True

    r = client.post("/api/v1/home/pair/matter", json={"code": "not a code"})
    assert r.status_code == 502 and "Matter code" in r.json()["detail"]
    m.rpc.node = {"node_id": 8, "available": True, "attributes": {"0/40/3": "Eve Energy", "1/6/0": False, "1/144/8": 3200}}
    r = client.post("/api/v1/home/pair/matter", json={"code": "3497-011-2332"})
    assert r.json() == {"status": "added", "devices": ["matter:8"]}
    assert m.rpc.calls[-1] == ("commission_with_code", {"code": "34970112332", "network_only": False, "timeout": 180})
    eve = client.get("/api/v1/home/devices/matter:8").json()
    assert eve["kind"] == "plug" and eve["state"] == {"power": False, "power_w": 3.2}


# --------------------------------------------------------------------------- Bluetooth

def test_bthome_decoding():
    # BTHome v2 spec example: temperature 25.00 °C, humidity 50.55 %
    assert parse_bthome(bytes.fromhex("40 02 c4 09 03 bf 13")) == {"temperature": 25.0, "humidity": 50.55}
    assert parse_bthome(bytes.fromhex("40 00 07 01 5d 21 01 2d 01")) == {"battery": 93, "motion": True, "contact": True}
    assert parse_bthome(bytes.fromhex("40 3a 02")) == {"button": "double_press"}
    assert parse_bthome(bytes.fromhex("41 02 c4 09")) is None                # encrypted
    assert parse_bthome(bytes.fromhex("40 02 c4 09 f0 01 02 03 c4 09")) == {"temperature": 25.0}   # stops at unknown


def bt_device(address, name, **kw):
    return {"path": "/x/" + address, "address": address, "name": name, "kind": "other", "sound": False, "beacon": False, "paired": False,
            "connected": False, "signal": -60, "battery": None, **kw}


class FakeBlueZ:
    """The same calls as home/bluez.py; tests/test_bluetooth.py checks the real one."""

    def __init__(self):
        self.calls = []
        self.list = [bt_device("11:22:33:44:55:66", "WH-1000XM5", kind="speaker", sound=True, paired=True, battery=80)]

    async def devices(self):
        return [dict(d) for d in self.list]

    async def search(self, seconds, heard):
        heard([bt_device("77:88:99:AA:BB:CC", "JBL Flip 6", kind="speaker", sound=True), bt_device("12:34:56:78:9A:BC", "")])
        return [bt_device("77:88:99:AA:BB:CC", "JBL Flip 6", kind="speaker", sound=True), bt_device("12:34:56:78:9A:BC", "")]

    async def pair(self, address):
        self.calls.append(("pair", address))
        if address.startswith("00"):
            raise BlueZError("It turned the pairing down", "org.bluez.Error.AuthenticationFailed")
        self.list.append(bt_device(address, "JBL Flip 6", kind="speaker", sound=True, paired=True, connected=True))
        return self.list[-1]

    async def connect(self, address):
        self.calls.append(("connect", address))
        next(d for d in self.list if d["address"] == address)["connected"] = True


def test_bluetooth_peripherals_and_sensors(client, home):
    bz = FakeBlueZ()
    bt = BluetoothAdapter(home, bluez=bz)
    home.add_adapter(bt)
    bt.state = "connected"
    client.portal.call(bt.refresh)
    hp = client.get("/api/v1/home/devices/bluetooth:11:22:33:44:55:66").json()
    assert hp["kind"] == "speaker" and hp["state"] == {"connected": False, "battery": 80}

    r = client.post("/api/v1/home/devices/bluetooth:11:22:33:44:55:66/set", json={"changes": {"connected": True}})
    assert r.status_code == 200 and ("connect", "11:22:33:44:55:66") in bz.calls

    r = client.post("/api/v1/home/pair/bluetooth", json={"scan": True, "seconds": 5})
    assert [(d["address"], d["name"]) for d in r.json()["nearby"]] == [("77:88:99:AA:BB:CC", "JBL Flip 6")]   # unnamed one hidden
    r = client.post("/api/v1/home/pair/bluetooth", json={"address": "77:88:99:aa:bb:cc"})
    assert r.json()["status"] == "added" and ("pair", "77:88:99:AA:BB:CC") in bz.calls

    # Settings > Bluetooth shows the same, and says why something failed
    s = client.get("/api/v1/system/bluetooth").json()
    assert s["ready"] and [d["name"] for d in s["paired"]] == ["WH-1000XM5", "JBL Flip 6"] and s["nearby"] == []
    r = client.post("/api/v1/system/bluetooth/pair", json={"address": "00:88:99:aa:bb:cc"})
    assert r.status_code == 409 and "turned the pairing down" in r.json()["detail"] and "AuthenticationFailed" in r.json()["detail"]
    assert client.post("/api/v1/system/bluetooth/pair", json={"address": "; rm"}).status_code == 422

    # A BTHome sensor nearby is offered, not added: it might be the neighbour's.
    class Dev:
        address = "a4:c1:38:00:11:22"
        name = "ATC_001122"

    class Adv:
        local_name = "ATC_001122"
        service_data = {"0000fcd2-0000-1000-8000-00805f9b34fb": bytes.fromhex("40 02 c4 09 03 bf 13")}
    bt.on_advertisement(Dev(), Adv())
    assert not home.has("bluetooth:A4:C1:38:00:11:22")
    found = client.get("/api/v1/home/discovered").json()
    assert found[0]["features"] == ["Temperature", "Humidity"]
    assert client.post("/api/v1/home/discovered/bluetooth:A4:C1:38:00:11:22/add").status_code == 200
    Adv.service_data = {"0000fcd2-0000-1000-8000-00805f9b34fb": bytes.fromhex("40 02 d0 07")}
    bt.on_advertisement(Dev(), Adv())
    assert client.get("/api/v1/home/devices/bluetooth:A4:C1:38:00:11:22").json()["state"]["temperature"] == 20.0
    client.portal.call(bt.refresh)                  # a paired-list refresh mustn't drop BTHome sensors
    assert home.has("bluetooth:A4:C1:38:00:11:22")


# --------------------------------------------------------------------------- Wi-Fi

SHELLY_STATUS = {"switch:0": {"id": 0, "output": False, "apower": 0.0, "aenergy": {"total": 1520.4}, "temperature": {"tC": 40}},
                 "sys": {}, "wifi": {}}


def test_shelly_and_wled(client, home, upstream):
    sent = []

    def shelly(req: httpx.Request):
        if req.url.path == "/rpc/Shelly.GetDeviceInfo":
            return httpx.Response(200, json={"id": "shellyplugus-a1b2c3", "model": "SNPL-00116US", "app": "PlugUS", "name": None})
        if req.url.path == "/rpc/Shelly.GetStatus":
            return httpx.Response(200, json=SHELLY_STATUS)
        if req.url.path == "/rpc":
            sent.append(json.loads(req.content))
            return httpx.Response(200, json={"id": 1, "result": {"was_on": False}})
        return httpx.Response(404)

    def wled(req: httpx.Request):
        if req.url.path == "/json":
            return httpx.Response(200, json={"state": {"on": True, "bri": 128, "seg": [{"col": [[255, 0, 0]]}]},
                                             "info": {"name": "Desk strip", "mac": "a0b1c2d3e4f5", "leds": {"count": 60}}})
        if req.url.path == "/json/state":
            sent.append(json.loads(req.content))
            return httpx.Response(200, json={"success": True})
        return httpx.Response(404)

    upstream.on("192.168.1.40", shelly)
    upstream.on("192.168.1.41", wled)
    upstream.on("192.168.1.42", lambda r: httpx.Response(404))
    lan = LanAdapter(home, client.app.state.core.http)
    home.add_adapter(lan)
    lan.state = "connected"

    r = client.post("/api/v1/home/pair/wifi", json={"host": "192.168.1.40"})
    assert r.json() == {"status": "added", "devices": ["wifi:shelly-shellyplugus-a1b2c3"]}
    plug = client.get("/api/v1/home/devices/wifi:shelly-shellyplugus-a1b2c3").json()
    assert plug["kind"] == "plug" and plug["state"] == {"power": False, "power_w": 0.0, "energy_kwh": 1.52}
    client.post("/api/v1/home/devices/wifi:shelly-shellyplugus-a1b2c3/set", json={"changes": {"power": True}})
    assert sent[-1] == {"id": 1, "method": "Switch.Set", "params": {"id": 0, "on": True}}

    client.post("/api/v1/home/pair/wifi", json={"host": "192.168.1.41"})
    strip = client.get("/api/v1/home/devices/wifi:wled-a0b1c2d3e4f5").json()
    assert strip["state"] == {"power": True, "brightness": 50, "color": "#ff0000"}
    client.post("/api/v1/home/devices/wifi:wled-a0b1c2d3e4f5/set", json={"changes": {"color": "#00FF00"}})
    assert sent[-1] == {"seg": [{"col": [[0, 255, 0]]}]}

    assert client.post("/api/v1/home/pair/wifi", json={"host": "192.168.1.42"}).status_code == 502
    r = client.post("/api/v1/home/pair/wifi", json={"host": "8.8.8.8"})      # only the home network
    assert r.status_code == 502 and "home network" in r.json()["detail"]
    assert shelly_caps({"cover:0": {"current_pos": 30}})[0].keys() == {"position", "cover"}
    assert wled_body({"brightness": 100}) == {"bri": 255, "on": True}


def test_lan_discovery_guidance(client, home):
    lan = LanAdapter(home, client.app.state.core.http)
    home.add_adapter(lan)
    client.portal.call(lan.on_service, "_hue._tcp.local.", "Hue Bridge - 1A2B3C._hue._tcp.local.", "192.168.1.9", {})
    found = client.get("/api/v1/home/discovered").json()
    assert found[0]["model"] == "Philips Hue Bridge" and "Matter" in found[0]["note"] and not found[0]["addable"]
    assert client.post(f"/api/v1/home/discovered/{found[0]['id']}/add").status_code == 400


# --------------------------------------------------------------------------- hub: rooms, locks, scenes, automations

def add_test_devices(home):
    t = EchoAdapter(home)
    home.add_adapter(t)
    rooms = {r["name"]: r["id"] for r in home.rooms()}
    for nid, name, caps, room in [
        ("lamp", "Floor lamp", ["power", "brightness", "color", "color_temp"], "Living room"),
        ("ceiling", "Ceiling light", ["power", "brightness"], "Living room"),
        ("k1", "Pendant", ["power", "brightness"], "Kitchen"),
        ("k2", "Under-cabinet strip", ["power", "brightness", "color"], "Kitchen"),
        ("front", "Front door", ["lock", "battery"], "Hallway"),
        ("pir", "Hall motion", ["motion"], "Hallway"),
        ("thermo", "Thermostat", ["temperature", "target_temp", "mode"], "Living room"),
        ("blinds", "Bedroom blinds", ["position", "cover"], "Bedroom"),
    ]:
        home.upsert(DeviceInfo("test", nid, name, {c: cap(c) for c in caps}))
        home.edit(f"test:{nid}", room_id=rooms[room])
    home.update_state("test:front", {"lock": "locked"})
    return t


def test_rooms_names_and_permissions(client, home):
    add_test_devices(home)
    r = client.patch("/api/v1/home/devices/test:lamp", json={"name": "Reading lamp", "favorite": True})
    assert r.json()["name"] == "Reading lamp" and r.json()["favorite"]
    room = client.post("/api/v1/home/rooms", json={"name": "Office"}).json()
    client.patch("/api/v1/home/devices/test:lamp", json={"room_id": room["id"]})
    assert client.get("/api/v1/home/devices/test:lamp").json()["room"] == "Office"
    assert client.post("/api/v1/home/rooms", json={"name": "office"}).status_code == 409
    client.delete(f"/api/v1/home/rooms/{room['id']}")
    assert client.get("/api/v1/home/devices/test:lamp").json()["room"] is None

    kid = as_user(client, "Sam", "child")
    assert client.post("/api/v1/home/devices/test:k1/set", json={"changes": {"power": True}}, headers=kid).status_code == 200
    r = client.post("/api/v1/home/devices/test:front/set", json={"changes": {"lock": "unlocked"}, "pin": "5678"}, headers=kid)
    assert r.status_code == 403
    assert client.patch("/api/v1/home/devices/test:k1", json={"name": "x"}, headers=kid).status_code == 403
    guest = as_user(client, "Visitor", "guest", pin="2468")
    assert client.get("/api/v1/home", headers=guest).status_code == 200
    assert client.post("/api/v1/home/devices/test:k1/set", json={"changes": {"power": False}}, headers=guest).status_code == 403


def test_unlock_needs_pin(client, home):
    t = add_test_devices(home)
    r = client.post("/api/v1/home/devices/test:front/set", json={"changes": {"lock": "unlocked"}})
    assert r.status_code == 428
    r = client.post("/api/v1/home/devices/test:front/set", json={"changes": {"lock": "unlocked"}, "pin": "0000"})
    assert r.status_code == 401 and not t.sent
    r = client.post("/api/v1/home/devices/test:front/set", json={"changes": {"lock": "unlocked"}, "pin": "1234"})
    assert r.status_code == 200 and t.sent[-1] == ("front", {"lock": "unlocked"})
    assert client.post("/api/v1/home/devices/test:front/set", json={"changes": {"lock": "locked"}}).status_code == 200


def test_scenes(client, home):
    t = add_test_devices(home)
    r = client.post("/api/v1/home/scenes", json={"name": "Movie night", "actions": [
        {"device": "test:lamp", "changes": {"brightness": 15, "color": "#FF8800"}},
        {"device": "test:ceiling", "changes": {"power": False}},
        {"device": "test:front", "changes": {"lock": "locked"}}]})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert client.post("/api/v1/home/scenes", json={"name": "Bad", "actions": [
        {"device": "test:front", "changes": {"lock": "unlocked"}}]}).status_code == 400   # never unlock
    assert client.post(f"/api/v1/home/scenes/{sid}/activate").json() == {"scene": "Movie night", "errors": []}
    assert ("lamp", {"brightness": 15, "color": "#ff8800", "power": True}) in t.sent
    # Save the room as it is now
    home.update_state("test:k1", {"power": True, "brightness": 70})
    r = client.post("/api/v1/home/scenes", json={"name": "Cooking", "from_devices": ["test:k1", "test:pir"]})
    assert r.json()["actions"] == [{"type": "set", "device": "test:k1", "changes": {"power": True, "brightness": 70}}]


def test_automations_fire(client, home):
    t = add_test_devices(home)
    r = client.post("/api/v1/home/automations", json={
        "name": "Hall light on motion", "trigger": {"type": "device", "device": "test:pir", "cap": "motion", "op": "eq", "value": True},
        "actions": [{"type": "set", "device": "test:k1", "changes": {"power": True}}, {"type": "notify", "title": "Motion in the hall"}]})
    assert r.status_code == 201, r.text
    client.post("/api/v1/home/automations", json={
        "name": "Lock up at night", "trigger": {"type": "time", "at": "22:30"},
        "actions": [{"type": "set", "device": "test:front", "changes": {"lock": "locked"}}]})
    assert client.post("/api/v1/home/automations", json={
        "name": "Bad", "trigger": {"type": "time", "at": "07:00"},
        "actions": [{"type": "set", "device": "test:front", "changes": {"lock": "unlocked"}}]}).status_code == 400

    async def motion():
        home.update_state("test:pir", {"motion": True})
        await asyncio.sleep(0.05)
        home.update_state("test:pir", {"motion": True})     # still true: not a new trigger
        await asyncio.sleep(0.05)
    client.portal.call(motion)
    assert t.sent.count(("k1", {"power": True})) == 1
    assert any(n["title"] == "Motion in the hall" for n in client.get("/api/v1/notifications").json())

    from datetime import datetime

    async def clock():
        home.check_time_triggers(datetime(2026, 12, 21, 22, 30, 5))
        home.check_time_triggers(datetime(2026, 12, 21, 22, 30, 20))    # same minute: once
        await asyncio.sleep(0.05)
    t.sent.clear()
    client.portal.call(clock)
    assert t.sent == [("front", {"lock": "locked"})]

    aid = client.get("/api/v1/home/automations").json()[0]["id"]
    client.patch(f"/api/v1/home/automations/{aid}", json={"enabled": False})
    t.sent.clear()

    async def again():
        home.update_state("test:pir", {"motion": False})
        home.update_state("test:pir", {"motion": True})
        await asyncio.sleep(0.05)
    client.portal.call(again)
    assert t.sent == []


def test_automation_conditions(client, home):
    add_test_devices(home)
    from datetime import datetime
    h = home
    assert h._conditions_ok([{"type": "time_between", "after": "22:00", "before": "06:00"}], datetime(2026, 1, 1, 23, 0))
    assert not h._conditions_ok([{"type": "time_between", "after": "22:00", "before": "06:00"}], datetime(2026, 1, 1, 12, 0))
    h.update_state("test:thermo", {"temperature": 17})
    assert h._conditions_ok([{"type": "device", "device": "test:thermo", "cap": "temperature", "op": "below", "value": 18}], datetime.now())


# --------------------------------------------------------------------------- voice

def say(client, text):
    r = client.post("/api/v1/assistant/message", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_voice_control(client, home):
    t = add_test_devices(home)
    assert say(client, "Turn off the kitchen lights")["reply"] == "Turned off Pendant and Under-cabinet strip."
    assert ("k1", {"power": False}) in t.sent and ("k2", {"power": False}) in t.sent
    say(client, "set the floor lamp to 30%")
    assert t.sent[-1] == ("lamp", {"brightness": 30, "power": True})
    say(client, "make the floor lamp warm white")
    assert t.sent[-1] == ("lamp", {"color_temp": 2700})
    say(client, "turn the floor lamp blue")
    assert t.sent[-1] == ("lamp", {"color": "#1f5bff"})
    assert "Set Thermostat to 21°" in say(client, "set the thermostat to 21 degrees")["reply"]
    say(client, "close the bedroom blinds")
    assert t.sent[-1] == ("blinds", {"cover": "close"})
    say(client, "set the bedroom blinds to 40%")
    assert t.sent[-1] == ("blinds", {"position": 40})
    n = len(t.sent)
    r = say(client, "unlock the front door")
    assert "can't unlock doors by voice" in r["reply"] and len(t.sent) == n
    assert say(client, "lock the front door")["reply"] == "Locking Front door."
    assert "couldn't find" in say(client, "turn on the garage heater")["reply"]
    assert say(client, "is the front door locked")["reply"].startswith("Front door: locked")
    home.update_state("test:thermo", {"temperature": 20.5})
    assert say(client, "what's the temperature in the living room")["reply"] == "Thermostat: 20.5°."
    client.post("/api/v1/home/scenes", json={"name": "Movie night", "actions": [{"device": "test:ceiling", "changes": {"power": False}}]})
    assert say(client, "movie night scene")["reply"] == "Movie night is on."
    kid = as_user(client, "Sam", "child")
    r = client.post("/api/v1/assistant/message", json={"text": "lock the front door"}, headers=kid)
    assert "isn't allowed" not in r.json()["reply"]          # children may lock…
    home.update_state("test:front", {"lock": "unlocked"})


# --------------------------------------------------------------------------- app icons

def test_official_icons_come_from_the_app(client, owner, upstream, tmp_path):
    page = '<html><head><link rel="manifest" href="/manifest.json"><link rel="apple-touch-icon" href="/a.png"></head></html>'
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64

    def spotify(req: httpx.Request):
        if req.url.path == "/":
            return httpx.Response(200, text=page)
        if req.url.path == "/manifest.json":
            return httpx.Response(200, json={"icons": [{"src": "/i/64.png", "sizes": "64x64"}, {"src": "/i/512.png", "sizes": "512x512"},
                                                       {"src": "/i/mono.png", "sizes": "1024x1024", "purpose": "monochrome"}]})
        if req.url.path == "/i/512.png":
            return httpx.Response(200, content=png, headers={"content-type": "image/png"})
        return httpx.Response(404)
    upstream.on("open.spotify.com", spotify)
    r = client.get("/api/v1/apps/spotify/icon")
    assert r.status_code == 200 and r.content == png
    n = len(upstream.calls)
    assert client.get("/api/v1/apps/spotify/icon").content == png and len(upstream.calls) == n   # cached
    assert client.get("/api/v1/apps/youtube/icon").status_code == 404     # unreachable: plain tile
    assert client.get("/api/v1/apps/cloak.home/icon").status_code == 404  # CLOAK's own apps are drawn by the theme
    apps = {a["id"]: a for a in client.get("/api/v1/apps").json()["cloak"]}
    assert apps["spotify"]["official_icon"] and not apps["cloak.home"]["official_icon"]
