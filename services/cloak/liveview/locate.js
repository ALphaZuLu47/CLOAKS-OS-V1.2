// Works out where a radar module is, from how people move in front of it.
// Someone walking is only ever on open floor, never inside a wall, and the radar can't see through walls. So the paths it
// records fit the floor plan at its real spot and clash with it nearly everywhere else. Feet, same axes as the floor plan.
// A radar reports x (to its right) and y (straight out) in millimetres. A place is {x, y, turn}: turn 0 looks right, 90 up the page.
export const G = .5, MM = 1 / 304.8, RANGE = 6000 * MM;
export let X0 = -24, Y0 = -24, NX = 96, NY = 96;          // the grid laid over the plan: set once, from the size of the house
export function gridFor(floors) { const p = floors.flatMap(f => f.outline), lo = i => Math.floor(Math.min(...p.map(q => q[i]))) - 1, hi = i => Math.ceil(Math.max(...p.map(q => q[i]))) + 1; X0 = lo(0); Y0 = lo(1); NX = (hi(0) - X0) / G; NY = (hi(1) - Y0) / G; }
export const inPoly = (x, y, p) => { let c = false; for (let i = 0, j = p.length - 1; i < p.length; j = i++) if ((p[i][1] > y) !== (p[j][1] > y) && x < (p[j][0] - p[i][0]) * (y - p[i][1]) / (p[j][1] - p[i][1]) + p[i][0]) c = !c; return c; };
export const roomAt = (floor, x, y) => floor.rooms.find(r => r.parts.some(p => inPoly(x, y, p))) || null;
const idx = (x, y) => { const i = Math.floor((x - X0) / G), j = Math.floor((y - Y0) / G); return i < 0 || j < 0 || i >= NX || j >= NY ? -1 : j * NX + i; };
export const cellAt = k => [X0 + (k % NX + .5) * G, Y0 + (Math.floor(k / NX) + .5) * G];
export const toHouse = (p, ox, oy) => { const a = p.turn * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), r = ox * MM, f = oy * MM; return [p.x + f * c + r * s, p.y + f * s - r * c]; };
export const turnGap = (a, b) => Math.abs((a - b + 540) % 360 - 180);

export function makeHouse({ walls, rooms, solid, low }) {
  const hard = [], shut = [];                      // walls with their doorways open, and with the doors closed
  for (const w of walls) {
    if (w.h && w.h < 2) continue; const dx = w.x1 - w.x0, dy = w.y1 - w.y0, L = Math.hypot(dx, dy), alongX = Math.abs(dx) > Math.abs(dy), at = v => (alongX ? (v - w.x0) / dx : (v - w.y0) / dy);
    for (const [list, kinds] of [[hard, ['arch', 'door', 'opening']], [shut, ['arch', 'opening']]]) { let p = 0; const cuts = (w.ops || []).filter(o => kinds.includes(o.kind)).map(o => [at(o.from), at(o.to)].sort((a, b) => a - b)).sort((a, b) => a[0] - b[0]); for (const [a, b] of [...cuts, [1, 1]]) { if (a - p > .001) list.push([w.x0 + dx * p, w.y0 + dy * p, w.x0 + dx * a, w.y0 + dy * a]); p = b; } }
  }
  for (const [a, b, c, d] of solid) for (const list of [hard, shut]) list.push([a, b, c, b], [c, b, c, d], [c, d, a, d], [a, d, a, b]);
  const far = (x, y) => { let m = 1e9; for (const [a, b, c, d] of hard) { const ex = c - a, ey = d - b, t = Math.max(0, Math.min(1, ((x - a) * ex + (y - b) * ey) / (ex * ex + ey * ey))); m = Math.min(m, Math.hypot(a + t * ex - x, b + t * ey - y)); } return m; };
  const inside = (x, y, r) => x > r[0] && x < r[2] && y > r[1] && y < r[3];
  const room = new Array(NX * NY).fill(null), floor = new Uint8Array(NX * NY);
  for (let k = 0; k < NX * NY; k++) { const [x, y] = cellAt(k); if (solid.some(r => inside(x, y, r))) continue; for (const r of rooms) if (r.parts.some(p => inPoly(x, y, p))) { room[k] = r.name; break; } if (room[k] && !low.some(r => inside(x, y, r)) && far(x, y) > .45) floor[k] = 1; }
  for (const [x, y, w, d] of walls.flatMap(w => (w.ops || []).filter(o => o.kind === 'door').map(o => Math.abs(w.x1 - w.x0) > Math.abs(w.y1 - w.y0) ? [(o.from + o.to) / 2, w.y0, Math.abs(o.to - o.from), 1.4] : [w.x0, (o.from + o.to) / 2, 1.4, Math.abs(o.to - o.from)])))
    for (let k = 0; k < NX * NY; k++) { const [cx, cy] = cellAt(k); if (Math.abs(cx - x) < w / 2 - .4 && Math.abs(cy - y) < d / 2 + (w > d ? .3 : -.4) || w < d && Math.abs(cx - x) < w / 2 + .3 && Math.abs(cy - y) < d / 2 - .4) if (room.some((r, q) => r && Math.abs(cellAt(q)[0] - cx) < 1.5 && Math.abs(cellAt(q)[1] - cy) < 1.5)) floor[k] = 1; }
  // how far each bit of the plan is from open floor
  const off = new Float32Array(NX * NY).fill(99); for (let k = 0; k < off.length; k++) if (floor[k]) off[k] = 0;
  for (let pass = 0; pass < 2; pass++) for (let n = 0; n < off.length; n++) { const k = pass ? off.length - 1 - n : n, i = k % NX, s = pass ? 1 : -1; for (const [a, b, c] of [[s, 0, G], [0, s, G], [s, s, G * 1.41], [-s, s, G * 1.41]]) { const j = i + a, q = k + a + b * NX; if (j >= 0 && j < NX && q >= 0 && q < off.length && off[q] + c < off[k]) off[k] = off[q] + c; } }
  const H = { hard, shut, room, floor, off, far };
  // spots a module could hang: along every wall, on the side of a room, clear of windows and doors
  H.spots = []; for (const w of walls) { if (w.h && w.h < 2) continue; const dx = w.x1 - w.x0, dy = w.y1 - w.y0, L = Math.hypot(dx, dy), alongX = Math.abs(dx) > Math.abs(dy);
    for (let u = .5; u < L; u += .75) { const x = w.x0 + dx * u / L, y = w.y0 + dy * u / L, v = alongX ? x : y; if ((w.ops || []).some(o => v > Math.min(o.from, o.to) - .2 && v < Math.max(o.from, o.to) + .2)) continue;
      for (const s of [1, -1]) { const p = [x - dy / L * s * .4, y + dx / L * s * .4], q = idx(x - dy / L * s * 1.1, y + dx / L * s * 1.1); if (q >= 0 && room[q] && !solid.some(r => inside(...p, r))) H.spots.push({ x: p[0], y: p[1], face: Math.atan2(dx * s, -dy * s) * 180 / Math.PI, room: room[q] }); } } }
  return H;
}
export const sees = (list, ax, ay, bx, by) => { const dx = bx - ax, dy = by - ay; for (const [a, b, c, d] of list) { const ex = c - a, ey = d - b, D = dx * ey - dy * ex; if (Math.abs(D) < 1e-9) continue; const t = ((a - ax) * ey - (b - ay) * ex) / D, u = ((a - ax) * dy - (b - ay) * dx) / D; if (t > .001 && t < .98 && u > 0 && u < 1) return false; } return true; };

// points: [[x, y], ...] in millimetres as the radar saw them. pairs: [[x, y, houseX, houseY], ...] for moments when a module
// whose place is known saw the same single person.
export function locate(H, points, pairs = []) {
  const keep = new Map(); for (const [x, y] of points) { const r = Math.hypot(x, y); if (r > 400 && r < 6200) { const k = Math.round(x / 180) + ',' + Math.round(y / 180), e = keep.get(k); if (e) { e[0] += x; e[1] += y; e[2]++; } else keep.set(k, [x, y, 1]); } }
  const P = [...keep.values()].filter(e => e[2] > 1).map(([x, y, n]) => [x / n, y / n, Math.min(3, Math.sqrt(n))]); if (P.length < 25) return { ready: false, seen: P.length };
  const tot = P.reduce((a, p) => a + p[2], 0), few = P.length > 90 ? P.filter((_, i) => i % Math.ceil(P.length / 90) === 0) : P, fewTot = few.reduce((a, p) => a + p[2], 0), Q = pairs.length > 60 ? pairs.filter((_, i) => i % Math.ceil(pairs.length / 60) === 0) : pairs;
  const both = p => { let s = 0; for (const [x, y, a, b] of Q) { const w = toHouse(p, x, y); s += Math.min(1, ((w[0] - a) ** 2 + (w[1] - b) ** 2) / 6); } return Q.length ? s / Q.length : 0; };
  const fit = (p, list, sum) => { let s = 0; for (const [x, y, w] of list) { const [a, b] = toHouse(p, x, y), k = idx(a, b); s += w * Math.min(1, (k < 0 ? 9 : H.off[k]) / 2); } return s / sum + both(p) * 1.5; };
  let best = []; for (const s of H.spots) for (let t = -60; t <= 60; t += 15) { const p = { x: s.x, y: s.y, turn: s.face + t, room: s.room, face: s.face }; p.bad = fit(p, few, fewTot); best.push(p); }
  best.sort((a, b) => a.bad - b.bad); best = best.slice(0, 500);
  const full = p => { // also count points behind a wall, and open floor in plain view where nobody was ever seen
    let s = fit(p, P, tot), hid = 0; const got = new Set(); for (const [x, y, w] of P) { const [a, b] = toHouse(p, x, y); if (!sees(H.hard, p.x, p.y, a, b)) hid += w; const k = idx(a, b); if (k >= 0) for (const d of [0, 1, -1, NX, -NX]) got.add(k + d); }
    let open = 0, empty = 0; const c = Math.cos(p.turn * Math.PI / 180), n = Math.sin(p.turn * Math.PI / 180); for (let k = 0; k < H.floor.length; k += 1) if (H.floor[k] && (k % NX + Math.floor(k / NX)) % 2 === 0) { const [a, b] = cellAt(k), dx = a - p.x, dy = b - p.y, r = Math.hypot(dx, dy); if (r > 14 || r < 2 || (dx * c + dy * n) / r < .64 || !sees(H.shut, p.x, p.y, a, b)) continue; open++; if (!got.has(k)) empty++; }
    return s + .8 * hid / tot + .22 * (open ? empty / open : 1); };
  for (const p of best) p.score = full(p); best.sort((a, b) => a.score - b.score);
  const top = []; for (const p of best) { if (top.length > 11) break; if (!top.some(q => Math.hypot(p.x - q.x, p.y - q.y) < 2 && turnGap(p.turn, q.turn) < 25)) top.push(p); }
  for (const p of top) for (let step = 1, turn = 8; step > .15; step /= 2, turn /= 2) for (let go = true, n = 0; go && n < 6; n++) { go = false; for (const [a, b, t] of [[step, 0, 0], [-step, 0, 0], [0, step, 0], [0, -step, 0], [0, 0, turn], [0, 0, -turn]]) { const q = { ...p, x: p.x + a, y: p.y + b, turn: p.turn + t }; if (H.far(q.x, q.y) > .75 || !sees(H.hard, p.x, p.y, q.x, q.y)) continue; q.score = full(q); if (q.score < p.score - 1e-4) { Object.assign(p, q); go = true; } } }
  top.sort((a, b) => a.score - b.score); const p = top[0], next = top.find(q => Math.hypot(p.x - q.x, p.y - q.y) > 3 || turnGap(p.turn, q.turn) > 35), other = top.find(q => q.room !== p.room);
  const gap = (next ? next.score : 1) - p.score, roomGap = (other ? other.score : 1) - p.score;
  return { ready: true, x: p.x, y: p.y, turn: (p.turn + 720) % 360, room: p.room, score: p.score, gap, roomGap, pairs: pairs.length, agree: agree(p, pairs), rival: next ? agree(next, pairs) : 0, seen: P.length };
}
// share of the moments when this place puts the person where the other module saw them
export const agree = (p, pairs) => { let n = 0; for (const [x, y, a, b] of pairs) { const w = toHouse(p, x, y); if (Math.hypot(w[0] - a, w[1] - b) < 2.2) n++; } return pairs.length ? n / pairs.length : 0; };
// A module hung upside down swaps left and right. The other modules show which way round it is.
export const flipped = l => l.map(([x, ...o]) => [-x, ...o]);
export function locateEither(H, points, pairs) {
  let a = locate(H, points, pairs); if (!a.ready) return a; if (pairs.length < 25) return { ...a, sure: false };
  let b = locate(H, flipped(points), flipped(pairs)); if (b.ready) { b.flip = true; if (b.agree > a.agree) [a, b] = [b, a]; }
  return { ...a, sure: a.agree > .2 && a.agree * pairs.length > 15 && a.agree > 2 * a.rival && !(b.ready && b.agree > .5 * a.agree) };
}
// With help from the others: is the place we have for a module still right?
export const moved = (old, now, pairs) => now.sure && (Math.hypot(old.x - now.x, old.y - now.y) > 2.5 || turnGap(old.turn, now.turn) > 20 || !!old.flip !== !!now.flip) && agree(old, old.flip ? flipped(pairs) : pairs) < .6 * now.agree;
// Does what the module sees now still fit the place we have for it?
export function stillThere(H, p, points) { let bad = 0, n = 0; for (const [x, y] of points) { const [a, b] = toHouse(p, x, y), k = idx(a, b); n++; if (k < 0 || H.off[k] > 1.5 || !sees(H.hard, p.x, p.y, a, b)) bad++; } return n < 60 ? null : bad / n < .3; }
// Which way a module points, when somebody has said where it is (a tap, so up to a foot off), and which way up. Every direction is tried: the
// paths people walk fit the rooms only one way. `sure` only when the best beats all the others clearly.
export function wallBy(H, x, y, max = 1.6, room) { let best = null; for (const s of H.spots) { const d = Math.hypot(s.x - x, s.y - y); if (d < max && (!room || s.room === room) && (!best || d < best.d)) best = { ...s, d }; } return best; }
export function aim(H, at, points, pairs = []) { const side = !!at.flip;
  const tally = new Map(); for (const [x, y] of points) { const r = Math.hypot(x, y); if (r > 400 && r < 6200) { const k = Math.round(x / 180) + ',' + Math.round(y / 180), e = tally.get(k); if (e) { e[0] += x; e[1] += y; e[2]++; } else tally.set(k, [x, y, 1]); } }
  const P = [...tally.values()].filter(e => e[2] > 1).map(([x, y, n]) => [x / n, y / n, Math.min(3, Math.sqrt(n))]); if (P.length < 30) return { ready: false, seen: P.length };
  const tot = P.reduce((a, p) => a + p[2], 0), wall = wallBy(H, at.x, at.y, 1.2), shut = [], open = []; for (let k = 0; k < H.floor.length; k++) if (H.floor[k] && (k % NX + Math.floor(k / NX)) % 2 === 0) { const [a, b] = cellAt(k), r = Math.hypot(a - at.x, b - at.y); if (r > 2 && r < 13 && sees(H.shut, at.x, at.y, a, b)) open.push([a, b, r, k]); }
  const bad = (turn, flip, ox = 0, oy = 0) => { const p = { x: at.x + ox, y: at.y + oy, turn }; let s = 0; const got = new Set(); for (const [x, y, w] of P) { const [a, b] = toHouse(p, flip ? -x : x, y), k = idx(a, b), o = k < 0 ? 9 : H.off[k]; s += w * (Math.min(1, o / 2) + (sees(H.hard, p.x, p.y, a, b) ? 0 : .8)); if (k >= 0) for (const d of [0, 1, -1, NX, -NX]) got.add(k + d); } s /= tot;
    const c = Math.cos(turn * Math.PI / 180), n = Math.sin(turn * Math.PI / 180); let all = 0, none = 0; for (const [a, b, r, k] of open) if (((a - p.x) * c + (b - p.y) * n) / r > .64) { all++; if (!got.has(k)) none++; } s += .25 * (all ? none / all : 1); if (pairs.length > 24) s += 1.5 * (1 - agree(p, flip ? flipped(pairs) : pairs)); return s; };
  const all = []; for (const flip of [false, true]) for (let t = 0; t < 360; t += 5) if (!wall || turnGap(t, wall.face) < 80) all.push({ turn: t, flip, score: bad(t, flip) });
  all.sort((a, b) => a.score - b.score); const few = []; for (const q of all) if (few.length < 18 && !few.some(o => o.flip === q.flip && turnGap(o.turn, q.turn) < 11)) few.push(q);
  for (const q of few) { for (const ox of [-.7, 0, .7]) for (const oy of [-.7, 0, .7]) for (const d of [-5, 0, 5]) { const v = bad(q.turn + d, q.flip, ox, oy); if (v < (q.fine ?? 9)) Object.assign(q, { fine: v, best: q.turn + d }); } q.score = q.fine; q.turn = q.best; }
  few.sort((a, b) => a.score - b.score); const best = few.find(q => q.flip === side) || few[0];                 // which way up it hangs is for people to say
  const other = few.find(q => q.flip === best.flip && turnGap(q.turn, best.turn) > 20), mirror = few.find(q => q.flip !== best.flip), gap = (other ? other.score : 1) - best.score, sides = (mirror ? mirror.score : 1) - best.score;
  return { ready: true, turn: (best.turn + 360) % 360, flip: best.flip, score: best.score, gap, sides, seen: P.length, sure: best.flip === side && best.score < .3 && gap > .1 && sides > -.03 && P.length >= 45, upside: sides < -.15 && P.length >= 60 };
}
// Sure only when the first and the second half of what it saw say the same
export function aimSure(H, at, points, pairs = []) {
  const r = aim(H, at, points, pairs); if (!r.ready || !r.sure) return r; const h = Math.floor(points.length / 2), two = [points.slice(0, h), points.slice(h)].map(l => aim(H, at, l));
  return { ...r, sure: two.every(q => q.ready && turnGap(q.turn, r.turn) < 22) };
}
// The bits of open floor a module at p watches (its sight ends at walls and closed doors), as cells of the plan.
export function covers(H, p, reach = 16) { const o = [], c = Math.cos(p.turn * Math.PI / 180), s = Math.sin(p.turn * Math.PI / 180); for (let k = 0; k < H.room.length; k++) if (H.room[k]) { const [a, b] = cellAt(k), dx = a - p.x, dy = b - p.y, r = Math.hypot(dx, dy); if (r < reach && r > .5 && (dx * c + dy * s) / r > .5 && sees(H.shut, p.x, p.y, a, b)) o.push(k); } return o; }
// Good places for modules on one floor: the planned ones if the house file has them, or else worked out here. Only those that
// would add something to what the modules in place (have) already watch. Small rooms and closets count for less.
export function suggest(H, floor, have = []) {
  const got = new Set(have.flatMap(p => covers(H, p))), size = new Map(); for (const r of H.room) if (r) size.set(r, (size.get(r) || 0) + G * G); const worth = k => got.has(k) ? 0 : size.get(H.room[k]) < 45 ? .15 : 1, all = [...H.room.keys()].filter(k => H.room[k]);
  const name = l => { const n = new Map(); for (const k of l) n.set(H.room[k], (n.get(H.room[k]) || 0) + 1); return [...n].filter(([, v]) => v > l.length * .25).sort((a, b) => b[1] - a[1]).map(e => e[0]).slice(0, 2); };
  if (floor.spots?.length) return floor.spots.flatMap((s, i) => { const l = covers(H, s), fresh = l.filter(k => !got.has(k)).length; return fresh < l.length * .45 ? [] : [{ x: s.x, y: s.y, turn: s.turn, n: i + 1, rooms: [s.room], area: Math.round(l.length * G * G) }]; });
  const cand = []; H.spots.forEach((s, i) => { if (i % 2) return; for (const t of [-45, -20, 0, 20, 45]) { const p = { x: s.x, y: s.y, turn: (s.face + t + 360) % 360 }; cand.push({ p, l: covers(H, p) }); } });
  const out = []; while (out.length < 6) { let best = null, v = 0; for (const c of cand) { let w = 0; for (const k of c.l) w += worth(k); if (w > v) { v = w; best = c; } } if (!best || v * G * G < 55) break; const rooms = name(best.l.filter(k => !got.has(k))); for (const k of best.l) got.add(k); out.push({ ...best.p, n: out.length + 1, rooms, area: Math.round(best.l.length * G * G) }); } return out;
}
