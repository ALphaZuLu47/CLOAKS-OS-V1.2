// The phone's end of CLOAK Link. The other end, and how it all works: services/cloak/link/hub.py
// Everything secret happens here and in CLOAK; the relays in between only carry sealed messages.
import { schnorr, utils as secp } from './secp256k1.js';
import { RELAYS } from './relays.js';

const C = globalThis.crypto.subtle, KIND = 22876, PUB = 65, HEAD = 15, PAD = 256, PART = 20000;
const REQ = 0, RES = 1, EVENT = 2;
const te = new TextEncoder(), td = new TextDecoder();
const rand = n => crypto.getRandomValues(new Uint8Array(n));
const cat = (...a) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let i = 0; for (const x of a) { o.set(x, i); i += x.length; } return o; };
const hex = b => Array.from(b, x => x.toString(16).padStart(2, '0')).join('');
export const unhex = s => Uint8Array.from(s.match(/../g) || [], x => parseInt(x, 16));
const b64 = b => { let s = ''; for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode(...b.subarray(i, i + 8192)); return btoa(s); };
const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
const sleep = ms => new Promise(r => setTimeout(r, ms));

const sha = async d => new Uint8Array(await C.digest('SHA-256', d));
async function hmac(key, data) {
  const k = await C.importKey('raw', key, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return new Uint8Array(await C.sign('HMAC', k, data));
}
async function hkdf(ck, data, n) {
  const tmp = await hmac(ck, data), out = []; let last = new Uint8Array(0);
  for (let i = 1; i <= n; i++) { last = await hmac(tmp, cat(last, [i])); out.push(last); }
  return out;
}
const iv = n => { const b = new Uint8Array(12); new DataView(b.buffer).setBigUint64(4, BigInt(n)); return b; };
const aes = k => C.importKey('raw', k, 'AES-GCM', false, ['encrypt', 'decrypt']);
const derive = (key, label) => hmac(key, te.encode('CLOAK link 1 ' + label));

// ---- Noise (see services/cloak/link/noise.py) ------------------------------------------------
const CURVE = { name: 'ECDH', namedCurve: 'P-256' };
// "false": the private key can be used by this app but never read out of the browser
export const newKey = () => C.generateKey(CURVE, false, ['deriveBits']);
const rawPub = async pair => new Uint8Array(await C.exportKey('raw', pair.publicKey));
const PATTERNS = {
  XXpsk0: [[], [['psk', 'e'], ['e', 'ee', 's', 'es'], ['s', 'se']]],
  KKpsk0: [['i', 'r'], [['psk', 'e', 'es', 'ss'], ['e', 'ee', 'se']]],
};
export class Handshake {
  static async start(pattern, initiator, psk, s, rs, prologue, e) {
    const x = new Handshake(), name = te.encode(`Noise_${pattern}_P256_AESGCM_SHA256`), [pre, msgs] = PATTERNS[pattern];
    Object.assign(x, { initiator, psk, s, rs, msgs, step: 0, k: null, n: 0, e, re: null });
    x.h = name.length <= 32 ? cat(name, new Uint8Array(32 - name.length)) : await sha(name); x.ck = x.h;
    await x.mixHash(te.encode(prologue));
    for (const who of pre) await x.mixHash((who === 'i') === initiator ? await rawPub(s) : rs);
    return x;
  }
  async mixHash(d) { this.h = await sha(cat(this.h, d)); }
  async setKey(k) { this.k = await aes(k); this.n = 0; }
  async mixKey(d) { const [ck, k] = await hkdf(this.ck, d, 2); this.ck = ck; await this.setKey(k); }
  async mixPsk(d) { const [ck, t, k] = await hkdf(this.ck, d, 3); this.ck = ck; await this.mixHash(t); await this.setKey(k); }
  async seal(p) { const c = this.k ? new Uint8Array(await C.encrypt({ name: 'AES-GCM', iv: iv(this.n++), additionalData: this.h }, this.k, p)) : p; await this.mixHash(c); return c; }
  async open(c) { const p = this.k ? new Uint8Array(await C.decrypt({ name: 'AES-GCM', iv: iv(this.n++), additionalData: this.h }, this.k, c)) : c; await this.mixHash(c); return p; }
  async dh(t) {
    const [mine, theirs] = this.initiator ? t : [t[1], t[0]], raw = theirs === 'e' ? this.re : this.rs;
    const pub = await C.importKey('raw', raw, CURVE, false, []);
    await this.mixKey(new Uint8Array(await C.deriveBits({ name: 'ECDH', public: pub }, (mine === 'e' ? this.e : this.s).privateKey, 256)));
  }
  async write(payload = new Uint8Array(0)) {
    let out = new Uint8Array(0);
    for (const t of this.msgs[this.step]) {
      if (t === 'psk') await this.mixPsk(this.psk);
      else if (t === 'e') { this.e = this.e || await newKey(); const p = await rawPub(this.e); out = cat(out, p); await this.mixHash(p); await this.mixKey(p); }
      else if (t === 's') out = cat(out, await this.seal(await rawPub(this.s)));
      else await this.dh(t);
    }
    this.step++;
    return cat(out, await this.seal(payload));
  }
  async read(m) {
    for (const t of this.msgs[this.step]) {
      if (t === 'psk') await this.mixPsk(this.psk);
      else if (t === 'e') { this.re = m.slice(0, PUB); m = m.slice(PUB); await this.mixHash(this.re); await this.mixKey(this.re); }
      else if (t === 's') { this.rs = await this.open(m.slice(0, PUB + 16)); m = m.slice(PUB + 16); }
      else await this.dh(t);
    }
    this.step++;
    return this.open(m);
  }
  async split() { const [a, b] = await hkdf(this.ck, new Uint8Array(0), 2); return this.initiator ? [a, b] : [b, a]; }
}

// ---- addresses ----------------------------------------------------------------------------------
export const cleanCode = c => c.toUpperCase().replace(/[^0-9A-Z]/g, '').replace(/O/g, '0').replace(/[IL]/g, '1');
const day = () => Math.floor(Date.now() / 86400000);
const boxFor = async (psk, d) => hex((await derive(psk, 'box ' + d)).slice(0, 16));
const replyBox = async first => hex((await sha(cat(te.encode('CLOAK link 1 reply'), first.slice(0, PUB)))).slice(0, 16));

// ---- relays --------------------------------------------------------------------------------------
class Relays {
  constructor(first, onFrame) {
    this.socks = new Map(); this.onFrame = onFrame; this.box = null; this.closed = false; this.key = secp.randomSecretKey();
    this.pub = hex(schnorr.getPublicKey(this.key));
    for (const u of first) this.add(u);
    // None of the ones CLOAK last used answer? Then it has moved on to others in the list: try them all.
    this.wide = setTimeout(() => this.widen(), first.length ? 3500 : 0);
  }
  widen() { if (!this.closed && !this.heard) RELAYS.forEach(u => this.add(u)); }
  add(u) {
    if (this.closed || this.socks.has(u) || !/^wss:\/\/[a-z0-9.-]+(\/|$)/i.test(u) && !globalThis.CLOAK_TEST_RELAYS) return;
    let w; try { w = new WebSocket(u); } catch (_) { return; }
    const s = { u, w, open: false, at: 0 }; this.socks.set(u, s);
    w.onopen = () => { s.open = true; this.sub(s); (this.waiting || []).forEach(m => w.send(m)); };
    w.onmessage = e => { try { const m = JSON.parse(e.data); if (m[0] !== 'EVENT') return; const v = m[2], b = v.tags.find(t => t[0] === 'd');
      if (b && b[1] === this.box && v.content.length < 65536) this.onFrame(unb64(v.content), s); } catch (_) { /* not for us */ } };
    w.onclose = w.onerror = () => { s.open = false; if (this.socks.get(u) === s) { this.socks.delete(u); if (!this.closed && s.at) setTimeout(() => this.add(u), 2000); } };
  }
  sub(s) { if (this.box && s.open) s.w.send(JSON.stringify(['REQ', 'p', { kinds: [KIND], '#d': [this.box], limit: 0 }])); }
  listen(box) { this.box = box; for (const s of this.socks.values()) this.sub(s); }
  // everywhere: for finding each other. Otherwise the two relays that answered most recently.
  async send(box, frame, everywhere) {
    const tags = [['d', box]], now = Math.floor(Date.now() / 1000), content = b64(frame);
    const id = await sha(te.encode(JSON.stringify([0, this.pub, now, KIND, tags, content])));
    const m = JSON.stringify(['EVENT', { id: hex(id), pubkey: this.pub, created_at: now, kind: KIND, tags, content, sig: hex(await schnorr.signAsync(id, this.key)) }]);
    let to = [...this.socks.values()].filter(s => s.open);
    if (everywhere) { this.waiting = [m]; setTimeout(() => { if (this.waiting && this.waiting[0] === m) this.waiting = null; }, 15000); }
    else { const good = to.filter(s => s.at).sort((a, b) => b.at - a.at).slice(0, 2); if (good.length) to = good; }
    for (const s of to) try { s.w.send(m); } catch (_) { /* closing */ }
  }
  close() { this.closed = true; clearTimeout(this.wide); for (const s of this.socks.values()) { try { s.w.close(); } catch (_) { /* already */ } } this.socks.clear(); }
}

// ---- one conversation -----------------------------------------------------------------------------
class Session {
  constructor(relays, box, sid, keys) { Object.assign(this, { relays, box, sid, tx: keys[0], rx: keys[1], n: 0, seen: new Set(), calls: new Map(), parts: new Map(), onEvent: null }); }
  static async over(hs, relays, box) { const [a, b] = await hs.split(); return new Session(relays, box, hs.h.slice(0, 8), [await aes(a), await aes(b)]); }
  async seal(rid, data, everywhere) {
    const parts = Math.max(1, Math.ceil(data.length / PART));
    for (let i = 0; i < parts; i++) {
      const d = data.slice(i * PART, (i + 1) * PART), len = HEAD + d.length, p = new Uint8Array(Math.ceil(len / PAD) * PAD), v = new DataView(p.buffer);
      p.set(rid); v.setUint8(8, REQ); v.setUint16(9, i); v.setUint16(11, parts); v.setUint16(13, d.length); p.set(d, HEAD);
      const n = this.n++, head = new Uint8Array(17); head[0] = 2; head.set(this.sid, 1); new DataView(head.buffer).setBigUint64(9, BigInt(n));
      await this.relays.send(this.box, cat(head, new Uint8Array(await C.encrypt({ name: 'AES-GCM', iv: iv(n), additionalData: head }, this.tx, p))), everywhere);
    }
  }
  async take(f, s) {
    if (f[0] !== 2 || !same(f.slice(1, 9), this.sid)) return;
    const n = Number(new DataView(f.buffer, f.byteOffset).getBigUint64(9));
    if (this.seen.has(n)) { s.at = Date.now(); return; }
    let p; try { p = new Uint8Array(await C.decrypt({ name: 'AES-GCM', iv: iv(n), additionalData: f.slice(0, 17) }, this.rx, f.slice(17))); } catch (_) { return; }
    s.at = Date.now(); this.relays.heard = true;
    if (this.seen.has(n)) return; this.seen.add(n);
    const v = new DataView(p.buffer), rid = hex(p.slice(0, 8)), kind = p[8], i = v.getUint16(9), parts = v.getUint16(11), d = p.slice(HEAD, HEAD + v.getUint16(13));
    const got = this.parts.get(rid) || []; got[i] = d; this.parts.set(rid, got);
    for (let k = 0; k < parts; k++) if (!got[k]) return;
    this.parts.delete(rid); let m; try { m = JSON.parse(td.decode(cat(...got))); } catch (_) { return; }
    if (kind === EVENT) { if (this.onEvent) this.onEvent(m); } else if (kind === RES && this.calls.has(rid)) { this.calls.get(rid)(m); this.calls.delete(rid); }
  }
  // Ask, and ask again if nothing comes back. CLOAK recognises a repeat and won't do it twice.
  async ask(q, { rid = rand(8), tries = [2500, 4000, 6000] } = {}) {
    const id = hex(rid), data = te.encode(JSON.stringify(q));
    const answer = new Promise(r => this.calls.set(id, r));
    try { for (const [i, ms] of tries.entries()) { await this.seal(rid, data, i > 0); const a = await Promise.race([answer, sleep(ms)]); if (a) return a; } }
    finally { this.calls.delete(id); }
    throw new Error('offline');
  }
}

async function shake(relays, hs, box, { tries = 6, wait = 2500 } = {}) {
  const hid = rand(8), first = await hs.write(); relays.listen(await replyBox(first));
  let got; const answer = new Promise(r => { got = r; });
  relays.onFrame = async (f, s) => {
    if (f[0] !== 1 || f[9] !== 1 || !same(f.slice(1, 9), hid)) return;
    const h = Object.assign(new Handshake(), hs);          // a forged answer must not spoil the real one
    try { await h.read(f.slice(10)); } catch (_) { return; }
    got([h, s]);
  };
  for (let i = 0; i < tries; i++) {
    await relays.send(box, cat([1], hid, [0], first), true);
    const a = await Promise.race([answer, sleep(wait)]);
    if (a) { Object.assign(hs, a[0]); a[1].at = Date.now(); relays.heard = true; return hid; }
  }
  throw new Error('offline');
}
const PROLOGUE = 'CLOAK link 1';

// ---- pairing: scan the code, then wait for "Allow" on the CLOAK screen --------------------------------
export async function pair(code, me, { onCheck = () => {}, relays: urls = RELAYS, stop = () => false } = {}) {
  const c = te.encode(cleanCode(code)); if (c.length !== 20) throw new Error('That code isn\u2019t complete. It has 20 letters and numbers.');
  const key = await newKey(), box = hex((await derive(c, 'pair box')).slice(0, 16));
  const hs = await Handshake.start('XXpsk0', true, await derive(c, 'pair key'), key, null, PROLOGUE), relays = new Relays(urls, () => {});
  try {
    let hid; try { hid = await shake(relays, hs, box); } catch (_) { throw new Error('No answer from CLOAK. Check the code, or show a new one and try again.'); }
    const last = cat([1], hid, [2], await hs.write(te.encode(JSON.stringify(me)))), s = await Session.over(hs, relays, box);
    relays.onFrame = (f, r) => s.take(f, r);
    onCheck(String(new DataView((await derive(hs.h, 'check')).buffer).getUint32(0) % 1000000).padStart(6, '0'));
    let heard = false;
    for (const end = Date.now() + 600000; Date.now() < end && !stop();) {
      if (!heard) await relays.send(box, last, true);
      let a; try { a = await s.ask({ m: 'LINK', p: 'status' }, { tries: [3000] }); } catch (_) { continue; }
      heard = true;
      if (a.b.state === 'approved') return { phone_id: a.b.phone_id, psk: unhex(a.b.key), key, cloak: hs.rs, relays: a.b.relays, user: a.b.user };
      if (a.b.state === 'denied') throw new Error('CLOAK said no to this phone.');
      await sleep(1500);
    }
    throw new Error('Nobody tapped Allow on CLOAK in time. Show a new code and try again.');
  } finally { relays.close(); }
}

// ---- staying connected -----------------------------------------------------------------------------------
export class Link {
  constructor(id, { onEvent = () => {}, onRelays = () => {}, all } = {}) { Object.assign(this, { id, onEvent, onRelays, all, s: null, opening: null }); }
  async open() {
    if (this.s) return this.s;
    return this.opening = this.opening || (async () => {
      const relays = new Relays(this.id.relays && this.id.relays.length ? this.id.relays : this.all || RELAYS, () => {}), box = await boxFor(this.id.psk, day());
      try {
        const hs = await Handshake.start('KKpsk0', true, this.id.psk, this.id.key, this.id.cloak, PROLOGUE);
        await shake(relays, hs, box, { tries: 5 });
        const s = await Session.over(hs, relays, box); relays.onFrame = (f, r) => s.take(f, r); s.onEvent = m => this.onEvent(m);
        this.s = s; this.keep = setInterval(() => this.ping(), 25000); this.ping(); return s;
      } catch (e) { relays.close(); throw e; } finally { this.opening = null; }
    })();
  }
  async ping() { try { const a = await this.s.ask({ m: 'LINK', p: 'hello' }, { tries: [4000, 4000] }); if (a.b.relays && a.b.relays.length) this.onRelays(a.b.relays); } catch (_) { this.close(); } }
  close() { clearInterval(this.keep); if (this.s) this.s.relays.close(); this.s = null; }
  // rid: keep the same one when sending a saved change again later
  async ask(q, rid = rand(8)) {
    for (const again of [true, false]) {
      const s = await this.open();
      try { return await s.ask(q, { rid }); } catch (e) { if (this.s === s) this.close(); if (!again) throw e; }
    }
  }
}
export const newId = () => hex(rand(8));

// ---- where the phone keeps its keys ---------------------------------------------------------------------------
const db = () => new Promise((ok, no) => { const r = indexedDB.open('cloak', 1); r.onupgradeneeded = () => r.result.createObjectStore('keys'); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
const run = async (mode, f) => { const d = await db(); return new Promise((ok, no) => { const t = d.transaction('keys', mode), r = f(t.objectStore('keys')); t.oncomplete = () => { d.close(); ok(r.result); }; t.onerror = t.onabort = () => { d.close(); no(t.error); }; }); };
export const store = { get: () => run('readonly', s => s.get('cloak')), set: v => run('readwrite', s => s.put(v, 'cloak')), clear: () => run('readwrite', s => s.delete('cloak')) };
