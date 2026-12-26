"""A tiny Nostr relay for tests: passes ephemeral messages on, checks nothing, keeps nothing.
It can lose, repeat or tamper with messages, like a bad relay would."""
import json
import random

import websockets


class FakeRelay:
    def __init__(self, lose=0.0, repeat=False, tamper=False, deliver=True):
        self.lose, self.repeat, self.tamper, self.deliver = lose, repeat, tamper, deliver
        self.subs, self.seen, self.server = {}, [], None

    async def __aenter__(self):
        self.server = await websockets.serve(self.client, "127.0.0.1", 0, max_size=2 ** 20)
        self.url = f"ws://127.0.0.1:{self.server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *a):
        self.server.close()
        await self.server.wait_closed()

    async def client(self, ws):
        try:
            async for raw in ws:
                m = json.loads(raw)
                if m[0] == "REQ":
                    self.subs[ws] = (m[1], set(m[2]["#d"]))
                    await ws.send(json.dumps(["EOSE", m[1]]))
                elif m[0] == "EVENT":
                    await ws.send(json.dumps(["OK", m[1]["id"], True, ""]))
                    await self.publish(m[1])
        except websockets.ConnectionClosed:
            pass
        finally:
            self.subs.pop(ws, None)

    async def publish(self, ev):
        self.seen.append(ev)
        if not self.deliver or random.random() < self.lose:
            return
        out = [ev]
        if self.repeat:
            out.append(ev)
        if self.tamper:                       # a forged copy first, then the real one
            c = ev["content"]
            out.insert(0, {**ev, "content": c[:40] + ("A" if c[40] != "A" else "B") + c[41:]})
        for ws, (name, boxes) in list(self.subs.items()):
            if ev["tags"][0][1] in boxes:
                for e in out:
                    try:
                        await ws.send(json.dumps(["EVENT", name, e]))
                    except websockets.ConnectionClosed:
                        pass
