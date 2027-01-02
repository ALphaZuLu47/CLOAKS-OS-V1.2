// The house in 3D. It only draws: what is on, who is where and what the buttons do is decided in app.js.
// Measurements are feet on the floor plan (x to the right, y up the page); heights are metres above that floor.
import * as T from './vendor/three.js';
import { OrbitControls } from './vendor/OrbitControls.js';
import { GLTFLoader } from './vendor/GLTFLoader.js';
import { inPoly } from './locate.js';
export const FT = .3048;
const APART = 4.2, REACH = 15;

export async function createScene({ canvas, marks, house, glb, calm }) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: 'high-performance' });
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFSoftShadowMap; renderer.shadowMap.autoUpdate = false;
  renderer.toneMapping = T.ACESFilmicToneMapping; renderer.setClearColor(0, 0);
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(34, 1, .3, 260), controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true; controls.dampingFactor = .09; controls.maxPolarAngle = Math.PI * .47; controls.minDistance = 3; controls.maxDistance = 75; controls.autoRotateSpeed = .35;
  const sky = new T.HemisphereLight('#ffffff', '#b9ad9c', 1.25), sun = new T.DirectionalLight('#fff1dc', 2.2); scene.add(sky, sun, sun.target);
  sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.normalBias = .035; sun.shadow.bias = -.0004;
  const root = new T.Group(); root.rotation.y = house.turn * Math.PI / 180; scene.add(root);

  // ---- the shapes from the house file, and a group for each floor
  const model = (await new GLTFLoader().parseAsync(glb, '')).scene, parts = {};
  for (const g of [...model.children]) { parts[g.userData.name || g.name] = g; g.traverse(o => { if (!o.isMesh) return; o.castShadow = !!o.userData.cast; o.receiveShadow = true; o.matrixAutoUpdate = false; o.material.envMapIntensity = 0; }); }
  const box = new T.Box2(); for (const f of house.floors) for (const p of f.outline) box.expandByPoint(new T.Vector2(p[0] * FT, -p[1] * FT));
  const mid = box.getCenter(new T.Vector2()), span = box.getSize(new T.Vector2()); root.position.copy(new T.Vector3(-mid.x, 0, -mid.y).applyEuler(root.rotation));
  const floors = house.floors.map((f, i) => { const g = new T.Group(); root.add(g); for (const k of ['base', 'low', 'full']) if (parts[`${f.id}.${k}`]) g.add(parts[`${f.id}.${k}`]); const over = new T.Group(); g.add(over); return { ...f, i, g, over, base: f.height }; });
  // ---- a room with a light on is lit from wall to wall, and the rooms around it stay as they are. Each floor has a small map from above
  // of its lit rooms; every surface looks itself up there, a little way out from its own face, so a wall is lit only on the lit side.
  const MAP = 320, lo = box.min.clone().subScalar(1), wide = box.max.clone().addScalar(1).sub(lo);
  for (const f of floors) {
    const c = document.createElement('canvas'); c.width = c.height = MAP; f.glow = c.getContext('2d'); f.tex = new T.CanvasTexture(c); f.tex.flipY = false; f.tex.generateMipmaps = false; f.tex.minFilter = T.LinearFilter; f.lit = new Map(); f.seen = '';
    f.u = { roomMap: { value: f.tex }, roomK: { value: 0 }, roomLo: { value: lo }, roomWide: { value: wide }, roomInv: { value: new T.Matrix4() } }; const own = new Map();
    f.g.traverse(o => { if (!o.isMesh || o.material.transparent) return; let m = own.get(o.material); if (!m) { m = o.material.clone(); own.set(o.material, m); m.envMapIntensity = 0; m.customProgramCacheKey = () => 'rooms'; m.onBeforeCompile = s => { Object.assign(s.uniforms, f.u);
      s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nuniform mat4 roomInv;varying vec3 roomP,roomN;').replace('#include <project_vertex>', '#include <project_vertex>\nmat4 roomM=roomInv*modelMatrix;roomP=(roomM*vec4(transformed,1.)).xyz;roomN=mat3(roomM)*objectNormal;');
      s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D roomMap;uniform float roomK;uniform vec2 roomLo,roomWide;varying vec3 roomP,roomN;').replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\nif(roomK>.001){vec3 n=normalize(roomN);vec3 l=texture2D(roomMap,(roomP.xz+n.xz*.16-roomLo)/roomWide).rgb;totalEmissiveRadiance+=diffuseColor.rgb*l*l*roomK*(.74+.26*n.y+.07*n.x);}'); }; } o.material = m; });
  }
  const byId = Object.fromEntries(floors.map(f => [f.id, f])), stairs = new T.Group(); root.add(stairs); for (const k of ['stairs', 'stairs.tall']) if (parts[k]) stairs.add(parts[k]);
  { const r = Math.max(span.x, span.y) * 1.5, c = document.createElement('canvas'); c.width = c.height = 512; const g = c.getContext('2d'), q = g.createRadialGradient(256, 256, 40, 256, 256, 256); q.addColorStop(0, 'rgba(150,158,172,.26)'); q.addColorStop(.55, 'rgba(120,128,142,.10)'); q.addColorStop(1, 'rgba(120,128,142,0)'); g.fillStyle = q; g.fillRect(0, 0, 512, 512); g.strokeStyle = 'rgba(200,206,216,.10)'; g.lineWidth = 1; for (const k of [110, 170, 230]) { g.beginPath(); g.arc(256, 256, k, 0, 7); g.stroke(); }
    const m = new T.Mesh(new T.CircleGeometry(r, 64), new T.MeshBasicMaterial({ map: new T.CanvasTexture(c), transparent: true, depthWrite: false, toneMapped: false })); m.rotation.x = -Math.PI / 2; m.position.y = -.22; m.renderOrder = -2; m.name = 'ground'; scene.add(m);
    const s = new T.Mesh(new T.CircleGeometry(r, 48), new T.ShadowMaterial({ opacity: .38 })); s.rotation.x = -Math.PI / 2; s.position.y = -.21; s.receiveShadow = true; s.renderOrder = -1; scene.add(s); }

  // ---- drawing only when something changed
  let dirty = 4, slow = 0, ratio = 0, shadow = true; const wake = (n = 2) => { dirty = Math.max(dirty, n); };
  controls.addEventListener('change', () => wake(2));

  // ---- which floors show, and how
  const view = { show: floors.length > 1 ? 'apart' : floors[0].id, full: false, top: false };
  function lay() {
    const all = view.show === 'both' || view.show === 'apart';
    floors.forEach((f, i) => {
      f.on = all || view.show === f.id; f.g.visible = f.on; f.lift = view.show === 'apart' ? i * APART : 0; f.covered = view.show === 'both' && i < floors.length - 1; const full = view.full || f.covered;
      for (const [k, v] of [['low', !full], ['full', full]]) if (parts[`${f.id}.${k}`]) parts[`${f.id}.${k}`].visible = v; });
    if (parts['stairs.tall']) parts['stairs.tall'].visible = view.show !== floors[0].id || view.full;
    stairs.visible = true; shadow = true; wake(30);
  }
  floors.forEach(f => { f.at = 0; f.lift = 0; });

  // ---- light from lamps: it spreads over the floor to the walls and out through open doorways, as real light does
  // the doors to the outside are kept shut, so a lamp indoors doesn't shine out on the path
  const outside = (f, w, along, o) => { const m = (o.from + o.to) / 2, [x, y] = along ? [m, w.y0] : [w.x0, m]; return (f.doors || []).some(([a, b]) => Math.hypot(a - x, b - y) < 1.5); };
  const sight = new Map(); const segs = f => sight.get(f.id) || (sight.set(f.id, f.walls.flatMap(w => { if (w.h < 2) return []; const dx = w.x1 - w.x0, dy = w.y1 - w.y0, along = Math.abs(dx) > Math.abs(dy), at = v => along ? (v - w.x0) / dx : (v - w.y0) / dy, o = []; let p = 0; for (const [a, b] of [...w.ops.filter(o => ['arch', 'door', 'opening', 'shower'].includes(o.kind) && !outside(f, w, along, o)).map(o => [at(o.from), at(o.to)].sort((a, b) => a - b)).sort((a, b) => a[0] - b[0]), [1, 1]]) { if (a - p > .001) o.push([w.x0 + dx * p, w.y0 + dy * p, w.x0 + dx * a, w.y0 + dy * a]); p = b; } return o; })), sight.get(f.id));
  function reachOf(f, x, y, far, from = 0, to = 360, step = 3) { const pts = []; for (let a = from; a <= to; a += step) { const t = a * Math.PI / 180, c = Math.cos(t), s = Math.sin(t); let r = far; for (const [x0, y0, x1, y1] of segs(f)) { const ex = x1 - x0, ey = y1 - y0, D = c * ey - s * ex; if (Math.abs(D) < 1e-9) continue; const d = ((x0 - x) * ey - (y0 - y) * ex) / D, u = ((x0 - x) * s - (y0 - y) * c) / D; if (d > .05 && d < r && u >= 0 && u <= 1) r = d; } pts.push([x + c * r, y + s * r]); } return pts; }
  const fan = (cx, cy, pts, h) => { const v = [cx * FT, h, -cy * FT], ix = []; for (const [x, y] of pts) v.push(x * FT, h, -y * FT); for (let k = 1; k < pts.length; k++) ix.push(0, k, k + 1); const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(v, 3)); g.setIndex(ix); return g; };
  const glowMat = () => new T.ShaderMaterial({ uniforms: { c: { value: new T.Color() }, k: { value: 0 }, o: { value: new T.Vector2() }, r: { value: REACH * FT } }, vertexShader: 'varying vec2 p;void main(){p=position.xz;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}', fragmentShader: 'uniform vec3 c;uniform float k,r;uniform vec2 o;varying vec2 p;void main(){float d=clamp(1.-distance(p,o)/r,0.,1.);gl_FragColor=vec4(c*k*d*d*(.35+.65*d),1.);\n#include <colorspace_fragment>\n}', blending: T.AdditiveBlending, transparent: true, depthWrite: false, side: T.DoubleSide });
  const dot = (() => { const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d'), q = g.createRadialGradient(32, 32, 0, 32, 32, 32); q.addColorStop(0, 'rgba(255,255,255,1)'); q.addColorStop(.25, 'rgba(255,255,255,.55)'); q.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = q; g.fillRect(0, 0, 64, 64); return new T.CanvasTexture(c); })();
  const lamps = new Map(), bulbs = Array.from({ length: 6 }, () => { const l = new T.PointLight('#fff', 0, 3, 1.8); scene.add(l); return l; });
  function setLights(list) {
    const keep = new Set(list.map(l => l.id)); for (const [id, l] of lamps) if (!keep.has(id)) { l.g.removeFromParent(); l.pool.geometry.dispose(); lamps.delete(id); }
    for (const l of list) { const f = byId[l.floor]; if (!f) continue; let o = lamps.get(l.id);
      const key = [l.floor, l.x, l.y, l.h].join(); if (o && o.key !== key) { o.g.removeFromParent(); o.pool.geometry.dispose(); lamps.delete(l.id); o = null; }
      if (!o) { const g = new T.Group(), pool = new T.Mesh(fan(l.x, l.y, reachOf(f, l.x, l.y, REACH), .035), glowMat()), halo = new T.Sprite(new T.SpriteMaterial({ map: dot, blending: T.AdditiveBlending, transparent: true, depthWrite: false })); pool.material.uniforms.o.value.set(l.x * FT, -l.y * FT); pool.renderOrder = 3; halo.position.set(l.x * FT, Math.min(l.h, 2.3), -l.y * FT); halo.renderOrder = 6; g.add(pool, halo); f.over.add(g); o = { key, g, pool, halo, now: 0 }; lamps.set(l.id, o); }
      o.want = l.level; o.color = new T.Color(l.color); o.floor = f; o.pos = l; }
    wake(40);
  }
  function setRooms(list) {
    for (const f of floors) for (const o of f.lit.values()) o.want = 0;
    for (const r of list) { const f = byId[r.floor], room = f?.rooms.find(q => q.name === r.name); if (!room) continue; let o = f.lit.get(r.name); if (!o) f.lit.set(r.name, o = { now: 0, parts: room.parts }); o.want = r.level; o.c = new T.Color(r.color).lerp(new T.Color('#fff4e4'), .45).getStyle(); }
    wake(40);
  }
  function roomStep(at) { let moving = false; const px = (x, y) => [(x * FT - lo.x) / wide.x * MAP, (-y * FT - lo.y) / wide.y * MAP];
    for (const f of floors) { for (const o of f.lit.values()) { const d = o.want - o.now; if (Math.abs(d) > .004) { o.now += d * (calm || at ? 1 : .14); moving = true; } else o.now = o.want; }
      const key = [...f.lit].map(([n, o]) => n + o.now.toFixed(3) + o.c).join(); f.u.roomInv.value.copy(f.g.matrixWorld).invert(); f.u.roomK.value = f.lit.size ? .06 + night * 1.0 : 0; if (key === f.seen) continue; f.seen = key; const g = f.glow; g.globalCompositeOperation = 'source-over'; g.fillStyle = '#000'; g.fillRect(0, 0, MAP, MAP); g.globalCompositeOperation = 'lighten'; g.lineWidth = 2.2; g.lineJoin = 'round';
      for (const o of f.lit.values()) { if (o.now < .005) continue; g.globalAlpha = Math.sqrt(o.now); g.fillStyle = g.strokeStyle = o.c; for (const p of o.parts) { g.beginPath(); p.forEach(([x, y], i) => g[i ? 'lineTo' : 'moveTo'](...px(x, y))); g.closePath(); g.fill(); g.stroke(); } } g.globalAlpha = 1; f.tex.needsUpdate = true; }
    return moving; }
  function lampStep() { let moving = roomStep(); const lit = []; for (const o of lamps.values()) { const d = o.want - o.now; if (Math.abs(d) > .004) { o.now += d * (calm ? 1 : .14); moving = true; } else o.now = o.want; const dark = .32 + night * .95; o.pool.material.uniforms.k.value = o.now * dark * .42; o.pool.material.uniforms.c.value.copy(o.color); o.pool.visible = o.now > .01; o.halo.visible = o.now > .01; o.halo.material.color.copy(o.color); o.halo.material.opacity = o.now * (.35 + night * .6); o.halo.scale.setScalar(.45 + o.now * .75); if (o.now > .02 && o.floor.on) lit.push(o); }
    lit.sort((a, b) => b.now - a.now); bulbs.forEach((b, i) => { const o = lit[i]; b.intensity = o && ratio >= 1 ? o.now * night * .9 : 0; if (o) { b.color.copy(o.color); b.position.set(o.pos.x * FT, Math.min(o.pos.h, 1.9), -o.pos.y * FT); o.floor.g.localToWorld(b.position); } }); return moving; }

  // ---- day and night
  let night = 0, nightWant = 0; const DAY = { s: new T.Color('#fff1dc'), h: new T.Color('#ffffff') }, NIGHT = { s: new T.Color('#8fa9e8'), h: new T.Color('#7f92c4') };
  function sky_() { sky.color.lerpColors(DAY.h, NIGHT.h, night); sky.intensity = 1.2 - night * .72; sun.color.lerpColors(DAY.s, NIGHT.s, night); sun.intensity = 2.1 - night * 1.62; renderer.toneMappingExposure = 1 + night * .1; }
  const setNight = k => { nightWant = k; wake(60); };

  // ---- people
  const folk = new Map(), figure = () => { const g = new T.Group(), m = new T.MeshStandardMaterial({ color: '#6aa5ff', emissive: '#2f6fe0', emissiveIntensity: .75, roughness: .45, transparent: true }), b = new T.Mesh(new T.CapsuleGeometry(.17, .75, 6, 18), m), h = new T.Mesh(new T.SphereGeometry(.13, 20, 16), m), r = new T.Mesh(new T.RingGeometry(.3, .345, 48), new T.MeshBasicMaterial({ color: '#8dbbff', transparent: true, opacity: .8, depthWrite: false, toneMapped: false })), w = r.clone(); w.material = r.material.clone(); b.position.y = .62; h.position.y = 1.36; for (const q of [r, w]) { q.rotation.x = -Math.PI / 2; q.position.y = .05; q.renderOrder = 5; } g.add(b, h, r, w);
    const N = 40, tg = new T.BufferGeometry(); tg.setAttribute('position', new T.BufferAttribute(new Float32Array(N * 3), 3)); tg.setAttribute('color', new T.BufferAttribute(new Float32Array(N * 4), 4)); const trail = new T.Line(tg, new T.LineBasicMaterial({ vertexColors: true, transparent: true, depthWrite: false, toneMapped: false })); trail.frustumCulled = false; trail.renderOrder = 4; return { g, m, r, w, trail, path: [] }; };
  function setPeople(list, jump) { const keep = new Set(list.map(p => p.id)); for (const [id, p] of folk) if (!keep.has(id)) { p.g.removeFromParent(); p.trail.removeFromParent(); p.trail.geometry.dispose(); folk.delete(id); wake(4); }
    for (const p of list) { const f = byId[p.floor]; if (!f) continue; let o = folk.get(p.id); if (!o) { o = figure(); o.g.position.set(p.x * FT, 0, -p.y * FT); folk.set(p.id, o); } if (o.floor !== f) { f.over.add(o.g, o.trail); o.floor = f; o.path = []; jump = true; } o.x = p.x * FT; o.z = -p.y * FT; o.quiet = p.quiet; if (jump) { o.g.position.set(o.x, 0, o.z); o.path = []; } }
    if (list.length) wake(8); }
  function peopleStep(now) { let moving = false; for (const o of folk.values()) { const p = o.g.position, dx = o.x - p.x, dz = o.z - p.z; if (Math.abs(dx) + Math.abs(dz) > .004) { p.x += dx * .13; p.z += dz * .13; moving = true; } o.m.opacity = o.quiet ? .32 : 1; o.m.emissiveIntensity = o.quiet ? .2 : .55 + night * .5; o.r.material.opacity = o.quiet ? .3 : .85; const t = now / 1900 % 1; o.w.visible = !o.quiet && !calm; o.w.scale.setScalar(1 + t * 2.2); o.w.material.opacity = .5 * (1 - t); if (!o.quiet && !calm) moving = true;
      const l = o.path[o.path.length - 1]; if (!o.quiet && (!l || Math.hypot(l[0] - p.x, l[1] - p.z) > .16)) { o.path.push([p.x, p.z, now]); if (o.path.length > 40) o.path.shift(); } while (o.path.length && now - o.path[0][2] > 14000) o.path.shift();
      const a = o.trail.geometry.attributes, n = o.path.length; for (let i = 0; i < n; i++) { a.position.setXYZ(i, o.path[i][0], .06, o.path[i][1]); a.color.setXYZW(i, .55, .74, 1, .85 * i / n); } a.position.needsUpdate = a.color.needsUpdate = true; o.trail.geometry.setDrawRange(0, n); } return moving; }

  // ---- washes of colour over rooms, and other flat things on the floor (kind: a name for each layer)
  const washes = new Map();
  function wash(kind, items) { const old = washes.get(kind) || []; for (const m of old) { m.removeFromParent(); m.geometry.dispose(); m.material.dispose(); } washes.set(kind, items.flatMap(({ floor, poly, color, alpha = .3, h = .02, pulse, line }) => { const f = byId[floor]; if (!f) return []; const s = new T.Shape(poly.map(([x, y]) => new T.Vector2(x * FT, y * FT))), g = line ? new T.BufferGeometry().setFromPoints(poly.map(([x, y]) => new T.Vector3(x * FT, h, -y * FT))) : new T.ShapeGeometry(s); const m = line ? new T.LineLoop(g, new T.LineBasicMaterial({ color, transparent: true, opacity: alpha, toneMapped: false })) : new T.Mesh(g, new T.MeshBasicMaterial({ color, transparent: true, opacity: alpha, depthWrite: false, side: T.DoubleSide, toneMapped: false })); if (!line) { m.rotation.x = -Math.PI / 2; m.position.y = h; } m.renderOrder = 2; m.userData = { pulse, alpha }; f.over.add(m); return [m]; })); wake(3); }
  function sheet(kind, byFloor) { for (const m of washes.get(kind) || []) { m.removeFromParent(); m.geometry.dispose(); m.material.map?.dispose(); m.material.dispose(); } washes.set(kind, Object.entries(byFloor || {}).map(([id, { canvas: c, x0, y0, x1, y1 }]) => { const m = new T.Mesh(new T.PlaneGeometry((x1 - x0) * FT, (y1 - y0) * FT), new T.MeshBasicMaterial({ map: new T.CanvasTexture(c), transparent: true, depthWrite: false, toneMapped: false })); m.material.map.colorSpace = T.SRGBColorSpace; m.rotation.x = -Math.PI / 2; m.position.set((x0 + x1) / 2 * FT, .045, -(y0 + y1) / 2 * FT); m.renderOrder = 2; m.userData = { alpha: 1 }; byId[id].over.add(m); return m; })); wake(3); }

  // ---- buttons and names that stick to a place in the house
  const pins = new Map(), V = new T.Vector3();
  function pin(id, el, floor, x, y, h, o = {}) { let p = pins.get(id); if (!p) { pins.set(id, p = {}); } if (p.el !== el) { p.el?.remove(); p.el = el; marks.append(el); p.shown = null; } Object.assign(p, { floor: byId[floor], x, y, h, under: undefined, rank: 5, ...o }); wake(2); }
  function unpin(id) { const p = pins.get(id); if (p) { p.el.remove(); pins.delete(id); wake(2); } }
  let W = 1, H = 1, pad = { l: 0, r: 0, t: 0, b: 0 }, tidyAt = 0;
  const hidden = p => p.floor.covered && floors.slice(p.floor.i + 1).some(f => inPoly(p.x, p.y, f.outline));
  function place(now) { const boxes = []; const tidy = now - tidyAt > 180; if (tidy) tidyAt = now;
    for (const p of pins.values()) { const on = p.floor && p.floor.on && !p.off; let show = on; if (on) { V.set(p.x * FT, p.h, -p.y * FT); p.floor.g.localToWorld(V); V.project(camera); show = V.z < 1 && Math.abs(V.x) < 1.15 && Math.abs(V.y) < 1.15; }
      if (show && p.under === undefined) { p.under = hidden(p); p.el.classList.toggle('under', p.under); }
      if (show && p.under && p.label) show = false; if (show !== p.shown) { p.el.style.display = show ? '' : 'none'; p.shown = show; } if (!show) continue;
      p.sx = (V.x + 1) / 2 * W; p.sy = (1 - V.y) / 2 * H; p.el.style.transform = `translate(-50%,-50%) translate(${p.sx.toFixed(1)}px,${p.sy.toFixed(1)}px)`; p.el.style.zIndex = Math.round((1 - V.z) * 1e5 % 9e4); if (tidy) boxes.push(p); }
    if (tidy) { const kept = []; for (const p of boxes.sort((a, b) => a.rank - b.rank)) { const w = p.el.offsetWidth / 2, h = p.el.offsetHeight / 2, q = [p.sx - w, p.sy - h, p.sx + w, p.sy + h]; const hit = p.label && kept.some(k => q[0] < k[2] && q[2] > k[0] && q[1] < k[3] && q[3] > k[1]); p.el.style.visibility = hit ? 'hidden' : ''; if (!hit) kept.push(q); } } }

  // ---- the camera
  let trip = null; const radius = () => Math.hypot(span.x, span.y) / 2;
  function home(go = true) { const n = floors.length, top = view.top, show = view.show, R = radius(), a = (W - pad.l - pad.r) / Math.max(1, H - pad.t - pad.b), t = Math.tan(camera.fov * Math.PI / 360) * (H - pad.t - pad.b) / H; const up = show === 'apart' ? (n - 1) * (APART + floors[n - 1].base / Math.max(1, n - 1)) : show === 'both' ? floors[n - 1].base : 0; const f = byId[show], r = R * (show === 'apart' && !top ? 1.16 : f ? .9 : .97), to = new T.Vector3(0, f ? f.base : up / 2, 0); if (f) { const b = new T.Box2(); for (const p of f.outline) { V.set(p[0] * FT, 0, -p[1] * FT); root.localToWorld(V); b.expandByPoint(new T.Vector2(V.x, V.z)); } const c = b.getCenter(new T.Vector2()); to.x = c.x; to.z = c.y; }
    const d = r * (top ? 1 : 1.02) / t / Math.min(top ? 1 : 1.25, a), dir = top ? new T.Vector3(0, 1, .0001) : new T.Vector3(.34, show === 'apart' ? .62 : .95, .95).normalize(); fly(to.clone().addScaledVector(dir, d), to, go); }
  function fly(pos, to, go = true) { controls.enabled = !view.top || true; if (!go || calm) { camera.position.copy(pos); controls.target.copy(to); trip = null; controls.update(); wake(6); return; } trip = { p0: camera.position.clone(), t0: controls.target.clone(), p1: pos, t1: to, k: 0 }; wake(6); }
  function flyTo(floor, x, y, near = 9) { const f = byId[floor]; V.set(x * FT, .6, -y * FT); f.g.localToWorld(V); const to = V.clone(), d = camera.position.clone().sub(controls.target).normalize(); if (view.top) d.set(0, 1, .0001); else { d.y = Math.max(d.y, .75); d.normalize(); } fly(to.clone().addScaledVector(d, near), to); }
  canvas.addEventListener('pointerdown', () => { trip = null; });

  // ---- what is under a finger
  const ray = new T.Raycaster(), P = new T.Plane();
  function pick(cx, cy, on) { ray.setFromCamera(new T.Vector2(cx / W * 2 - 1, 1 - cy / H * 2), camera); for (const f of [...floors].reverse()) { if (!f.on || on && f.id !== on) continue; V.set(0, 0, 0); f.g.localToWorld(V); P.set(new T.Vector3(0, 1, 0), -V.y); const q = ray.ray.intersectPlane(P, new T.Vector3()); if (!q) continue; f.g.worldToLocal(q); const x = q.x / FT, y = -q.z / FT; if (on || inPoly(x, y, f.outline)) return { floor: f.id, x, y }; } return null; }

  // ---- size and quality
  function size(p) { if (p) pad = p; W = canvas.clientWidth || innerWidth; H = canvas.clientHeight || innerHeight; const best = Math.min(devicePixelRatio || 1, 2); if (!ratio) ratio = best; renderer.setPixelRatio(Math.min(ratio, best)); renderer.setSize(W, H, false); camera.aspect = W / H; camera.setViewOffset(W, H, (pad.r - pad.l) / 2, (pad.b - pad.t) / 2, W, H); wake(4); }
  function sunAt() { const r = radius() + 1, hi = floors.reduce((a, f) => f.on ? f.base + f.at : a, 0); sun.position.set(-9, 20 + hi, 9); sun.target.position.set(0, hi / 2, 0); Object.assign(sun.shadow.camera, { left: -r - 2, right: r + 2, top: r + 3 + hi / 2, bottom: -r - 2 - hi / 2, near: 1, far: 60 }); sun.shadow.camera.updateProjectionMatrix(); }
  let last = 0, sum = 0, count = 0; const hooks = [];
  function tick(now) { requestAnimationFrame(tick); const dt = now - last; last = now;
    let busy = false; if (trip) { trip.k = Math.min(1, trip.k + Math.min(dt, 60) / 750); const e = 1 - (1 - trip.k) ** 3; camera.position.lerpVectors(trip.p0, trip.p1, e); controls.target.lerpVectors(trip.t0, trip.t1, e); if (trip.k >= 1) trip = null; busy = true; }
    controls.update(); if (controls.autoRotate) busy = true;
    for (const f of floors) { const d = f.lift - f.at; if (Math.abs(d) > .003) { f.at += calm ? d : d * .12; busy = shadow = true; } else f.at = f.lift; f.g.position.y = f.base + f.at; }
    if (Math.abs(nightWant - night) > .003) { night += (nightWant - night) * (calm ? 1 : .04); busy = true; } else night = nightWant;
    if (peopleStep(now)) busy = true; if (lampStep()) busy = true;
    for (const l of washes.values()) for (const m of l) if (m.userData.pulse) { m.material.opacity = m.userData.alpha * (calm ? 1 : .55 + .45 * Math.sin(now / 1000 * m.userData.pulse)); busy = true; }
    if (busy) wake(1); if (dirty <= 0) return; dirty--;
    sky_(); if (shadow) { sunAt(); renderer.shadowMap.needsUpdate = true; shadow = false; }
    renderer.render(scene, camera); place(now); for (const h of hooks) h(now);
    // too slow for this graphics chip: draw fewer dots rather than stutter
    if (dt < 400) { sum += dt; if (++count >= 40) { const ms = sum / count; if (ms > 45 && ratio > .7) { ratio = Math.max(.7, ratio * .8); size(); } else if (ms > 60 && ratio <= .7 && !slow) { slow = 1; renderer.shadowMap.enabled = false; scene.traverse(o => { if (o.material) o.material.needsUpdate = true; }); } sum = count = 0; } } }

  // ---- stills of one floor from where the view usually starts (picture.js)
  function studio(id, w, h) {
    view.show = id; view.full = view.top = false; lay(); ratio = 1; renderer.setPixelRatio(1); renderer.setSize(w, h, false); camera.clearViewOffset(); camera.aspect = w / h; camera.updateProjectionMatrix(); scene.getObjectByName('ground').visible = false;
    floors.forEach(f => { f.at = f.lift; f.g.position.y = f.base + f.at; }); scene.updateMatrixWorld(true);
    const f = byId[id], spot = (x, y, z) => f.g.localToWorld(new T.Vector3(x * FT, z, -y * FT)), pts = f.outline.flatMap(([x, y]) => [spot(x, y, 0), spot(x, y, 1.4)]), to = new T.Box3().setFromPoints(pts).getCenter(new T.Vector3()), dir = new T.Vector3(.34, .95, .95).normalize(); let near = 2, far = 200;
    for (let i = 0; i < 26; i++) { const d = (near + far) / 2; camera.position.copy(to).addScaledVector(dir, d); camera.lookAt(to); camera.updateMatrixWorld(); if (pts.every(p => { const q = p.clone().project(camera); return Math.abs(q.x) < .95 && Math.abs(q.y) < .93 && q.z < 1; })) far = d; else near = d; }
    const pos = camera.position.clone().copy(to).addScaledVector(dir, far), stand = () => { camera.position.copy(pos); camera.lookAt(to); camera.updateMatrixWorld(); }; controls.enabled = false; stand();
    return { at(x, y, z) { stand(); const q = spot(x, y, z).project(camera); return [(q.x + 1) / 2 * w, (1 - q.y) / 2 * h]; },
      shoot(k, lamp) { night = nightWant = k; for (const [i, o] of lamps) o.now = o.want = i === lamp ? 1 : 0; roomStep(true); lampStep(); for (const o of lamps.values()) o.halo.visible = false; sky_(); stand(); sunAt(); renderer.shadowMap.needsUpdate = true; renderer.render(scene, camera); return canvas; } };
  }
  size(); lay(); floors.forEach(f => { f.at = f.lift; }); home(false); requestAnimationFrame(tick);
  return { kind: '3d', floors: floors.map(f => f.id), view, setLights, setRooms, setPeople, setNight, wash, sheet, pin, unpin, pick, flyTo, reach: (floor, ...a) => reachOf(byId[floor], ...a), size, home, wake, studio,
    show(v) { Object.assign(view, v); lay(); for (const p of pins.values()) p.under = undefined; controls.enableRotate = !view.top; if ('show' in v || 'top' in v) home(); }, turning(on) { controls.autoRotate = on && !view.top; wake(3); }, hideLabels(on) { for (const p of pins.values()) if (p.label) p.off = on; wake(3); }, onFrame: f => hooks.push(f), get turningNow() { return controls.autoRotate; } };
}
