/* map.js — the live map (DASHBOARD_SPEC §8)
 *
 * WHAT IT DRAWS, AND WHAT IT REFUSES TO
 * -------------------------------------
 * Every marker sits at the position its sender CLAIMED. There is no other
 * position: the dataset publishes no ground truth, which is the same fact that
 * forces V2V_RANGE_GATE off (FINDINGS §16.3). A "claimed versus actual" leash
 * line therefore cannot be drawn, and must not be added later — the attacker
 * replays real attack rows, so the falsified position IS the only position that
 * exists, and drawing a leash would mean inventing the other end.
 *
 * What IS honest, and is drawn instead: the per-sender position jump. That is
 * evidence the detector itself computes — an implausible step between
 * consecutive claims — so it shows the reader what Stage 1 is reacting to
 * without pretending to know where the vehicle really is.
 *
 * The panel never falls back to plotting dataset trajectories AS POSITIONS.
 * That is the route plot this work replaces: drawn before the vehicle moves, it
 * reads as a live position and is not one. An empty panel that says why is
 * honest; a plausible wrong one is not.
 *
 * §8.8's road underlay is a different thing and is now DRAWN (H.150, below):
 * static road geometry beneath everything, making no claim about any live
 * sender, and named as such in the caption.
 *
 * ONE SCENARIO PER FRAME (the M1/M2 rule from H.80). The rule is that a
 * vehicle must never be drawn on another map's canvas, so a run spanning maps
 * degrades honestly rather than into one plausible but false frame.
 *
 * HOW IT IS ENFORCED, and why not by small multiples (H.122). A BSM carries no
 * scenario field, and neither does a position record — nothing in the live feed
 * says which map a given sender is on. Small multiples are therefore not
 * implementable from this data, and the header used to claim them anyway while
 * the code drew a single frame labelled from `run.scenario`, which took
 * whichever replay line was matched first. That was only ever correct because
 * H.57 pinned REPLAY_SCENARIO to one map; under `all` it named one map out of
 * four and drew every vehicle on it.
 *
 * So the map REFUSES instead: when the log shows more than one scenario it
 * draws nothing and says why. Refusing to draw is the honest degradation the
 * rule asks for; inventing a frame is not.
 *
 * ─────────────────────────────────────────────────────────────────────────────
 * H.145 — FOUR DEFECTS, ALL OF THEM VISIBLE IN EVERY RUN EVER WATCHED
 *
 * 1. THE PROJECTION WAS NOT A MAP. `sx` stretched x to the full panel width
 *    while `sy` squeezed y into a fixed 340 px, so the two axes carried
 *    different metres-per-pixel. Measured on the pinned scenario, highway_7
 *    Test spans 474.9 m across and 2013.7 m along; at a 900 px panel that is
 *    1.90 px/m against 0.169 px/m, an ~11x anisotropy. A straight road rendered
 *    as a sideways smear and motion along it did not look like motion along it.
 *    The projection is now EQUAL-SCALE in both axes, always.
 *
 * 2. HEADING WAS READ AS RADIANS FROM THE +x AXIS. `sender_hed` is DEGREES, and
 *    it is a compass bearing measured from +y clockwise — which is what
 *    `feature_engineering_online.py` has always assumed (`dx = sin(h)`,
 *    `dy = cos(h)`). Measured over consecutive claims of a benign highway_7
 *    sender: mean |hed - atan2(dx,dy)| = 7.70 degrees, against 107.12 for the
 *    mathematical convention. The arrows pointed nowhere in particular.
 *
 * 3. TWO OF THE THREE LEGEND STATES WERE UNREACHABLE. `doc.blacklisted` was
 *    read here and produced by nothing anywhere in the dashboard, and
 *    `positions()` emitted `age_s` but never the per-sender `stale` this file
 *    tested. Every marker rendered `good` whatever had happened to it. Both are
 *    now emitted (analyse_sweep -> state.document, and bsm_sub respectively).
 *
 * 4. THE FRAME WAS RECOMPUTED EVERY RENDER, so the bounds moved whenever any
 *    one vehicle moved, entered, left or wrapped its replay — and every OTHER
 *    marker jumped with it. The frame is now sticky and expand-only per
 *    scenario.
 *
 * ORIENTATION (H.145). Under equal scale a tall world is limited by the panel's
 * HEIGHT, and widening the panel only widens the empty margins: at 4.24:1 a
 * full-width 1368 px frame would carry a 175 px column of vehicles. So the
 * LONGER world axis is mapped to the horizontal — a 90-degree clockwise
 * rotation, north to the right — which fills the same frame almost exactly. It
 * is a rotation and not a mirror (the projection keeps its handedness), and it
 * is disclosed by the north arrow and the caption rather than left for the
 * reader to infer. A square world (urban_2/urban_7 are both 1.01:1) is not
 * rotated and is centred.
 *
 * A SCALE BAR is mandatory either way: the underlay is clipped to the frame and
 * carries no distance markings, so without the bar nothing on the panel says
 * whether it covers 50 m or 5 km.
 */
window.LiveMap = (function () {
  'use strict';

  const NS = 'http://www.w3.org/2000/svg';
  //  A jump beyond this between consecutive claims is drawn as evidence.
  //  H.55 measured real wrap teleports at 144-1698 m against a median step of
  //  a couple of metres, so this sits far above normal motion.
  const JUMP_M = 60;
  //  Below this the frame is not allowed to shrink: a fleet that momentarily
  //  reports near-identical positions must not zoom to centimetre scale.
  const MIN_SPAN_M = 120;
  //  Room inside the SVG for the scale bar and the north arrow.
  const PAD_PX = { top: 8, right: 8, bottom: 26, left: 8 };
  //  Nice scale-bar lengths in metres.
  const NICE_M = [10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000];
  //  Rotate only when the world is MATERIALLY taller than wide. urban_2 and
  //  urban_7 measure 1.01:1, and rotating on a 1% difference would turn the
  //  compass sideways for nothing. highway_2 is 3.55:1 and highway_7 4.24:1,
  //  so this threshold separates the two families with a wide margin.
  const ROTATE_MIN_RATIO = 1.25;

  //  The sticky frame (defect 4). Keyed by scenario so pinning a different map
  //  starts a new one rather than inheriting the old extent. EXPAND-ONLY: it
  //  grows to admit new positions and never contracts, so a marker moves only
  //  when the vehicle moved.
  let FRAME = null;

  /*  H.150 — THE ROAD UNDERLAY.
   *
   *  The panel used to state, unconditionally, that the dataset "is not loaded
   *  here". That was false on every machine that can produce a run: the
   *  dashboard runs out of the same project/ directory that holds
   *  dataset/flat/, and preflight REFUSES to start a run without it. The panel
   *  had the data and was declining to draw it while telling the reader the
   *  opposite — the one failure this file's own header says to avoid.
   *
   *  What it draws is the BASELINE capture's benign claimed positions, which
   *  trace the road because that is where the simulated vehicles drove. It is
   *  NOT the thing this panel refuses to draw: that refusal is about plotting a
   *  sender's trajectory as though it were that sender's live position. The
   *  underlay makes no claim about any live sender. It is static, recessive,
   *  drawn beneath everything, and named in the caption.
   *
   *  It is CLIPPED to the frame rather than folded into it. Expanding the frame
   *  to the whole scenario would zoom highway_7 out to 2 km and shrink every
   *  marker to a dot to show road nobody is on; clipping keeps the vehicles at
   *  the size the frame already chose and puts the road behind them.
   *
   *  Fetched once per scenario from /api/road, because the points are tens of
   *  kilobytes of geometry that never change and /api/state goes out on every
   *  tick.
   */
  const ROAD = { scenario: null, points: null, pending: false };

  function roadFetch(scen, onReady) {
    if (ROAD.pending || ROAD.scenario === scen) return;
    ROAD.pending = true;
    fetch('/api/road', { cache: 'no-store' })
      .then(r => r.ok ? r.json() : null)
      .then(d => {
        ROAD.pending = false;
        if (!d || !d.available || !d.points) return;
        //  Guard against a build that finished for a DIFFERENT scenario than
        //  the one now on screen — the run can be re-pinned mid-session.
        if (d.scenario && d.scenario !== scen) return;
        ROAD.scenario = scen;
        ROAD.points = d.points;
        if (onReady) onReady();
      })
      .catch(() => { ROAD.pending = false; });
  }

  /*  One <path>, not N circles: 3,000 nodes is a slow panel and a slow resize.
   *  Each point is a zero-length segment with a round cap, which renders as a
   *  dot of exactly stroke-width across.  */
  function roadPath(svg, pr, fr, t) {
    if (!ROAD.points || !ROAD.points.length) return 0;
    //  A little beyond the frame, so the road does not stop dead at the edge.
    const mx = (fr.x1 - fr.x0) * 0.04, my = (fr.y1 - fr.y0) * 0.04;
    const parts = [];
    for (let i = 0; i < ROAD.points.length; i++) {
      const p = ROAD.points[i];
      if (p[0] < fr.x0 - mx || p[0] > fr.x1 + mx ||
          p[1] < fr.y0 - my || p[1] > fr.y1 + my) continue;
      const q = pr.pt(p[0], p[1]);
      parts.push('M' + q[0].toFixed(1) + ' ' + q[1].toFixed(1) + 'h.01');
    }
    if (!parts.length) return 0;
    //  --axis, not --grid. The grid is a hairline metric reference and sits
    //  one step below the road in the visual order; drawing the road in the
    //  same ink would make the backdrop indistinguishable from the reference
    //  laid over it. --axis is the next register up and is still well below
    //  the markers, which is where a backdrop belongs.
    svg.appendChild(el('path', {
      d: parts.join(''), stroke: t.axis, 'stroke-width': 2.4,
      'stroke-linecap': 'round', fill: 'none', opacity: 0.9,
      'pointer-events': 'none'
    }));
    return parts.length;
  }

  /*  What the caption says about the backdrop, and it is now a REPORT rather
   *  than an assertion. The old text claimed the dataset was "not loaded here"
   *  unconditionally — on the run host that is simply false, and preflight
   *  guarantees it is false, so the panel was contradicting its own
   *  preconditions. Each branch below is a state the server actually publishes.
   */
  function roadNote(meta, drawn) {
    const st = meta && meta.state;
    if (st === 'ready' && drawn) {
      return 'Grey shows the <b>road</b>: ' + drawn.toLocaleString() +
        ' benign positions from this scenario’s baseline capture, ' +
        'clipped to the frame. It is static geometry from the dataset, ' +
        'not live telemetry, and no attack rows are in it — those carry ' +
        'falsified positions.';
    }
    if (st === 'ready') {
      //  Three different states used to collapse into one sentence, and two of
      //  them were wrong: the server can be ready before this page has fetched
      //  the points, and the points can be fetched but fall entirely outside a
      //  frame the fleet has not reached yet.
      if (!ROAD.points) {
        return 'Fetching the road underlay… the backdrop is a scaled grid ' +
          'until it arrives.';
      }
      return 'The road underlay is loaded, but none of its ' +
        ROAD.points.length.toLocaleString() + ' points fall inside this frame.';
    }
    if (st === 'building') {
      return 'Reading the road underlay from the dataset… the backdrop ' +
        'is a scaled grid until it arrives.';
    }
    if (st === 'waiting') {
      return 'No road underlay yet — the run has not named its scenario, so ' +
        'the backdrop is a scaled grid.';
    }
    return 'No road underlay — ' +
      esc((meta && meta.reason) || 'not available') +
      ' — so the backdrop is a scaled grid, not the map.';
  }

  function esc(s) {
    return String(s).replace(/[&<>]/g, c =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  }
  const cssv = n => getComputedStyle(document.documentElement)
    .getPropertyValue(n).trim();

  function el(tag, attrs) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }

  /* Grow the frame to hold every point, never shrink it. */
  function frameFor(key, xs, ys) {
    let f = (FRAME && FRAME.key === key) ? FRAME : { key: key };
    const lo = (a, b) => (a === undefined ? b : Math.min(a, b));
    const hi = (a, b) => (a === undefined ? b : Math.max(a, b));
    f.x0 = lo(f.x0, Math.min(...xs)); f.x1 = hi(f.x1, Math.max(...xs));
    f.y0 = lo(f.y0, Math.min(...ys)); f.y1 = hi(f.y1, Math.max(...ys));
    //  A degenerate span would divide by ~0 and give a meaningless scale.
    const widen = (a, b) => {
      if (b - a >= MIN_SPAN_M) return [a, b];
      const mid = (a + b) / 2, h = MIN_SPAN_M / 2;
      return [mid - h, mid + h];
    };
    const [ax, bx] = widen(f.x0, f.x1), [ay, by] = widen(f.y0, f.y1);
    FRAME = f;
    return { x0: ax, x1: bx, y0: ay, y1: by };
  }

  /* Equal-scale projection, optionally rotated 90 degrees clockwise.
   *
   *   north-up : u = x,  v = -y      east right, north up
   *   rotated  : u = y,  v =  x      north right, east down
   *
   * Both keep the handedness a y-down screen needs, so neither is a mirror.
   */
  function projector(fr, boxW, boxH) {
    const wx = fr.x1 - fr.x0, wy = fr.y1 - fr.y0;
    const rotate = wy > wx * ROTATE_MIN_RATIO;    // longer axis -> horizontal
    const spanU = rotate ? wy : wx;
    const spanV = rotate ? wx : wy;
    const k = Math.min(boxW / spanU, boxH / spanV);   // ONE scale, both axes
    const drawW = spanU * k, drawH = spanV * k;
    const ox = PAD_PX.left + (boxW - drawW) / 2;
    const oy = PAD_PX.top + (boxH - drawH) / 2;

    const pt = rotate
      ? (x, y) => [ox + (y - fr.y0) * k, oy + (x - fr.x0) * k]
      : (x, y) => [ox + (x - fr.x0) * k, oy + (fr.y1 - y) * k];
    //  A unit world direction through the same projection. Equal scale means
    //  the result is still unit length, so an arrow drawn with it is a true
    //  bearing rather than a bearing distorted by the axes.
    const dir = rotate ? (dx, dy) => [dy, dx] : (dx, dy) => [dx, -dy];
    return { pt, dir, k, rotate, drawW, drawH, ox, oy, spanU, spanV };
  }

  //  The last render's arguments, so a road fetch that completes AFTER the
  //  panel was drawn can repaint it instead of waiting for the next tick.
  let LAST = null;

  function render(rootEl, capEl, doc) {
    LAST = { rootEl: rootEl, capEl: capEl, doc: doc };
    const positions = (doc && doc.positions) || {};
    const sub = (doc && doc.subscriber) || {};
    const ids = Object.keys(positions);

    if (!ids.length) return empty(rootEl, capEl, doc, sub);

    // A run spanning maps cannot be drawn on one canvas, and positions carry
    // no per-sender scenario to split them by. Refuse, and say so.
    const scens = (doc.run && doc.run.scenarios) || [];
    if (scens.length > 1) {
      rootEl.innerHTML = '';
      capEl.innerHTML =
        '<b>Map withheld.</b> This run spans ' + scens.length + ' scenarios (' +
        esc(scens.join(', ')) + '), and a position record carries no scenario, ' +
        'so the senders cannot be split onto their own canvases. Drawing them ' +
        'on one frame would place vehicles kilometres apart side by side as ' +
        'though they were neighbours. Pin REPLAY_SCENARIO to a single map ' +
        '(H.57 defaults it to highway_7) to restore the map.';
      return;
    }

    const t = {
      ink: cssv('--ink'), ink2: cssv('--ink-2'), muted: cssv('--muted'),
      grid: cssv('--grid'), axis: cssv('--axis'), surface: cssv('--surface-1'),
      s1: cssv('--s1'),
      // Status hues, used HERE in a status role: verdict state on the ring.
      good: cssv('--good'), warning: cssv('--warning'),
      critical: cssv('--critical')
    };

    const scen = (doc.run && doc.run.scenario) || scens[0] || 'unknown scenario';

    //  Ask for the underlay once the run has named its scenario. The server
    //  builds it on a background thread, so `road.state` walks
    //  waiting -> building -> ready|unavailable and the caption says which.
    const roadMeta = (doc && doc.road) || {};
    if (roadMeta.available && ROAD.scenario !== scen) {
      roadFetch(scen, () => {
        if (LAST) render(LAST.rootEl, LAST.capEl, LAST.doc);
      });
    }

    // bounds over markers AND trails, folded into the sticky frame
    let xs = [], ys = [];
    ids.forEach(id => {
      const p = positions[id];
      xs.push(p.x); ys.push(p.y);
      (p.trail || []).forEach(q => { xs.push(q[0]); ys.push(q[1]); });
    });
    const fr = frameFor(scen, xs, ys);

    // Panel geometry. Width comes from the card (H.145 makes it full width);
    // height is DERIVED from the world so the drawing fills it, capped so a
    // square world cannot push the panels below it off the screen.
    const W = Math.max(rootEl.clientWidth || 640, 320);
    const boxW = W - PAD_PX.left - PAD_PX.right;
    const capH = Math.max(260, Math.min(
      (window.innerHeight || 900) * 0.68, 820));
    let pr = projector(fr, boxW, capH);
    const H = Math.round(pr.drawH) + PAD_PX.top + PAD_PX.bottom;

    const svg = el('svg', { width: '100%', height: H, viewBox: `0 0 ${W} ${H}`,
      role: 'img', 'aria-label': 'live vehicle positions, claimed' });

    //  The road, first, so everything else sits on top of it.
    const roadDrawn = roadPath(svg, pr, fr, t);

    // scaled grid — hairline, solid, recessive, and drawn on the DRAWING box
    // rather than the panel so the lines mean something metric.
    for (let i = 1; i < 6; i++) {
      const gx = pr.ox + pr.drawW * i / 6, gy = pr.oy + pr.drawH * i / 6;
      svg.appendChild(el('line', { x1: pr.ox, x2: pr.ox + pr.drawW,
        y1: gy, y2: gy, stroke: t.grid, 'stroke-width': 1 }));
      svg.appendChild(el('line', { y1: pr.oy, y2: pr.oy + pr.drawH,
        x1: gx, x2: gx, stroke: t.grid, 'stroke-width': 1 }));
    }

    const bl = new Set((doc.blacklisted || []));
    ids.forEach(id => {
      const p = positions[id];
      const trail = p.trail || [];

      // fading trail: opacity ramps with age so direction reads at a glance
      for (let i = 1; i < trail.length; i++) {
        const a0 = pr.pt(trail[i - 1][0], trail[i - 1][1]);
        const a1 = pr.pt(trail[i][0], trail[i][1]);
        const a = 0.10 + 0.5 * (i / trail.length);
        svg.appendChild(el('line', {
          x1: a0[0], y1: a0[1], x2: a1[0], y2: a1[1],
          stroke: t.s1, 'stroke-width': 2, 'stroke-opacity': a.toFixed(2),
          'stroke-linecap': 'round'
        }));
      }

      // position jumps — the detector's own evidence, not ground truth
      for (let i = 1; i < trail.length; i++) {
        const dx = trail[i][0] - trail[i - 1][0];
        const dy = trail[i][1] - trail[i - 1][1];
        if (Math.hypot(dx, dy) > JUMP_M) {
          const a0 = pr.pt(trail[i - 1][0], trail[i - 1][1]);
          const a1 = pr.pt(trail[i][0], trail[i][1]);
          svg.appendChild(el('line', {
            x1: a0[0], y1: a0[1], x2: a1[0], y2: a1[1],
            stroke: t.warning, 'stroke-width': 2, 'stroke-dasharray': '3 3'
          }));
        }
      }

      const c = pr.pt(p.x, p.y), cx = c[0], cy = c[1];

      // heading arrow. `sender_hed` is DEGREES, compass bearing from +y
      // clockwise — the convention feature_engineering_online.py uses
      // (dx = sin h, dy = cos h). Read as radians from +x it pointed nowhere.
      if (p.hdg !== null && p.hdg !== undefined) {
        const rad = Number(p.hdg) * Math.PI / 180;
        const d = pr.dir(Math.sin(rad), Math.cos(rad));
        const L = 13;
        svg.appendChild(el('line', {
          x1: cx, y1: cy, x2: cx + d[0] * L, y2: cy + d[1] * L,
          stroke: t.ink2, 'stroke-width': 2, 'stroke-linecap': 'round'
        }));
      }

      // 2px surface ring separates overlapping markers
      svg.appendChild(el('circle', { cx, cy, r: 7,
        fill: t.surface, 'fill-opacity': 1 }));
      // verdict state on the ring — a STATUS role, with a label below
      const state = bl.has(id) ? 'critical' : (p.stale ? 'warning' : 'good');
      svg.appendChild(el('circle', {
        cx, cy, r: 5.5, fill: t.s1,
        stroke: state === 'critical' ? t.critical
          : (state === 'warning' ? t.warning : t.good),
        'stroke-width': 2
      }));

      const lab = el('text', { x: cx + 10, y: cy - 8, fill: t.ink2,
        'font-size': 11, 'font-family': 'system-ui, sans-serif' });
      lab.textContent = id + (p.spd !== null && p.spd !== undefined
        ? '  ' + Number(p.spd).toFixed(0) + ' m/s' : '');
      svg.appendChild(lab);

      const tip = el('title');
      tip.textContent = id + '\nclaimed x ' + p.x + ', y ' + p.y +
        '\nheading ' + p.hdg + ' deg (compass, from +y clockwise)' +
        '  speed ' + p.spd +
        '\nmode ' + p.mode + '  messages ' + p.n +
        '\nlast seen ' + p.age_s + ' s ago' +
        (bl.has(id) ? '\nBLACKLISTED by at least one receiver'
          : (p.stale ? '\nstale — no recent BSM' : ''));
      svg.appendChild(tip);
    });

    scaleBar(svg, pr, t, W, H);
    northArrow(svg, pr, t, W);

    rootEl.innerHTML = '';
    rootEl.appendChild(svg);

    capEl.innerHTML =
      'Positions are <b>claimed by the sender</b>, not ground truth. ' +
      ids.length + ' senders on <b>' + esc(scen) + '</b>, spanning <b>' +
      Math.round(fr.x1 - fr.x0) + ' m</b> east-west by <b>' +
      Math.round(fr.y1 - fr.y0) + ' m</b> north-south. ' +
      'Equal scale on both axes' +
      (pr.rotate
        ? ', <b>rotated 90&deg; clockwise</b> so the long axis fits the panel — ' +
          'north points right.'
        : ', north up.') +
      ' <span style="color:var(--muted)">' + roadNote(roadMeta, roadDrawn) +
      ' Each container replays a different recorded sender from the start of ' +
      'its own trace, so the trajectories are real but were ' +
      'not simultaneous in the recording.</span>';

    const legend = document.createElement('div');
    legend.style.cssText = 'font-size:11px;color:var(--muted);margin-top:8px;' +
      'display:flex;gap:14px;flex-wrap:wrap';
    legend.innerHTML =
      '<span><span class="swatch" style="background:' + t.good + '"></span>clean</span>' +
      '<span><span class="swatch" style="background:' + t.warning + '"></span>stale / jump</span>' +
      '<span><span class="swatch" style="background:' + t.critical + '"></span>blacklisted</span>' +
      '<span>dashed = implausible position jump, the evidence Stage 1 acts on</span>';
    rootEl.appendChild(legend);
  }

  /* A metric scale bar. Mandatory here: with no road underlay nothing else on
   * the panel says whether it covers 50 m or 5 km. */
  function scaleBar(svg, pr, t, W, H) {
    const targetPx = Math.min(pr.drawW * 0.22, 180);
    let m = NICE_M[0];
    for (const cand of NICE_M) if (cand * pr.k <= targetPx) m = cand;
    const px = m * pr.k;
    const y = H - 11, x = pr.ox;
    svg.appendChild(el('line', { x1: x, x2: x + px, y1: y, y2: y,
      stroke: t.ink2, 'stroke-width': 2 }));
    [x, x + px].forEach(tx => svg.appendChild(el('line', {
      x1: tx, x2: tx, y1: y - 4, y2: y + 4,
      stroke: t.ink2, 'stroke-width': 2 })));
    const lab = el('text', { x: x + px + 7, y: y + 4, fill: t.muted,
      'font-size': 11, 'font-family': 'system-ui, sans-serif' });
    lab.textContent = (m >= 1000 ? (m / 1000) + ' km' : m + ' m');
    svg.appendChild(lab);
  }

  /* North arrow. Points up when north-up, right when the frame is rotated —
   * so the rotation is stated on the drawing, not only in the caption. */
  function northArrow(svg, pr, t, W) {
    const d = pr.dir(0, 1);               // world north through the projection
    const cx = W - 26, cy = 22, L = 12;
    const hx = cx + d[0] * L, hy = cy + d[1] * L;
    svg.appendChild(el('line', { x1: cx - d[0] * L, y1: cy - d[1] * L,
      x2: hx, y2: hy, stroke: t.ink2, 'stroke-width': 1.6,
      'stroke-linecap': 'round' }));
    //  arrow head: two short strokes back from the tip
    const perp = [-d[1], d[0]];
    [-1, 1].forEach(sgn => svg.appendChild(el('line', {
      x1: hx, y1: hy,
      x2: hx - d[0] * 5 + perp[0] * 3.5 * sgn,
      y2: hy - d[1] * 5 + perp[1] * 3.5 * sgn,
      stroke: t.ink2, 'stroke-width': 1.6, 'stroke-linecap': 'round' })));
    const lab = el('text', {
      x: hx + d[0] * 8, y: hy + d[1] * 8 + 4, fill: t.muted,
      'text-anchor': 'middle', 'font-size': 10,
      'font-family': 'system-ui, sans-serif' });
    lab.textContent = 'N';
    svg.appendChild(lab);
  }

  function empty(rootEl, capEl, doc, sub) {
    const why = sub.reason ||
      (doc.mode === 'replay'
        ? 'replay from a log only — positions were not captured'
        : 'no position feed');
    capEl.textContent = 'No live positions.';
    rootEl.innerHTML =
      '<div class="empty">' +
      '<div style="font-size:13px;color:var(--ink-2);margin-bottom:6px">' +
      'The map is empty, and this is why:</div>' +
      '<div>' + esc(why) + '</div>' +
      '<div style="margin-top:10px;max-width:48ch;margin-inline:auto;' +
      'line-height:1.55">Container logs carry no position data, so a replay ' +
      'from a log alone cannot place a vehicle. This panel deliberately does ' +
      'not fall back to drawing dataset trajectories — those show a planned ' +
      'route, not a live position.</div></div>';
  }

  //  `_reset` is for the tests: the sticky frame is deliberately module state.
  return { render, JUMP_M, MIN_SPAN_M, ROTATE_MIN_RATIO, projector, frameFor,
    _reset: () => { FRAME = null; } };
})();
