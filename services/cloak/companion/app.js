// ============================================================== CLOAK phone app
// Reaches CLOAK from anywhere through link.js: end-to-end encrypted, nothing to set up.
// (If cloakd itself serves this page, through a Cloudflare Tunnel or Tailscale, it uses
// plain HTTPS to that address instead.) Without a CLOAK it runs a demo.
import { Link, pair as linkPair, store, newId, unhex, cleanCode } from './link.js';
if (top !== self) throw new Error('CLOAK doesn\u2019t run inside other pages');
const MARK = `<defs> <linearGradient id="ms" x1="0" y1="0" x2="1" y2="0.35"> <stop offset="0" stop-color="#8f9197"/><stop offset="0.3" stop-color="#e9eaed"/><stop offset="0.5" stop-color="#ffffff"/> <stop offset="0.72" stop-color="#d4d5d9"/><stop offset="1" stop-color="#7d8086"/> </linearGradient> <linearGradient id="mf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#000" stop-opacity=".18"/><stop offset=".35" stop-color="#000" stop-opacity="0"/></linearGradient> </defs> <path fill="url(#ms)" d="M303 5 C410 55 530 225 598 440 C626 500 566 600 375 653 C450 575 535 495 538 440 C524 300 416 170 303 140 C190 170 82 300 68 440 C71 495 156 575 231 653 C40 600 -20 500 8 440 C76 225 196 55 303 5 Z"/> <path fill="url(#mf)" d="M303 5 C196 55 76 225 8 440 C1 470 116 575 231 653 C156 575 71 495 68 440 C82 300 190 170 303 140 Z"/>`;
const mark = w => `<svg class="mark" width="${w}" height="${Math.round(w * 660 / 656)}" viewBox="-25 0 656 660">${MARK}</svg>`;
const I = {
  home: '<path d="M3.5 11L12 4l8.5 7M6 9.5V20h12V9.5"/>', tasks: '<path d="M4 6.5l1.8 1.8L9 5M4 13.5l1.8 1.8L9 12M12 7h8M12 14h8M12 19.5h8M4.5 19.5h4"/>',
  bell: '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15zM10 20.5a2 2 0 0 0 4 0"/>', settings: '<circle cx="12" cy="12" r="3"/><path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M5.5 18.5l1.7-1.7M16.8 7.2l1.7-1.7"/>',
  plus: '<path d="M12 5v14M5 12h14"/>', check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', trash: '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/>',
  bulb: '<path d="M9 17.5h6M9.8 20.5h4.4M12 3.5a6 6 0 0 0-3.6 10.8c.6.5 1 1.3 1 2.1v1.1h5.2v-1.1c0-.8.4-1.6 1-2.1A6 6 0 0 0 12 3.5z"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>', cloud: '<path d="M7 18.5h10.5a4 4 0 0 0 .2-8 5.6 5.6 0 0 0-10.7 1.6A3.2 3.2 0 0 0 7 18.5z"/>',
  wifi: '<path d="M2.5 9a14 14 0 0 1 19 0M5.5 12.5a9.5 9.5 0 0 1 13 0M8.6 16a5 5 0 0 1 6.8 0"/>', cover: '<path d="M4 20V9l8-5 8 5v11M7 20v-8h10v8M7 14.5h10M7 17h10"/>', share: '<path d="M12 3v12M7 8l5-5 5 5M5 13v7h14v-7"/>',
};
const ic = (n, s = 22) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${I[n] || ''}</svg>`;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const COLORS = ['#E8705F', '#5B8DEF', '#3BB273', '#B68CF0', '#F2A33A', '#E86F9A'];
const LS = { get: k => { try { return JSON.parse(localStorage.getItem('cloak.' + k)); } catch (_) { return null; } }, set: (k, v) => { try { localStorage.setItem('cloak.' + k, JSON.stringify(v)); } catch (_) {} } };
const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1), isAndroid = /Android/.test(navigator.userAgent), standalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
let installEvt = null;   // Chrome on Android offers a real "Install app" prompt
addEventListener('beforeinstallprompt', e => { e.preventDefault(); installEvt = e; if (typeof render === 'function' && S.me) render(); });
addEventListener('appinstalled', () => { installEvt = null; });
const S = { link: null, pairing: null, wait: null, token: LS.get('token'), demo: LS.get('demo') === true, tab: (location.hash.slice(1) || 'home').split('?')[0], me: null, household: [], lists: [], tasks: [],
  alerts: [], home: null, weather: null, list: 'all', who: 'all', add: { list: null, who: null }, online: true, queue: LS.get('queue') || [], prefs: {}, push: false, sheet: null };
if (!['home', 'tasks', 'alerts', 'settings'].includes(S.tab)) S.tab = 'home';

// ---- talking to CLOAK (or the demo) ---------------------------------------
function answer(r) {
  if (r.gone) { signedOut(); throw new Error('This phone was removed from CLOAK'); }
  if (r.s >= 400) throw Object.assign(new Error((r.b && typeof r.b.detail === 'string' && r.b.detail) || 'CLOAK said no'), { status: r.s });
  return r.b;
}
async function api(method, path, body, rid) {
  if (S.demo) return Demo.api(method, path, body);
  if (S.link) { const r = await S.link.ask({ m: method, p: path, b: body }, rid ? unhex(rid) : undefined); return answer(r); }
  const r = await fetch('/api/v1' + path, { method, headers: { 'Content-Type': 'application/json', ...(S.token ? { Authorization: 'Bearer ' + S.token } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
  const d = r.status === 204 ? null : await r.json().catch(() => null);
  if (r.status === 401 && path !== '/companion/pair') { signedOut(); throw new Error('This phone was removed from CLOAK'); }
  if (!r.ok) throw Object.assign(new Error((d && d.detail) || 'CLOAK said no'), { status: r.status });
  return d;
}
// Changes made while CLOAK can't be reached are kept and sent when it's back.
async function send(method, path, body, optimistic) {
  if (optimistic) optimistic();
  const rid = newId();     // the same change sent again later isn't done twice
  try { const d = await api(method, path, body, rid); S.online = true; return d; }
  catch (e) { if (e.status) { toast(e.message); await load(); return null; } S.online = false;
    // Never switch lights or doors long after the tap: only lists and tasks wait
    if (!path.startsWith('/tasks')) { toast('Can\u2019t reach CLOAK right now, so nothing was changed.'); await load(); return null; }
    S.queue.push([method, path, body, rid]); LS.set('queue', S.queue); render(); return null; }
}
async function flush() { while (S.queue.length) { const [m, p, b, rid] = S.queue[0]; try { await api(m, p, b, rid); } catch (e) { if (!e.status) return; } S.queue.shift(); LS.set('queue', S.queue); } }
async function load() {
  try {
    await flush();
    const want = ['/companion/me', '/tasks/lists', '/tasks', '/notifications', '/home', '/weather'];
    let got;
    if (S.link && !S.demo) { const r = await S.link.ask({ batch: want.map(p => ({ p })) }); if (!r.batch) answer(r); got = r.batch.map((x, i) => i < 4 ? answer(x) : x.s < 400 ? x.b : null); }
    else got = await Promise.all(want.map((p, i) => i < 4 ? api('GET', p) : api('GET', p).catch(() => null)));
    const [me, lists, tasks, alerts, home, wx] = got;
    Object.assign(S, { me, household: me.household, prefs: me.prefs, lists, tasks, alerts, home, weather: wx, online: true });
    if (S.add.list == null && lists[0]) S.add.list = lists[0].id;
    LS.set('cache', { me, lists, tasks, alerts, home, weather: wx });
  } catch (e) { if (S.link || S.token || S.demo) { S.online = false; const c = LS.get('cache'); if (c && !S.me) Object.assign(S, c, { household: c.me.household, prefs: c.me.prefs }); } }
  render();
}
function signedOut() { if (S.link) { S.link.close(); S.link = null; store.clear().catch(() => {}); } S.token = null; for (const k of ['token', 'cache', 'queue', 'push']) LS.set(k, null); S.queue = []; S.push = false; S.me = null; render(); }
let again; const soon = () => { clearTimeout(again); again = setTimeout(() => { if (!document.hidden && !S.sheet && document.activeElement?.tagName !== 'INPUT') load(); }, 400); };
function connect(id) {
  S.link = new Link(id, { onEvent: e => { if (e.gone) { signedOut(); toast('This phone was removed from CLOAK'); } else if (e.changed) soon(); }, onRelays: r => { if (r.join() !== (id.relays || []).join()) { id.relays = r; store.set(id).catch(() => {}); } } });
}

// ---- notifications ---------------------------------------------------------
async function enablePush() {
  if (S.demo) { S.push = true; toast('Notifications on (demo)'); Demo.later(); return render(); }
  if (isIOS && !standalone) return openSheet('install');
  if (!('serviceWorker' in navigator) || !('PushManager' in window)) return toast('This browser can\u2019t receive notifications. On iPhone, add CLOAK to your Home Screen first.');
  const perm = await Notification.requestPermission(); if (perm !== 'granted') return toast('Notifications are blocked. Allow them in your phone\u2019s Settings › CLOAK.');
  const reg = await navigator.serviceWorker.ready, key = Uint8Array.from(atob(S.me.vapid_public_key.replace(/-/g, '+').replace(/_/g, '/') + '=='.slice(0, (4 - S.me.vapid_public_key.length % 4) % 4)), c => c.charCodeAt(0));
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
  await api('POST', '/companion/push', sub.toJSON()); S.push = true; LS.set('push', true); toast('Notifications are on'); render();
}

// ---- pairing ------------------------------------------------------------------
async function pairLink(code) {
  stopCam(); let stop = false; S.wait = { cancel: () => { stop = true; } }; render();
  try {
    const id = await linkPair(code, { name: isIOS ? (/iPad/.test(navigator.userAgent) ? 'iPad' : 'iPhone') : isAndroid ? 'Android phone' : 'Browser', platform: isIOS ? 'ios' : isAndroid ? 'android' : 'web' },
      { onCheck: n => { S.wait.check = n; render(); }, stop: () => stop });
    await store.set(id); navigator.storage?.persist?.().catch(() => {});
    S.wait = null; S.demo = false; LS.set('demo', false); connect(id); toast(`Connected as ${id.user}`); await load();
  } catch (e) { S.wait = null; if (!stop) toast(e.message); render(); }
}
async function pair(secret) {
  if (cleanCode(secret).length === 20) return pairLink(secret);
  const name = (isIOS ? 'iPhone' : /Android/.test(navigator.userAgent) ? 'Android phone' : 'Phone');
  try { const d = await api('POST', '/companion/pair', { secret, name, platform: isIOS ? 'ios' : /Android/.test(navigator.userAgent) ? 'android' : 'web' });
    S.token = d.token; LS.set('token', d.token); history.replaceState(null, '', location.pathname); toast(`Connected as ${d.user.name}`); await load();
    if (isIOS && !standalone) openSheet('install');
  } catch (e) { toast(e.message || 'Couldn\u2019t connect. Is this phone on the internet?'); render(); }
}

// ---- screens ---------------------------------------------------------------------
const user = id => S.household.find(u => u.id === id);
const av = (id, s = 30, act = '') => { const u = user(id); return u ? `<button class="av" ${act} style="width:${s}px;height:${s}px;background:${COLORS[(u.id - 1) % COLORS.length]}" title="${esc(u.name)}">${esc(u.name[0])}</button>` : `<button class="av none" ${act} style="width:${s}px;height:${s}px" title="Nobody">+</button>`; };
const greet = () => { const h = new Date().getHours(); return h < 5 ? 'Good night' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'; };
function vPair() {
  if (S.wait) return `<div class="pair">${mark(80)}${S.wait.check
    ? `<h2 style="margin:0">Does CLOAK show this number?</h2><div class="num">${S.wait.check.slice(0, 3)} ${S.wait.check.slice(3)}</div><div class="c2">If it does, tap <b>Allow</b> on the CLOAK screen.<br>If it doesn't, tap Don't allow there.</div>`
    : '<h2 style="margin:0">Finding your CLOAK…</h2><div class="spin"></div><div class="c2 sm">This can take a few seconds.</div>'}<button class="btn q" data-a="cancelPair">Cancel</button></div>`;
  if (S.cam) return `<div class="pair"><h2 style="margin:0">Point at the code on CLOAK</h2><div class="cam" id="cam"></div><button class="btn q" data-a="stopScan">Cancel</button></div>`;
  if (S.first) return `<div class="pair">${mark(90)}<h2 style="margin:0">First, put CLOAK on your Home Screen</h2>
    <div class="c2">iPhone keeps apps on the Home Screen separate from Safari, so connect from there.</div>
    <div class="steps"><div><b>1</b><span>Tap the Share button ${ic('share', 18)} in Safari.</span></div><div><b>2</b><span>Tap Add to Home Screen, then Add.</span></div><div><b>3</b><span>Open CLOAK from your Home Screen and tap Scan the code.</span></div></div>
    <button class="btn q" data-a="pairHere">Connect in Safari instead (no notifications)</button></div>`;
  return `<div class="pair">${mark(110)}<div class="word">CLOAK</div><div class="glow"></div>
    <h2 style="margin:12px 0 0">Connect to your CLOAK</h2>
    <div class="steps"><div><b>1</b><span>On CLOAK, open <b style="width:auto;height:auto;background:none;display:inline">Settings › Phones</b> and tap Show code.</span></div>
      <div><b>2</b><span>Tap Scan the code below and point this phone at the screen.</span></div><div><b>3</b><span>Tap Allow on CLOAK. This phone then stays connected, at home and away.</span></div></div>
    <button class="btn p w" data-a="scan">Scan the code</button>
    <details style="width:100%"><summary class="c2 sm" style="cursor:pointer">Can't scan? Type the code instead</summary><div class="row" style="margin-top:10px"><input class="fld" id="code" placeholder="XXXX-XXXX-XXXX-XXXX-XXXX" autocomplete="off" autocapitalize="characters" spellcheck="false"><button class="btn p" data-a="pairCode">Connect</button></div></details>
    ${standalone ? '' : `<button class="btn w" data-a="install">${ic('share', 18)} How to install the app</button>`}
    <button class="btn q" data-a="demo">Try the demo</button></div>`;
}
const isOpen = d => d.state.position != null ? d.state.position > 0 : d.state.cover === 'open' || d.state.contact === true;
function vHome() {
  const h = S.home, wx = S.weather, devs = h ? h.devices.filter(d => d.caps.power || d.caps.lock || d.kind === 'cover').sort((a, b) => b.favorite - a.favorite).slice(0, 6) : [], open = S.tasks.filter(t => !t.done);
  const mine = open.filter(t => t.assigned_to === S.me.user.id);
  return `<div class="top"><h1>${greet()}, ${esc(S.me.user.name)}</h1>${mark(26)}</div>
    ${wx ? `<div class="card wx">${ic('cloud', 34)}<div class="sp"><div style="font-weight:600">${esc(wx.current.condition)}</div><div class="sm c2">${esc(wx.location)} · H ${Math.round(wx.today[0].high)}° L ${Math.round(wx.today[0].low)}°</div></div><span class="big">${Math.round(wx.current.temperature)}°</span></div>` : ''}
    <div class="card" data-a="tab" data-v="tasks" style="cursor:pointer"><div class="row"><div class="sp"><div style="font-weight:600">${open.length} open task${open.length === 1 ? '' : 's'}</div><div class="sm c2">${mine.length} for you${mine[0] ? ' · next: ' + esc(mine[0].title) : ''}</div></div>${ic('tasks')}</div></div>
    ${h ? `<div class="row" style="margin:18px 2px 10px"><b class="sp">Home</b><span class="sm c2">${h.devices.filter(d => d.kind === 'light' && d.state.power).length} lights on</span></div>
    <div class="grid2">${devs.map(d => { if (d.kind === 'cover') return `<button class="dev" data-a="cover" data-v="${esc(d.id)}">${ic('cover')}<div><div class="n">${esc(d.name)}</div><div class="st">${isOpen(d) ? 'Open · tap to close' : 'Closed · tap to open'}</div></div></button>`;
      const on = d.caps.lock ? d.state.lock === 'locked' : !!d.state.power; return `<button class="dev ${on && !d.caps.lock ? 'on' : ''}" data-a="${d.caps.lock ? 'lockInfo' : 'toggle'}" data-v="${esc(d.id)}">${ic(d.caps.lock ? 'lock' : 'bulb')}<div><div class="n">${esc(d.name)}</div><div class="st">${d.caps.lock ? (d.state.lock === 'locked' ? 'Locked · tap to unlock' : 'Unlocked · tap to lock') : on ? (d.state.brightness ? d.state.brightness + '%' : 'On') : 'Off'}</div></div></button>`; }).join('')}</div>
    ${h.scenes.length ? `<div style="margin:18px 2px 10px"><b>Scenes</b></div><div class="grid2">${h.scenes.map(s => `<button class="scene" data-a="scene" data-v="${s.id}">${esc(s.name)}</button>`).join('')}</div>` : ''}` : ''}`;
}
function vTasks() {
  const L = S.lists, f = t => (S.list === 'all' || t.list_id === S.list) && (S.who === 'all' || (S.who === 'me' ? t.assigned_to === S.me.user.id : t.assigned_to === S.who));
  const shown = S.tasks.filter(f).sort((a, b) => a.done - b.done), addList = L.find(l => l.id === S.add.list) || L[0];
  return `<div class="top"><h1>Tasks</h1><span class="chip">${S.tasks.filter(t => !t.done).length} open</span></div>
    <div class="lchips"><button class="lc ${S.list === 'all' ? 'on' : ''}" data-a="list" data-v="all">All</button>${L.map(l => `<button class="lc ${S.list === l.id ? 'on' : ''}" data-a="list" data-v="${l.id}"><span class="ld" style="background:${l.color}"></span>${esc(l.name)}</button>`).join('')}<button class="lc" data-a="newList">${ic('plus', 16)} List</button></div>
    <div class="lchips"><button class="lc ${S.who === 'all' ? 'on' : ''}" data-a="who" data-v="all">Everyone</button><button class="lc ${S.who === 'me' ? 'on' : ''}" data-a="who" data-v="me">Mine</button>${S.household.filter(u => u.id !== S.me.user.id).map(u => `<button class="lc ${S.who === u.id ? 'on' : ''}" data-a="who" data-v="${u.id}">${esc(u.name)}</button>`).join('')}</div>
    <div class="card"><div class="row"><input class="fld" id="newTask" placeholder="Add a task${addList ? ' to ' + esc(addList.name) : ''}" enterkeyhint="done"><button class="btn p" data-a="addTask" aria-label="Add">${ic('plus')}</button></div>
      <div class="row" style="margin-top:10px;flex-wrap:wrap"><span class="sm c2">List</span><select class="fld" id="addList" style="width:auto;height:36px;flex:1">${L.map(l => `<option value="${l.id}" ${l.id === S.add.list ? 'selected' : ''}>${esc(l.name)}</option>`).join('')}</select>
        <span class="sm c2">For</span>${[null, ...S.household.map(u => u.id)].map(id => `<span style="opacity:${S.add.who === id ? 1 : .45}">${av(id, 30, `data-a="addWho" data-v="${id ?? ''}"`)}</span>`).join('')}</div></div>
    <div class="card" style="padding:4px 14px">${shown.length ? shown.map(t => { const l = L.find(x => x.id === t.list_id);
      return `<div class="task ${t.done ? 'done' : ''}"><button class="ck ${t.done ? 'on' : ''}" data-a="done" data-v="${t.id}" aria-label="Done">${t.done ? ic('check', 16) : ''}</button><div class="tt"><div class="t">${esc(t.title)}</div><div class="s">${l ? `<span class="ld" style="background:${l.color}"></span>${esc(l.name)}` : ''}${t.done && t.completed_by ? ` · done by ${esc((user(t.completed_by) || {}).name || '')}` : ''}</div></div>
        ${av(t.assigned_to, 30, `data-a="assign" data-v="${t.id}"`)}<button class="btn q" style="width:38px;padding:0" data-a="del" data-v="${t.id}" aria-label="Delete">${ic('trash', 18)}</button></div>`; }).join('') : '<div class="empty">Nothing here</div>'}</div>`;
}
function vAlerts() {
  return `<div class="top"><h1>Alerts</h1>${S.alerts.length ? '<button class="btn q" data-a="clearAlerts">Clear all</button>' : ''}</div>
    ${S.push ? '' : `<div class="card"><div style="font-weight:600;margin-bottom:6px">Get alerts on this phone</div><div class="sm c2" style="margin-bottom:12px">Finished tasks, new tasks for you, timers, leaks and anything else CLOAK wants you to know, wherever you are.</div><button class="btn p w" data-a="push">Turn on notifications</button></div>`}
    <div class="card" style="padding:4px 14px">${S.alerts.length ? S.alerts.map(a => `<div class="al"><span class="hi" style="${a.priority === 'high' ? 'background:var(--bad)' : ''}"></span><div class="sp"><div>${esc(a.title)}</div>${a.body ? `<div class="sm c2">${esc(a.body)}</div>` : ''}<div class="sm c3">${esc(a.created_at || '')}</div></div><button class="btn q" style="width:38px;padding:0" data-a="dismiss" data-v="${a.id}" aria-label="Dismiss">✕</button></div>`).join('') : '<div class="empty">You\u2019re all caught up</div>'}</div>`;
}
function vSettings() {
  const P = [['tasks_done', 'When someone finishes a task you made or were given'], ['tasks_assigned', 'When someone gives you a task'], ['home_alerts', 'Leaks, smoke and unlocked doors'], ['cloak', 'Everything else CLOAK announces']];
  return `<div class="top"><h1>Settings</h1></div>
    <div class="card"><div class="row">${av(S.me.user.id, 40)}<div class="sp"><div style="font-weight:600">${esc(S.me.user.name)}</div><div class="sm c2">${esc(S.me.phone.name)} · ${S.demo ? 'demo' : 'paired'}</div></div><span class="chip"><span class="dot ${S.online ? '' : 'off'}"></span>${S.online ? 'Connected' : 'Offline'}</span></div>
      ${S.queue.length ? `<div class="sm c2" style="margin-top:10px">${S.queue.length} change${S.queue.length > 1 ? 's' : ''} waiting to sync</div>` : ''}</div>
    <div class="card"><div style="font-weight:600;margin-bottom:10px">Notifications</div>${S.push ? P.map(([k, l]) => `<div class="row" style="padding:8px 0"><span class="sp">${l}</span><button class="sw ${S.prefs[k] !== false ? 'on' : ''}" data-a="pref" data-v="${k}" aria-label="${l}"></button></div>`).join('') + `<button class="btn w" style="margin-top:8px" data-a="testPush">Send a test notification</button>` : `<button class="btn p w" data-a="push">Turn on notifications</button>`}</div>
    ${!standalone ? `<div class="card"><div style="font-weight:600;margin-bottom:6px">Install the app</div><div class="sm c2" style="margin-bottom:10px">${isIOS ? 'iPhone only delivers notifications to apps on the Home Screen.' : 'Puts CLOAK on your Home screen as its own app, with notifications.'}</div><button class="btn w ${installEvt ? 'p' : ''}" data-a="install">${installEvt ? 'Install CLOAK' : ic('share', 18) + ' Show me how'}</button></div>` : ''}
    <div class="card"><div class="sm c2" style="margin-bottom:10px">Removing this phone signs it out. You can always add it again from CLOAK.</div><button class="btn w" data-a="signout" style="color:var(--bad)">${S.demo ? 'Leave the demo' : 'Remove this phone'}</button></div>
    <div class="sm c3" style="text-align:center;margin-top:8px">CLOAK phone app 0.2${S.link ? ' · end-to-end encrypted' : ''}</div>`;
}
function vSheet() {
  if (S.sheet === 'install') {
    const os = S.installOS || (isAndroid ? 'android' : 'ios'), B = t => `<b style="width:auto;height:auto;background:none;display:inline">${t}</b>`;
    const steps = os === 'ios'
      ? [`Open this page in ${B('Safari')} (scan the code on CLOAK with the Camera app).`, `Tap the Share button ${ic('share', 18)} at the bottom of Safari.`, `Scroll down, tap ${B('Add to Home Screen')}, then ${B('Add')}.`, `Open CLOAK from your Home Screen and tap ${B('Turn on notifications')}. Needs iOS 16.4 or later.`]
      : [`Open this page in ${B('Chrome')} (scan the code on CLOAK with the Camera or Google Lens).`, `Tap ${B('Install app')} when Chrome offers it, or tap ⋮ then ${B('Add to Home screen')} › ${B('Install')}.`, `Open CLOAK from your Home screen or app drawer.`, `Tap ${B('Turn on notifications')} and allow them.`];
    return `<div class="sheet" data-a="closeSheet"><div><h3 style="margin-top:0">Install CLOAK on your phone</h3>
    <div class="lchips" style="margin-bottom:12px"><button class="lc ${os === 'ios' ? 'on' : ''}" data-a="installOS" data-v="ios">iPhone</button><button class="lc ${os === 'android' ? 'on' : ''}" data-a="installOS" data-v="android">Android</button></div>
    <div class="steps">${steps.map((t, i) => `<div><b>${i + 1}</b><span>${t}</span></div>`).join('')}</div>
    <div class="sm c3" style="margin:4px 0 12px">No app store needed. Updates arrive by themselves.</div>
    <button class="btn p w" data-a="closeSheet">Got it</button></div></div>`;
  }
  if (S.sheet === 'pin') return `<div class="sheet" data-a="closeSheet"><div><h3 style="margin-top:0">${esc(S.pin.title)}</h3><div class="c2 sm" style="margin-bottom:12px">Enter your CLOAK PIN. ${S.pin.error ? `<span style="color:var(--bad)">${esc(S.pin.error)}</span>` : ''}</div>
    <input class="fld" id="pin" type="${S.pin.show ? 'text' : 'password'}" value="${esc(S.pin.typed || '')}" inputmode="numeric" maxlength="8" autocomplete="off" style="font-size:24px;letter-spacing:.4em;text-align:center"><button class="btn q w" data-a="showPin" style="margin-top:8px">${S.pin.show ? 'Hide PIN' : 'Show PIN'}</button><div class="row" style="margin-top:12px"><button class="btn q sp" data-a="closeSheet">Cancel</button><button class="btn p sp" data-a="pinOk">${S.pin.go === 'Unlocking' ? 'Unlock' : 'Open'}</button></div></div></div>`;
  if (S.sheet === 'newList') return `<div class="sheet" data-a="closeSheet"><div><h3 style="margin-top:0">New list</h3><input class="fld" id="listName" placeholder="Name, e.g. Garden"><div class="row" style="margin-top:12px"><button class="btn q sp" data-a="closeSheet">Cancel</button><button class="btn p sp" data-a="saveList">Create</button></div></div></div>`;
  return '';
}
function render() {
  const app = document.getElementById('app'), tabs = document.getElementById('tabs'), keep = document.getElementById('newTask')?.value;
  if (!S.me) { app.innerHTML = vPair(); tabs.hidden = true; }
  else {
    app.innerHTML = (S.demo ? '<div class="demo">Demo: sample household, nothing here reaches a real CLOAK.</div>' : '') + (!S.online ? `<div class="demo" style="background:#2a1414;border-color:#5a2020;color:#f2a08a">Can\u2019t reach CLOAK right now. Is it switched on and online? Changes to tasks are saved and will sync.</div>` : '') +
      ({ home: vHome, tasks: vTasks, alerts: vAlerts, settings: vSettings }[S.tab])();
    const unread = S.alerts.length;
    tabs.hidden = false; tabs.innerHTML = [['home', 'Home', 'home'], ['tasks', 'Tasks', 'tasks'], ['alerts', 'Alerts', 'bell'], ['settings', 'Settings', 'settings']].map(([k, l, i]) => `<button class="${S.tab === k ? 'on' : ''}" data-a="tab" data-v="${k}">${ic(i)}${l}${k === 'alerts' && unread ? `<span class="badge">${unread}</span>` : ''}</button>`).join('');
    if (keep && document.getElementById('newTask')) document.getElementById('newTask').value = keep;
  }
  document.getElementById('over').innerHTML = vSheet();
}
function toast(m, icon) { document.querySelectorAll('.toast').forEach(t => t.remove()); const o = document.createElement('div'); o.className = 'toast'; o.innerHTML = `${icon ? mark(18) : ''}<span>${esc(m)}</span>`; document.body.appendChild(o); setTimeout(() => o.remove(), 3500); }
function openSheet(s) { S.sheet = s; render(); }

// ---- actions -----------------------------------------------------------------------
// Opening the house: CLOAK asks for the PIN each time, and only if this phone was allowed to
async function command(d, changes, title, go, pin) {
  try { await api('POST', `/home/devices/${encodeURIComponent(d.id)}/set`, { changes, pin }); S.sheet = S.pin = null; toast(`${go}: ${d.name}`); soon(); }
  catch (e) {
    if (e.status === 428 || (pin && (e.status === 403 || e.status === 429))) { S.pin = { d, changes, title, go, error: pin ? (e.status === 403 ? 'That PIN isn\u2019t right.' : e.message) : '' }; S.sheet = 'pin'; render(); document.getElementById('pin')?.focus(); }
    else toast(!e.status ? 'Can\u2019t reach CLOAK right now, so nothing was changed.' : e.status === 403 ? 'This phone isn\u2019t allowed to do that. An owner can allow it on CLOAK, in Settings › Phones.' : e.message);
  }
}
let cam = null;
function stopCam() { if (cam) { cam.stop = true; cam.stream?.getTracks().forEach(t => t.stop()); } cam = null; S.cam = false; }
async function startCam() {
  const c = cam = { stop: false }; S.cam = true; render();
  try {
    if (!self.jsQR) await new Promise((ok, no) => { const s = document.createElement('script'); s.src = 'jsqr.js'; s.onload = ok; s.onerror = no; document.head.append(s); });
    c.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false });
    if (c.stop) return c.stream.getTracks().forEach(t => t.stop());
    const v = document.createElement('video'); v.playsInline = true; v.muted = true; v.srcObject = c.stream; document.getElementById('cam').append(v); await v.play();
    const k = document.createElement('canvas'), x = k.getContext('2d', { willReadFrequently: true });
    while (!c.stop) {
      if (v.videoWidth) { const f = Math.min(1, 720 / Math.max(v.videoWidth, v.videoHeight)); k.width = v.videoWidth * f; k.height = v.videoHeight * f; x.drawImage(v, 0, 0, k.width, k.height);
        const q = self.jsQR(x.getImageData(0, 0, k.width, k.height).data, k.width, k.height, { inversionAttempts: 'dontInvert' }), m = q && /#pair=([0-9A-Za-z-]+)/.exec(q.data);
        if (m) return pair(m[1]); }
      await new Promise(r => setTimeout(r, 120));
    }
  } catch (_) { if (!c.stop) { stopCam(); toast('The camera isn\u2019t available. Allow it in your phone\u2019s Settings, or type the code instead.'); render(); } }
}
const A = {
  scan() { startCam(); }, stopScan() { stopCam(); }, cancelPair() { S.wait?.cancel(); S.wait = null; }, pairHere() { const c = S.first; S.first = null; pair(c); },
  showPin() { S.pin.show = !S.pin.show; S.pin.typed = document.getElementById('pin').value; },
  pinOk() { const p = S.pin, v = (document.getElementById('pin').value || '').trim(); if (v) return command(p.d, p.changes, p.title, p.go, v); },
  cover(v) { const d = S.home.devices.find(x => x.id === v), open = isOpen(d), ch = d.caps.cover ? { cover: open ? 'close' : 'open' } : { position: open ? 0 : 100 }; return command(d, ch, 'Open ' + d.name + '?', open ? 'Closing' : 'Opening'); },
  tab(v) { S.tab = v; history.replaceState(null, '', '#' + v); scrollTo(0, 0); },
  demo() { S.demo = true; LS.set('demo', true); Demo.reset(); load(); },
  pairCode() { const v = (document.getElementById('code').value || '').trim(); if (v) pair(v.replace(/^.*#pair=/, '')); },
  list(v) { S.list = v === 'all' ? 'all' : +v; if (v !== 'all') S.add.list = +v; }, who(v) { S.who = v === 'all' || v === 'me' ? v : +v; },
  addWho(v) { S.add.who = v === '' ? null : +v; },
  async addTask() { const el = document.getElementById('newTask'), t = (el.value || '').trim(); if (!t) return; el.value = '';
    S.add.list = +document.getElementById('addList').value; const tmp = { id: -Date.now(), title: t, done: false, list_id: S.add.list, assigned_to: S.add.who, created_by: S.me.user.id };
    const d = await send('POST', '/tasks', { title: t, list_id: S.add.list, assigned_to: S.add.who }, () => S.tasks.unshift(tmp)); if (d) Object.assign(tmp, d); },
  async done(v) { const t = S.tasks.find(x => x.id == v); const nd = !t.done; await send('PATCH', '/tasks/' + v, { done: nd }, () => { t.done = nd; t.completed_by = nd ? S.me.user.id : null; }); if (nd) toast('Done: ' + t.title); },
  async assign(v) { const t = S.tasks.find(x => x.id == v), ids = [null, ...S.household.map(u => u.id)], n = ids[(ids.indexOf(t.assigned_to) + 1) % ids.length];
    await send('PATCH', '/tasks/' + v, { assigned_to: n }, () => { t.assigned_to = n; }); toast(n ? 'For ' + user(n).name : 'Not assigned'); },
  async del(v) { await send('DELETE', '/tasks/' + v, undefined, () => { S.tasks = S.tasks.filter(x => x.id != v); }); },
  newList() { openSheet('newList'); },
  async saveList() { const n = (document.getElementById('listName').value || '').trim(); if (!n) return; S.sheet = null; const d = await send('POST', '/tasks/lists', { name: n }); if (d) { S.lists.push(d); S.list = d.id; S.add.list = d.id; } },
  async toggle(v) { const d = S.home.devices.find(x => x.id === v); const on = !d.state.power; await send('POST', `/home/devices/${encodeURIComponent(v)}/set`, { changes: { power: on } }, () => { d.state.power = on; }); },
  async lockInfo(v) { const d = S.home.devices.find(x => x.id === v); if (d.state.lock === 'locked') return command(d, { lock: 'unlocked' }, 'Unlock ' + d.name + '?', 'Unlocking'); await send('POST', `/home/devices/${encodeURIComponent(v)}/set`, { changes: { lock: 'locked' } }, () => { d.state.lock = 'locked'; }); toast('Locking ' + d.name); },
  async scene(v) { await send('POST', `/home/scenes/${v}/activate`); toast('Scene on'); },
  async dismiss(v) { await send('POST', `/notifications/${v}/dismiss`, {}, () => { S.alerts = S.alerts.filter(a => a.id != v); }); },
  async clearAlerts() { await send('POST', '/notifications/dismiss-all', {}, () => { S.alerts = []; }); },
  push() { enablePush().catch(e => toast(e.message)); },
  async pref(v) { S.prefs[v] = S.prefs[v] === false; await send('PATCH', '/companion/prefs', { [v]: S.prefs[v] }); },
  async testPush() { const d = await send('POST', '/companion/test-push'); if (S.demo) toast('Hello from CLOAK: notifications are working.', 1); else if (d) toast(d.sent ? 'Sent. It should arrive in a moment.' : 'Nothing was sent. Turn notifications on again.'); },
  async install() { if (installEvt) { installEvt.prompt(); const r = await installEvt.userChoice; installEvt = null; if (r.outcome === 'accepted') toast('CLOAK is installed'); render(); } else openSheet('install'); },
  installOS(v) { S.installOS = v; }, closeSheet() { S.sheet = S.pin = null; },
  async signout() { if (!S.demo) await api('POST', '/companion/signout').catch(() => {}); S.demo = false; LS.set('demo', false); LS.set('cache', null); LS.set('push', null); signedOut(); },
};
document.addEventListener('click', e => { const el = e.target.closest('[data-a]'); if (!el) return; if (el.classList.contains('sheet') && e.target !== el) return; /* taps inside a sheet don't close it */ const f = A[el.dataset.a]; if (!f) return; e.preventDefault(); Promise.resolve(f(el.dataset.v, el)).then(render); });
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'newTask') A.addTask().then(render); if (e.key === 'Enter' && e.target.id === 'code') A.pairCode(); if (e.key === 'Enter' && e.target.id === 'pin') A.pinOk(); });
let left = 0;
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { left = Date.now(); stopCam(); return; }
  if (S.link && Date.now() - left > 15000) S.link.close();          // phones drop connections in the background: start afresh
  if (S.link || S.token || S.demo) load(); else render();
});
let beat = 0;
setInterval(() => { if (S.link && ++beat % 4) return;               // with the link, CLOAK says when something changed
  if (!document.hidden && (S.link || S.token || S.demo) && !S.sheet && document.activeElement?.tagName !== 'INPUT') load(); }, 15000);

// ---- demo: a sample household that behaves like a real CLOAK ---------------------
const Demo = {
  reset() { const now = new Date().toISOString().slice(0, 16).replace('T', ' ');
    this.d = { me: { user: { id: 1, name: 'Alex', role: 'owner' }, phone: { id: 1, name: isIOS ? 'iPhone' : 'Phone' }, household: [{ id: 1, name: 'Alex', role: 'owner' }, { id: 2, name: 'Jo', role: 'adult' }, { id: 3, name: 'Sam', role: 'child' }], vapid_public_key: '', prefs: { cloak: true, tasks_done: true, tasks_assigned: true, home_alerts: true } },
      lists: [{ id: 1, name: 'Home', color: '#5B8DEF' }, { id: 2, name: 'Shopping', color: '#3BB273' }, { id: 3, name: 'Errands', color: '#F2A33A' }],
      tasks: [{ id: 1, title: 'Pick up dry cleaning', done: false, list_id: 3, assigned_to: 1, created_by: 2 }, { id: 2, title: 'Book dentist appointment', done: false, list_id: 1, assigned_to: 2, created_by: 1 },
        { id: 3, title: 'Milk and eggs', done: false, list_id: 2, assigned_to: null, created_by: 1 }, { id: 4, title: 'Feed the cat', done: false, list_id: 1, assigned_to: 3, created_by: 1 }],
      alerts: [{ id: 1, title: 'Recycling goes out tomorrow', body: '', priority: 'normal', created_at: now }],
      home: { devices: [{ id: 'lamp', name: 'Floor lamp', kind: 'light', caps: { power: 1, brightness: 1 }, state: { power: true, brightness: 70 }, favorite: true }, { id: 'pend', name: 'Kitchen pendants', kind: 'light', caps: { power: 1 }, state: { power: false }, favorite: true },
        { id: 'front', name: 'Front door', kind: 'lock', caps: { lock: 1 }, state: { lock: 'locked' }, favorite: true }, { id: 'fan', name: 'Ceiling fan', kind: 'fan', caps: { power: 1 }, state: { power: false } }],
        scenes: [{ id: 1, name: 'Movie night' }, { id: 2, name: 'Good night' }] },
      weather: { location: 'Portland', current: { condition: 'Light rain', temperature: 42 }, today: [{ high: 48, low: 40 }] }, n: 10 };
  },
  later() { setTimeout(() => { const t = this.d.tasks.find(x => x.id === 4); if (t && !t.done) { t.done = true; t.completed_by = 3; toast('✓ Sam finished a task: Feed the cat', 1); load(); } }, 6000); },
  async api(m, p, b) {
    if (!this.d) this.reset(); const d = this.d; await new Promise(r => setTimeout(r, 120));
    if (p === '/companion/me') return d.me; if (p === '/tasks/lists' && m === 'GET') return d.lists; if (p === '/tasks' && m === 'GET') return d.tasks;
    if (p === '/notifications') return d.alerts; if (p === '/home') return d.home; if (p === '/weather') return d.weather;
    if (p === '/tasks' && m === 'POST') { const t = { id: ++d.n, done: false, created_by: 1, ...b }; d.tasks.unshift(t);
      if (b.assigned_to && b.assigned_to !== 1) setTimeout(() => { if (!t.done) { t.done = true; t.completed_by = b.assigned_to; toast(`✓ ${d.me.household.find(u => u.id === b.assigned_to).name} finished a task: ${t.title}`, 1); load(); } }, 7000);
      return t; }
    let mm;
    if ((mm = p.match(/^\/tasks\/(\d+)$/))) { const i = d.tasks.findIndex(x => x.id == mm[1]); if (m === 'DELETE') { d.tasks.splice(i, 1); return null; } Object.assign(d.tasks[i], b, b.done ? { completed_by: 1 } : {}); return d.tasks[i]; }
    if (p === '/tasks/lists' && m === 'POST') { const l = { id: ++d.n, name: b.name, color: COLORS[d.lists.length % 6] }; d.lists.push(l); return l; }
    if ((mm = p.match(/^\/home\/devices\/(.+)\/set$/))) { Object.assign(d.home.devices.find(x => x.id === decodeURIComponent(mm[1])).state, b.changes); return {}; }
    if (p.startsWith('/home/scenes/')) return {};
    if ((mm = p.match(/^\/notifications\/(\d+)\/dismiss$/))) { d.alerts = d.alerts.filter(a => a.id != mm[1]); return {}; }
    if (p === '/notifications/dismiss-all') { d.alerts = []; return {}; }
    if (p === '/companion/prefs') { Object.assign(d.me.prefs, b); return d.me.prefs; }
    return {};
  },
};

// ---- start ---------------------------------------------------------------------------
S.push = LS.get('push') === true;
if ('serviceWorker' in navigator && location.protocol !== 'file:') navigator.serviceWorker.register('sw.js').catch(() => {});
const pairSecret = (location.hash.match(/pair=([\w-]+)/) || [])[1];
if (pairSecret === 'demo' || /[#&]demo\b/.test(location.hash)) { history.replaceState(null, '', location.pathname); A.demo(); }   /* the online demo's "scan to connect" code */
else if (pairSecret) { history.replaceState(null, '', location.pathname); S.demo = false; LS.set('demo', false); if (isIOS && !standalone) { S.first = pairSecret; render(); } else pair(pairSecret); }
else {
  const id = S.demo ? null : await store.get().catch(() => null);
  if (id) { connect(id); const c = LS.get('cache'); if (c && c.me) Object.assign(S, c, { household: c.me.household, prefs: c.me.prefs }); render(); }
  if (id || S.token || S.demo) load(); else render();
}
