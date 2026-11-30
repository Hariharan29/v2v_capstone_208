/* map_probe.js — drive LiveMap.render() against a stubbed DOM.
 *
 *     node benchmark/live/map_probe.js
 *
 * NOT part of the Python suite, deliberately: the suite runs on the fleet
 * machine with no Node, and a check that skips would break the "nothing
 * skipped" property the suite is worth having for. `test_phase48`'s [MP] block
 * asserts the SOURCE properties in Python; this asserts the RENDERED result,
 * which is the half a static test cannot reach.
 *
 *
 * node --check proves the file parses. It does not prove render() runs, and
 * every defect H.145 fixed lived INSIDE render(). This calls it with a
 * realistic document and reports what the SVG actually contains.
 */
'use strict';

const els = [];
function mkEl(tag) {
  const e = {
    tagName: tag, attrs: {}, children: [], _text: '',
    setAttribute(k, v) { this.attrs[k] = v; },
    appendChild(c) { this.children.push(c); return c; },
    set textContent(v) { this._text = String(v); },
    get textContent() { return this._text; },
    // A real element DROPS its children when innerHTML is assigned, and
    // render() clears the panel that way before repainting. Without this the
    // stub accumulated every render's SVG and children[0] was the FIRST one —
    // so an async repaint looked like it had drawn nothing.
    set innerHTML(v) { this._html = String(v); if (v === '') this.children = []; },
    get innerHTML() { return this._html || ''; },
    style: { cssText: '' },
    clientWidth: 1368,
  };
  els.push(e);
  return e;
}

global.window = {};
global.getComputedStyle = () => ({ getPropertyValue: () => '#123456' });
global.document = {
  documentElement: {},
  createElementNS: (ns, tag) => mkEl(tag),
  createElement: tag => mkEl(tag),
};

require(require('path').join(__dirname, 'map.js'));
const M = window.LiveMap;

// A fleet on highway_7, at the real coordinate magnitudes, moving north.
const positions = {};
for (let i = 1; i <= 6; i++) {
  const x0 = 216200 + i * 40, y0 = 449900 + i * 260;
  const trail = [];
  for (let t = 0; t < 12; t++) trail.push([x0 + t * 0.7, y0 + t * 18]);
  positions['vehicle_0' + i] = {
    x: trail[11][0], y: trail[11][1], z: 0,
    hdg: 5.0,                       // degrees: nearly due north
    spd: 18 + i, mode: 'normal', n: 40, age_s: 0.4,
    stale: i === 5,                 // one stale
    trail,
  };
}
// one attacker that teleports — the wrap artefact the map draws as evidence
positions.attacker_01 = {
  x: 216500, y: 451500, z: 0, hdg: 185.0, spd: 30, mode: 'secure', n: 25,
  age_s: 0.2, stale: false,
  trail: [[216500, 450000], [216505, 450020], [216510, 451480],
          [216500, 451500]],
};

// H.150 — the road underlay. The map fetches it once per scenario from
// /api/road, so the probe stubs fetch and resolves it synchronously enough to
// observe the repaint. Points are laid along the same corridor the fleet is
// driving, plus one far outside the frame to prove the clip.
const roadPoints = [];
for (let t = 0; t < 900; t++) {
  roadPoints.push([216180 + (t % 7) * 22, 449850 + t * 2.4]);
}
roadPoints.push([999999, 999999]);        // must be clipped away

let fetchCalls = 0;
global.fetch = (url) => {
  fetchCalls++;
  return Promise.resolve({
    ok: true,
    json: () => Promise.resolve({
      available: true, scenario: 'highway_7', split: 'Test',
      points: roadPoints, n_points: roadPoints.length,
    }),
  });
};

const root = mkEl('div');
const cap = mkEl('p');
const doc = {
  mode: 'live',
  run: { scenario: 'highway_7', scenarios: ['highway_7'] },
  positions,
  subscriber: { verified: 400, failed: 0 },
  blacklisted: ['attacker_01'],
  road: { available: true, state: 'ready', scenario: 'highway_7',
          n_points: roadPoints.length },
};

M.render(root, cap, doc);

const svg = root.children[0];
const kinds = {};
let stroke = {};
(function walk(n) {
  kinds[n.tagName] = (kinds[n.tagName] || 0) + 1;
  if (n.attrs && n.attrs.stroke) stroke[n.attrs.stroke] = (stroke[n.attrs.stroke] || 0) + 1;
  (n.children || []).forEach(walk);
})(svg);

console.log('svg size      ', svg.attrs.width, 'x', svg.attrs.height,
            ' viewBox', svg.attrs.viewBox);
console.log('element kinds ', JSON.stringify(kinds));
console.log('dashed jumps  ',
  countDeep(svg, e => e.attrs['stroke-dasharray'] === '3 3'));
console.log('markers       ', countDeep(svg, e => e.tagName === 'circle'));
console.log('titles/tooltip', countDeep(svg, e => e.tagName === 'title'));
console.log('scale bar     ',
  countDeep(svg, e => e.tagName === 'text' && /\bm$|\bkm$/.test(e.textContent)));
console.log('north arrow   ',
  countDeep(svg, e => e.tagName === 'text' && e.textContent === 'N'));
console.log('legend swatches',
  (root.children[1] && (root.children[1].innerHTML.match(/swatch/g) || []).length));
console.log('caption       ', cap.innerHTML.slice(0, 190).replace(/\s+/g, ' '));

function countDeep(n, pred) {
  let k = pred(n) ? 1 : 0;
  (n.children || []).forEach(c => { k += countDeep(c, pred); });
  return k;
}

// Frame stickiness: render again with a vehicle that has NOT moved and check
// the projection is unchanged.
const before = svg.attrs.height;
M.render(root, cap, doc);
console.log('height stable ', root.children[0].attrs.height === before);

// The underlay arrives asynchronously; give the stubbed promise a turn, then
// look at what the repaint drew.
setTimeout(() => {
  const s2 = root.children[0];
  const paths = [];
  (function walk(n) {
    if (n.tagName === 'path' && n.attrs.d && /h\.01/.test(n.attrs.d)) paths.push(n);
    (n.children || []).forEach(walk);
  })(s2);
  const dots = paths.length ? (paths[0].attrs.d.match(/M/g) || []).length : 0;
  console.log('road fetches  ', fetchCalls, '(must be 1 — once per scenario)');
  console.log('road path     ', paths.length, 'node(s),', dots, 'points drawn');
  console.log('road clipped  ', dots > 0 && dots < roadPoints.length,
              '(the far point must be dropped)');
  console.log('road under    ',
    paths.length ? s2.children.indexOf(paths[0]) === 0 : false,
    '(drawn first, so markers sit on top)');
  console.log('caption road  ',
    /road/i.test(cap.innerHTML) && !/not loaded here/.test(cap.innerHTML));

  // A third render must NOT refetch.
  M.render(root, cap, doc);
  console.log('no refetch    ', fetchCalls === 1);
}, 20);
