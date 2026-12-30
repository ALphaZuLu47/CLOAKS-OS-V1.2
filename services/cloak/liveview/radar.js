// The radar modules in the house: what each one covers, whether it works, and working out by itself where it hangs.
import * as L from './locate.js';
const HUE = [205, 150, 48, 285, 12, 178, 330, 100, 230, 30, 260, 350];
export const hue = i => `hsl(${HUE[(i + 1200) % 12]} 70% 58%)`;
const ago = ms => ms < 90000 ? Math.round(ms / 1000) + ' seconds' : ms < 5400000 ? Math.round(ms / 60000) + ' minutes' : Math.round(ms / 3600000) + ' hours';

export function createRadar({ house, view, api, say, canPlace }) {
  L.gridFor(house.floors); let mods = [], on = false, picked = null, pinned = new Set(), drawn = '';
  const floorOf = id => house.floors.find(f => f.id === id), spotsOf = id => floorOf(id)?.spots || [], shutOf = new Map();
  const spotOf = m => m.pose && spotsOf(m.floor).findIndex(s => Math.hypot(s.x - m.pose.x, s.y - m.pose.y) < 3.5 && L.turnGap(s.turn, m.pose.turn) < 32);
  const ahead = m => { const a = m.pose.turn * Math.PI / 180, f = floorOf(m.floor); for (let d = .6; d < 8; d += .4) { const r = L.roomAt(f, m.pose.x + Math.cos(a) * d, m.pose.y + Math.sin(a) * d); if (r) return r.name; } return 'house'; };
  // how it is doing, in words
  function state(m) {
    if (m.age > 4000) return ['off', `Not connected for ${ago(m.age)}. Check its power.`]; if (!m.total) return ['warn', 'On, but its radar isn’t sending anything. Check the wires.']; if (!m.good || m.seen > 3000) return ['warn', 'On, but its radar can’t be read. Check the wires.'];
    if (!m.pose) return ['find', 'New. Working out where it is: walk around near it.']; if (m.lost) return ['find', 'It has been moved. Walk around near it so the others can confirm where.']; if (!m.checked) return ['find', 'Just started. Checking that it’s still in the same spot.'];
    return ['ok', `Working. It watches the ${ahead(m).toLowerCase()}.` + (m.c4 ? '' : ' Its second radar isn’t heard.')];
  }
  function rays(p, floor, reach) { if (!shutOf.has(floor)) shutOf.set(floor, L.makeHouse(floorOf(floor)).shut); const pts = [[p.x, p.y]]; for (let a = -60; a <= 60; a += 2) { const t = (p.turn + a) * Math.PI / 180, c = Math.cos(t), s = Math.sin(t); let r = reach; for (const [x0, y0, x1, y1] of shutOf.get(floor)) { const ex = x1 - x0, ey = y1 - y0, D = c * ey - s * ex; if (Math.abs(D) < 1e-9) continue; const d = ((x0 - p.x) * ey - (y0 - p.y) * ex) / D, u = ((x0 - p.x) * s - (y0 - p.y) * c) / D; if (d > .3 && d < r && u >= 0 && u <= 1) r = d; } pts.push([p.x + c * r, p.y + s * r]); } return pts; }
  const items = () => mods.length ? mods.filter(m => m.pose && !m.lost).map((m, i) => { const s = spotOf(m); return { key: m.id, floor: m.floor, p: m.pose, i: s >= 0 ? s : 5 + i, text: s >= 0 ? s + 1 : m.id, level: state(m)[0] }; }) : house.floors.flatMap(f => f.spots.map((s, i) => ({ key: `s${f.id}${i}`, floor: f.id, p: s, i, text: i + 1, level: 'plan' })));
  function draw() {
    const list = on ? items() : [], sig = JSON.stringify([list, picked]); if (sig === drawn) return; drawn = sig;
    view.wash('cover', list.flatMap(t => { if (t.level === 'off' || t.level === 'warn') return []; const pts = rays(t.p, t.floor, L.RANGE), color = hue(t.i), dim = picked && picked !== t.key; return [{ floor: t.floor, poly: pts, color, alpha: dim ? .04 : .16, h: .03 + t.i * .0012 }, { floor: t.floor, poly: pts, color, alpha: dim ? .15 : .8, h: .034 + t.i * .0012, line: true }]; }));
    const now = new Set(); for (const t of list) { const id = 'radar:' + t.key, b = document.createElement('div'); now.add(id); b.className = 'rpin ' + t.level; b.style.setProperty('--k', t.level === 'off' ? '#7b8087' : hue(t.i)); b.textContent = t.text; view.pin(id, b, t.floor, t.p.x, t.p.y, 1.9, { rank: 4 }); } for (const id of pinned) if (!now.has(id)) view.unpin(id); pinned = now;
  }
  // ---- working out where a module is, beside the page
  let work = null, n = 0, busy = false; const jobs = new Map();
  const think = d => new Promise(ok => { if (!work) { work = new Worker(new URL('./locate-worker.js', import.meta.url), { type: 'module' }); work.onmessage = e => { jobs.get(e.data.n)?.(e.data); jobs.delete(e.data.n); }; work.postMessage({ floors: house.floors }); } const id = ++n; jobs.set(id, ok); work.postMessage({ ...d, n: id }); setTimeout(() => { if (jobs.delete(id)) ok(null); }, 60000); });
  async function trail(id) { const v = new DataView(await api.bytes(`/live/radar/${id}/trail`)), o = []; for (let i = 0; i + 8 <= v.byteLength; i += 8) o.push([v.getUint32(i, true), v.getInt16(i + 4, true), v.getInt16(i + 6, true)]); return o; }
  async function settle(m, p) { const pose = { x: +p.x.toFixed(2), y: +p.y.toFixed(2), turn: Math.round((p.turn + 360) % 360 * 10) / 10, flip: !!p.flip }; await api.put(`/live/radar/${m.id}/pose`, pose); m.pose = pose; m.checked = true; m.lost = false; m.guess = null; draw(); }
  async function check() {
    if (busy || !canPlace) return; const m = mods.filter(m => m.age < 4000 && m.good && (!m.pose || !m.checked || m.lost || Date.now() - (m.at2 || 0) > 600000)).sort((a, b) => (a.at2 || 0) - (b.at2 || 0))[0]; if (!m) return; busy = true; m.at2 = Date.now();
    try { const mine = await trail(m.id), known = mods.filter(q => q !== m && q.floor === m.floor && q.pose && !q.lost && q.checked), pairs = [], when = new Map(mine.map(e => [e[0], e])); for (const q of known) for (const [t, x, y] of await trail(q.id)) { const e = when.get(t) || when.get(t - 1) || when.get(t + 1); if (e) pairs.push([e[1], e[2], ...L.toHouse(q.pose, q.pose.flip ? -x : x, y)]); }
      const a = await think({ floor: m.floor, points: mine.map(e => [e[1], e[2]]), pairs, old: m.pose }); if (!a) return; const { r } = a;
      if (r.ready && r.sure) { if (!m.pose || a.moved) { await settle(m, r); say(`Radar ${m.id} found its place: it watches the ${ahead(m).toLowerCase()}.`); } else if (!m.checked || m.lost) await settle(m, m.pose); }
      else if (m.pose && !known.length && a.still) await settle(m, m.pose); else if (r.ready) { m.guess = r; if (m.pose && a.still === false) m.lost = true; } } catch (e) { } finally { busy = false; draw(); }
  }
  setInterval(check, 6000);
  return { state, settle, spotOf, spotsOf, toggle(v) { on = v; draw(); }, pick(k) { picked = k; draw(); }, get on() { return on; }, get mods() { return mods; },
    take(list) { mods = list.map(q => { const o = mods.find(m => m.id === q.id); if (!o) return { ...q }; const again = q.up < o.up; return Object.assign(o, q, o.lost && !again ? { lost: true } : again ? { lost: false, guess: null, at2: 0 } : {}); }); if (on) draw(); } };
}
