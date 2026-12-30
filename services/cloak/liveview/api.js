// Talks to CLOAK on this device. Nothing here goes anywhere else.
const BASE = location.origin + '/api/v1'; let token = '';
const kept = { get: () => { try { return sessionStorage.getItem('live') || ''; } catch (e) { return ''; } }, set: v => { try { sessionStorage.setItem('live', v); } catch (e) { } } };
export class Refused extends Error { constructor(m, status) { super(m); this.status = status; } }
async function call(method, path, body, raw) {
  let r; try { r = await fetch(BASE + path, { method, cache: path === '/live/house' ? 'default' : 'no-store', headers: { ...(token ? { Authorization: 'Bearer ' + token } : {}), ...(body && !(body instanceof Blob) ? { 'Content-Type': 'application/json' } : {}) }, body: body instanceof Blob ? body : body ? JSON.stringify(body) : undefined }); } catch (e) { throw new Refused('CLOAK isn’t answering. It may be restarting.', 0); }
  if (!r.ok) { let d = ''; try { d = (await r.json()).detail; } catch (e) { } if (r.status === 401 && token && path !== '/live/session') api.onSignedOut?.(); throw new Refused(typeof d === 'string' && d ? d : 'That didn’t work.', r.status); }
  return raw ? r : r.status === 204 ? null : r.json();
}
export const api = {
  get: p => call('GET', p), post: (p, b) => call('POST', p, b || {}), put: (p, b) => call('PUT', p, b), patch: (p, b) => call('PATCH', p, b), del: p => call('DELETE', p),
  bytes: async p => (await call('GET', p, null, true)).arrayBuffer(), blob: async p => (await call('GET', p, null, true)).blob(),
  // the address holds a code that works once; after that this window remembers its sign-in until it closes
  async signIn() { const t = /^#t=([\w-]+)$/.exec(location.hash); if (t) { history.replaceState(null, '', location.pathname); token = (await call('POST', '/live/session', { ticket: t[1] })).token; kept.set(token); } else token = kept.get(); if (!token) throw new Refused('Open Live Home from CLOAK.', 401); },
  stream(on, state) { let ws, stop = false, wait = 500; const open = () => { ws = new WebSocket(BASE.replace('http', 'ws') + '/live/stream?token=' + encodeURIComponent(token)); ws.onopen = () => { wait = 500; state(true); }; ws.onmessage = e => { const m = JSON.parse(e.data); on(m.topic, m.data); }; ws.onclose = e => { if (stop) return; if (e.code === 4401) return api.onSignedOut?.(); state(false); setTimeout(open, wait); wait = Math.min(8000, wait * 1.7); }; }; open(); return () => { stop = true; ws.close(); }; },
};
