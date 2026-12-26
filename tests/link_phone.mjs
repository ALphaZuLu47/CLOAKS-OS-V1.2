// The real phone code (companion/link.js) in Node, driven by test_link.py over stdin/stdout.
import readline from 'node:readline';
globalThis.CLOAK_TEST_RELAYS = true;
const { pair, Link } = await import('../services/cloak/companion/link.js');
const urls = JSON.parse(process.argv[2]), say = o => console.log(JSON.stringify(o));
let link = null, stop = false;
for await (const line of readline.createInterface({ input: process.stdin })) {
  const c = JSON.parse(line);
  (async () => {
    try {
      if (c.do === 'pair') { const id = await pair(c.code, { name: "Alex's iPhone", platform: 'ios' }, { relays: urls, onCheck: n => say({ check: n }), stop: () => stop });
        id.relays = c.use || id.relays; link = new Link(id, { all: urls, onEvent: e => say({ event: e }) }); say({ id: c.id, ok: { phone_id: id.phone_id, user: id.user, extractable: id.key.privateKey.extractable } }); }
      else if (c.do === 'ask') say({ id: c.id, ok: await link.ask(c.q, c.rid ? Uint8Array.from(Buffer.from(c.rid, 'hex')) : undefined) });
      else if (c.do === 'reopen') { link.close(); say({ id: c.id, ok: true }); }
      else if (c.do === 'quit') process.exit(0);
    } catch (e) { say({ id: c.id, error: e.message }); }
  })();
}
