"""CLOAK Link: how phones reach CLOAK from anywhere, with nothing to set up.

CLOAK and the phone both connect *outwards* to a few free public message relays and
leave sealed messages for each other there. No port is opened on the router, there is
no account and no server to look after, and a relay that disappears is replaced by the
next one in the list.

  noise.py    the encryption: the Noise Protocol Framework (as used by WireGuard and WhatsApp)
  relays.py   the relays: connecting, checking that they really deliver, replacing dead ones
  hub.py      CLOAK's end: pairing, approval on the screen, sessions, requests

The relays are never trusted. See SECURITY.md, "Phones away from home".
"""
