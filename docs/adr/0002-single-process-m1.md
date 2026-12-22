# ADR 0002: One cloakd process in Milestone 1

**Decision.** All Milestone 1 modules run inside one `cloakd` process with an
in-process event bus. The planning document called for one systemd unit per service.

**Why.** Separate processes add an internal RPC layer, MQTT broker and per-service auth
before there is anything to isolate. Each module already owns its tables and
communicates through the bus and the module's Python API, so splitting later is
mechanical.

**When to revisit.** Milestone 4: device protocol services (Zigbee2MQTT, Z-Wave JS,
Matter) are separate processes by nature, and a crash in device handling must not take
down the calendar. At that point the bus moves to Mosquitto (same topic/payload shape)
and modules move into their own units.
