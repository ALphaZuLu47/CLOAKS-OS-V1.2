// Runs the "where is this module" work beside the page, so the 3D view never stutters.
import * as L from './locate.js';
const houses = new Map(); let floors = [];
onmessage = ({ data: d }) => {
  if (d.floors) { floors = d.floors; L.gridFor(floors); houses.clear(); return; }
  if (!houses.has(d.floor)) houses.set(d.floor, L.makeHouse(floors.find(f => f.id === d.floor)));
  const H = houses.get(d.floor), r = L.locateEither(H, d.points, d.pairs), old = d.old;
  postMessage({ n: d.n, r, moved: !!old && r.ready && L.moved(old, r, d.pairs), still: old ? L.stillThere(H, old, (old.flip ? L.flipped(d.points) : d.points).slice(-400)) : null });
};
