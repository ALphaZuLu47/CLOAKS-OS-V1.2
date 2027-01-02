// The stills for the home screen's Live Home widget (see home/picture.py): the floor by day, at night, and the light of each lamp alone.
const W = 1500, H = 1050, NIGHT = .84;          // not quite as dark as in the 3D view: the widget is small
// the 3x3 numbers that turn floor places (x, y) into picture places, from four pairs
function grid(from, to) { const A = []; from.forEach(([x, y], i) => { const [u, v] = to[i]; A.push([x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]); });
  for (let c = 0; c < 8; c++) { let p = c; for (let r = c + 1; r < 8; r++) if (Math.abs(A[r][c]) > Math.abs(A[p][c])) p = r; [A[c], A[p]] = [A[p], A[c]]; for (let r = 0; r < 8; r++) if (r !== c) { const k = A[r][c] / A[c][c]; for (let j = c; j < 9; j++) A[r][j] -= k * A[c][j]; } }
  return [...A.map((r, i) => r[8] / r[i]), 1]; }
const canvas = (w, h) => Object.assign(document.createElement('canvas'), { width: w, height: h });
function crop(from, [x, y, w, h], scale = 1) { const c = canvas(Math.round(w * scale), Math.round(h * scale)); const g = c.getContext('2d'); g.imageSmoothingQuality = 'high'; g.drawImage(from, x, y, w, h, 0, 0, c.width, c.height); return c.toDataURL('image/png'); }

export async function take({ view, floor, lamps, send }) {
  view.setLights(lamps.map(l => ({ ...l, color: '#ffffff', level: 0 }))); const s = view.studio(floor.id, W, H), c = canvas(W, H), g = c.getContext('2d', { willReadFrequently: true });
  const shot = (night, lamp) => { const from = s.shoot(night, lamp); g.clearRect(0, 0, W, H); g.drawImage(from, 0, 0); return g.getImageData(0, 0, W, H); };
  // just the house: the drive and the paths fade away at the edges
  const xy = floor.outline.flatMap(([x, y]) => [s.at(x, y, -.15), s.at(x, y, 1.3)]), pad = 44, x0 = Math.max(0, Math.min(...xy.map(p => p[0])) - pad), y0 = Math.max(0, Math.min(...xy.map(p => p[1])) - pad * 1.3), x1 = Math.min(W, Math.max(...xy.map(p => p[0])) + pad), y1 = Math.min(H, Math.max(...xy.map(p => p[1])) + pad), box = [x0, y0, x1 - x0, y1 - y0].map(Math.round);
  const shape = canvas(W, H), m = shape.getContext('2d'), base = floor.outline.map(([x, y]) => s.at(x, y, -.15)), top = floor.outline.map(([x, y]) => s.at(x, y, 1.3)), draw = pts => { m.beginPath(); pts.forEach(([x, y], i) => i ? m.lineTo(x, y) : m.moveTo(x, y)); m.closePath(); m.fill(); m.stroke(); };
  m.filter = 'blur(13px)'; m.lineWidth = 46; m.lineJoin = 'round'; draw(base); draw(top); base.forEach((p, i) => { const k = (i + 1) % base.length; draw([p, base[k], top[k], top[i]]); }); const keep = m.getImageData(0, 0, W, H).data;
  const soft = im => { for (let i = 3; i < keep.length; i += 4) if (keep[i] < 255) im.data[i] *= keep[i] / 255; g.putImageData(im, 0, 0); return im; };
  const day = soft(shot(0)); if (!day.data.some((v, i) => i % 4 === 3 && v > 200)) throw new Error('nothing was drawn');
  const out = { floor: floor.id, aspect: box[2] / box[3], day: crop(c, box), lamps: {} }; const night = soft(shot(NIGHT)); out.night = crop(c, box);
  const at = h => { const xs = floor.outline.map(p => p[0]), ys = floor.outline.map(p => p[1]), q = [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)], [Math.min(...xs), Math.max(...ys)]]; return grid(q, q.map(([x, y]) => { const [u, v] = s.at(x, y, h); return [(u - box[0]) / box[2], (v - box[1]) / box[3]]; })); };
  out.ground = at(0); out.head = at(1.45);
  for (const l of lamps) { view.setRooms(l.room ? [{ floor: floor.id, name: l.room, color: '#ffffff', level: 1 }] : []); const lit = shot(NIGHT, l.id), d = lit.data, n = night.data; let any = false; for (let i = 0; i < d.length; i += 4) { const r = Math.max(0, d[i] - n[i]), q = Math.max(0, d[i + 1] - n[i + 1]), b = Math.max(0, d[i + 2] - n[i + 2]), m = Math.max(r, q, b); if (m < 2 || n[i + 3] < 200) { d[i + 3] = 0; continue; } any = true; d[i] = r * 255 / m; d[i + 1] = q * 255 / m; d[i + 2] = b * 255 / m; d[i + 3] = Math.min(255, m * 1.15); } if (!any) continue; g.putImageData(lit, 0, 0); out.lamps[l.id] = crop(c, box, .6); await new Promise(r => setTimeout(r)); }
  await send(out);
}
