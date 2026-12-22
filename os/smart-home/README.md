# CLOAK HOME: smart-device support

CLOAK controls devices itself (`services/cloak/modules/home.py`). Each radio
protocol is handled by a proven open-source service running on the hub, and
cloakd talks to it locally:

| Protocol | Service on the hub | Hardware | How devices are added |
|---|---|---|---|
| Matter (Wi-Fi, Ethernet, Thread) | OHF matter.js server, ws://127.0.0.1:5580 | none (Thread needs a border router) | 11-digit setup code |
| Zigbee | Zigbee2MQTT + Mosquitto (localhost only) | USB Zigbee adapter | "Start listening", then reset the device |
| Z-Wave | Z-Wave JS Server, ws://127.0.0.1:3000 | USB Z-Wave stick | "Start listening", press its button; S2 asks for 5 digits |
| Bluetooth | BlueZ (bluetoothctl) + passive BTHome listening | Pi 5 built-in | Search and pair; BTHome sensors are offered automatically |
| Wi-Fi | built in (mDNS discovery) | none | Shelly Gen2+ and WLED found automatically or by IP |

Features are recognised from what each device reports (Zigbee2MQTT "exposes",
Z-Wave command classes, Matter clusters, BTHome objects, Shelly components), so
CLOAK doesn't need a list of models.

Install: `sudo os/smart-home/install-smart-home.sh` on the device, or build the
image with `--with-smart-home`. Zigbee and Z-Wave start by themselves when their
stick is plugged in (`/usr/lib/cloak/radio-run`, udev rule `80-cloak-radios`).
Override detection in `/etc/cloak/radios.conf`.

Safety rules (enforced in cloakd, not the adapters): unlocking needs the
person's PIN and the home:locks permission; voice, scenes and automations can
lock but never unlock; devices found nearby that might be a neighbour's
(Bluetooth sensors, Wi-Fi devices) wait for someone to add them.

**Thread:** Matter-over-Thread devices also need a Thread border router (an
Apple TV 4K / HomePod mini, Google Nest Hub, Echo 4th gen, or a Thread USB
dongle with OpenThread). Adding them through Apple Home or Google Home first,
then sharing to CLOAK with a pairing code, always works. OpenThread Border
Router isn't packaged in Debian; running one on the hub is a later milestone.

**Not supported generically:** Bluetooth gadgets with private app-only
protocols, HomeKit-only accessories, and cloud-only Wi-Fi devices. CLOAK says
so when it finds them and suggests the Matter route where one exists.

Status: written and tested against protocol fakes; NOT YET RUN with real
radios. See DEVELOPMENT_STATUS.md.
