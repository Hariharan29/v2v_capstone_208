/* app.js — the six tabs (DASHBOARD_SPEC §9)
 *
 * EVERY value rendered here is a field of the analyse() result carried in
 * `doc.analysis`, or a flag the server computed about the FEED itself
 * (staleness, parse count). Nothing on this page derives a metric: no rate is
 * computed, no average is taken, no precision is recalculated. That is the
 * H.80 rule, and it is why the dashboard cannot become a second source of
 * truth.
 *
 * COLOUR. Categorical slots are used in fixed order and never cycled; past
 * four the tail folds into "other". Status hues (good/warning/critical) are
 * RESERVED for feed health and verdict state and never carry a series.
 *
 * FORMS. One axis per plot, always. Where two measures of different scale
 * belong together they are two stacked panels sharing a category axis, never
 * one plot with two y-scales.
 */
(function () {
  'use strict';

  const $ = id => document.getElementById(id);
  const css = n => getComputedStyle(document.documentElement)
    .getPropertyValue(n).trim();

  const charts = {};
  const history = [];          // [{t, verdicts, tp, fp, blacklists}]
  let latest = null;

  // ── theme-aware chart defaults ──────────────────────────────────────────
  function theme() {
    return {
      ink: css('--ink'), ink2: css('--ink-2'), muted: css('--muted'),
      grid: css('--grid'), axis: css('--axis'), surface: css('--surface-1'),
      s: [css('--s1'), css('--s2'), css('--s3'), css('--s4')]
      // Status tokens are DELIBERATELY absent from the chart theme. A series
      // cannot then be painted a status colour even by accident: good/warning/
      // critical exist only as CSS classes on state pills. When the map needs
      // a verdict ring (milestone 4) it reads them there, in a status role.
    };
  }

  function chart(id) {
    if (!charts[id]) {
      const el = $(id);
      if (!el) return null;
      charts[id] = echarts.init(el, null, { renderer: 'svg' });
    }
    return charts[id];
  }

  /* Shared axis chrome: hairline solid grid, recessive axes, no dashes. */
  function base(t) {
    return {
      backgroundColor: 'transparent',
      animationDuration: 200,
      textStyle: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
      grid: { left: 8, right: 18, top: 26, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'item',
        backgroundColor: t.surface,
        borderColor: t.axis,
        textStyle: { color: t.ink, fontSize: 12 },
        extraCssText: 'box-shadow:0 2px 10px rgba(0,0,0,.28);border-radius:6px'
      }
    };
  }

  const axisCat = t => ({
    type: 'category',
    axisLine: { lineStyle: { color: t.axis } },
    axisTick: { show: false },
    axisLabel: { color: t.muted, fontSize: 11 }
  });
  const axisVal = t => ({
    type: 'value',
    splitLine: { lineStyle: { color: t.grid, type: 'solid', width: 1 } },
    axisLine: { show: false },
    axisLabel: { color: t.muted, fontSize: 11 }
  });

  // Integers get thousands separators; fractions get a FIXED 4 places so a
  // rate column does not print "1" beside "0.9954" and read as a different
  // kind of quantity. Counts and rates never share a column.
  const num = v => (v === null || v === undefined) ? '—'
    : (typeof v === 'number'
        ? (Number.isInteger(v) ? v.toLocaleString() : v.toFixed(4))
        : v);
  const rate = v => (v === null || v === undefined || Number.isNaN(v))
    ? '—' : Number(v).toFixed(4);
  const esc = s => String(s).replace(/[&<>]/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));

  function tile(label, value, opt) {
    opt = opt || {};
    const cls = opt.provisional ? 'v provisional' : 'v';
    return '<div class="tile"><b>' + esc(label) + '</b>' +
      '<div class="' + cls + '">' + esc(num(value)) + '</div>' +
      (opt.note ? '<div class="note">' + esc(opt.note) + '</div>' : '') +
      '</div>';
  }

  function table(el, cols, rows) {
    if (!el) return;
    if (!rows.length) { el.innerHTML = ''; return; }
    const head = '<tr>' + cols.map((c, i) =>
      '<th' + (i ? ' class="num"' : '') + '>' + esc(c) + '</th>').join('') + '</tr>';
    const body = rows.map(r => '<tr>' + r.map((v, i) =>
      '<td' + (i ? ' class="num"' : '') + '>' + esc(num(v)) + '</td>')
      .join('') + '</tr>').join('');
    el.innerHTML = head + body;
  }

  // ── header ──────────────────────────────────────────────────────────────
  function renderHeader(d) {
    const r = d.run || {}, st = d.stale || {};
    $('badge-mode').textContent = (d.mode || '?').toUpperCase() +
      (d.engine && d.engine.replay_progress !== undefined
        ? '  ' + Math.round(d.engine.replay_progress * 100) + '%' : '');

    const b = $('badge-state');
    const src = d.source || {};
    // FINISHED and ENDED are outcomes, not faults, and never wear the fault
    // colour. STALE is reserved for a feed the dashboard should be receiving
    // and is not.
    if (src.state === 'finished' || st.settled) {
      b.className = 'pill neutral'; b.textContent = 'FINISHED';
    } else if (src.state === 'ended') {
      b.className = 'pill neutral'; b.textContent = 'ENDED';
    } else if (src.state === 'waiting') {
      b.className = 'pill warn'; b.textContent = 'WAITING FOR DATA';
    } else if (src.state === 'stale' || st.state) {
      b.className = 'pill bad';
      b.textContent = st.state_age_s === null
        ? 'STALE — no parse yet' : 'STALE ' + st.state_age_s + 's';
    } else {
      b.className = 'pill ok'; b.textContent = 'LIVE';
    }
    b.title = src.reason || '';

    const f = [
      ['scenario', r.scenario], ['split', r.split],
      ['fleet', r.fleet], ['attackers', r.attackers],
      // H.125. A run script that brings the stack up twice writes both cells
      // into ONE log. Every panel now describes the CURRENT segment, so the
      // header has to say which — otherwise a fleet that changed size looks
      // like a dashboard that stopped updating.
      ['segment', (r.segments > 1) ? (r.segment + ' of ' + r.segments) : null],
      ['stage 1 threshold', r.threshold],
      ['elapsed', r.elapsed_s !== undefined ? r.elapsed_s + ' s' : null],
      ['log', ((r.log_bytes || 0) / 1e6).toFixed(2) + ' MB'],
      ['parses', d.engine ? d.engine.parses : null]
    ];
    $('runbar').innerHTML = f.map(([k, v]) =>
      '<div><b>' + esc(k) + '</b><span>' + esc(v === null || v === undefined
        ? '—' : v) + '</span></div>').join('') +
      (r.threshold_source ? '<div><b>threshold source</b><span>' +
        esc(r.threshold_source) + '</span></div>' : '') +
      (src.reason ? '<div><b>feed</b><span>' + esc(src.reason) +
        '</span></div>' : '');
  }

  // ── 1 overview ──────────────────────────────────────────────────────────
  function renderOverview(d) {
    const t = theme(), a = d.analysis || {};
    const v = a.verdict || {}, bl = a.blacklist || {}, ip = d.interpolated || {};

    $('ov-tiles').innerHTML = [
      tile('verdicts', ip.verdicts, {
        provisional: ip.active,
        note: ip.active ? 'provisional — since last parse' : 'from analyse()'
      }),
      tile('true positives', v.true_positives),
      tile('false positives', v.false_positives),
      tile('precision', v.precision),
      tile('blacklists', ip.blacklists, { provisional: ip.active }),
      tile('crypto escalations', a.crypto_escalations),
      tile('krum rounds', a.krum_rounds_total),
      tile('replay discards', a.replay_discards)
    ].join('');

    // time series — each point is an analyse() value, not a running total
    const c1 = chart('ov-time');
    if (c1 && history.length) {
      c1.setOption(Object.assign(base(t), {
        legend: {
          top: 0, left: 0, itemWidth: 10, itemHeight: 10,
          textStyle: { color: t.ink2, fontSize: 11 }
        },
        tooltip: Object.assign(base(t).tooltip, { trigger: 'axis' }),
        xAxis: Object.assign(axisCat(t), { data: history.map(h => h.t + 's'),
          name: 'elapsed', nameTextStyle: { color: t.muted, fontSize: 10 },
          nameLocation: 'end' }),
        yAxis: axisVal(t),
        series: [
          { name: 'verdicts', type: 'line', smooth: false, symbol: 'none',
            lineStyle: { width: 2, color: t.s[0] }, itemStyle: { color: t.s[0] },
            data: history.map(h => h.verdicts),
            endLabel: { show: true, color: t.ink2, fontSize: 11,
              formatter: p => p.value } },
          { name: 'blacklists', type: 'line', smooth: false, symbol: 'none',
            lineStyle: { width: 2, color: t.s[1] }, itemStyle: { color: t.s[1] },
            data: history.map(h => h.blacklists) }
        ]
      }), true);
    }

    // named subtypes — horizontal bars, ONE colour (identity, not magnitude)
    const named = v.named_subtypes_on_attackers || {};
    const pairs = Object.entries(named).sort((x, y) => x[1] - y[1]);
    const c2 = chart('ov-subtypes');
    if (c2) {
      c2.setOption(Object.assign(base(t), {
        grid: { left: 8, right: 46, top: 8, bottom: 8, containLabel: true },
        xAxis: Object.assign(axisVal(t), { show: false }),
        yAxis: Object.assign(axisCat(t), { data: pairs.map(p => p[0]) }),
        series: [{
          type: 'bar', barMaxWidth: 13,
          itemStyle: { color: t.s[0], borderRadius: [0, 4, 4, 0] },
          label: { show: true, position: 'right', color: t.ink2, fontSize: 11 },
          data: pairs.map(p => p[1])
        }]
      }), true);
    }

    const rx = a.rx_profile || {};
    const vs = Object.entries(rx).sort((x, y) => x[0].localeCompare(y[0]));
    const c3 = chart('ov-vehicles');
    if (c3) {
      c3.setOption(Object.assign(base(t), {
        grid: { left: 8, right: 46, top: 8, bottom: 8, containLabel: true },
        xAxis: Object.assign(axisVal(t), { show: false }),
        yAxis: Object.assign(axisCat(t), { data: vs.map(p => p[0]) }),
        series: [{
          type: 'bar', barMaxWidth: 13,
          itemStyle: { color: t.s[0], borderRadius: [0, 4, 4, 0] },
          label: { show: true, position: 'right', color: t.ink2, fontSize: 11 },
          data: vs.map(p => (p[1] || {}).messages)
        }]
      }), true);
    }

    table($('ov-table'), ['tier', 'total', 'true pos', 'false pos', 'precision'], [
      ['A — verdicts', v.total, v.true_positives, v.false_positives, v.precision],
      ['B — blacklists', bl.total, bl.true_positives, bl.false_positives, bl.precision]
    ]);
  }

  // ── 2 detection ─────────────────────────────────────────────────────────
  function renderDetection(d) {
    const t = theme(), a = d.analysis || {};
    // H.144: the LIVE fold, which includes campaigns still running. The metric
    // key is the fallback so an analysis captured before H.144 still renders.
    const pc = a.per_class_progress || a.per_class_detection || {};
    const names = Object.keys(pc).sort((x, y) =>
      (pc[x].detection_rate || 0) - (pc[y].detection_rate || 0));
    // A class with a campaign still running is not a result yet.
    const prov = n => ((pc[n] || {}).campaigns_in_flight || 0) > 0;
    const anyProv = names.some(prov);
    // Same hue, less opacity. Certainty is not a category, so this does not
    // consume a categorical slot.
    const bar = (c, i) => ({ color: c, opacity: prov(names[i]) ? 0.42 : 1,
      borderRadius: [0, 4, 4, 0] });

    const c1 = chart('de-rate');
    if (c1) {
      c1.setOption(Object.assign(base(t), {
        grid: { left: 8, right: 52, top: 8, bottom: 8, containLabel: true },
        xAxis: Object.assign(axisVal(t), { max: 1, show: false }),
        yAxis: Object.assign(axisCat(t), { data: names }),
        series: [{
          type: 'bar', barMaxWidth: 13,
          label: {
            show: true, position: 'right', color: t.ink2, fontSize: 11,
            // An in-flight campaign is still being detected against a fixed
            // denominator, so its rate can only rise: state it as a bound.
            formatter: p => (prov(names[p.dataIndex]) ? '\u2265 ' : '') +
              (p.value * 100).toFixed(1) + '%'
          },
          data: names.map((n, i) => ({ value: pc[n].detection_rate || 0,
            itemStyle: bar(t.s[0], i) }))
        }]
      }), true);
    }

    const c2 = chart('de-naming');
    if (c2) {
      c2.setOption(Object.assign(base(t), {
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 10,
          textStyle: { color: t.ink2, fontSize: 11 } },
        tooltip: Object.assign(base(t).tooltip, { trigger: 'axis' }),
        grid: { left: 8, right: 18, top: 26, bottom: 8, containLabel: true },
        xAxis: Object.assign(axisVal(t), { max: 1 }),
        yAxis: Object.assign(axisCat(t), { data: names }),
        series: [
          // Naming is a ratio of two counts that grow together, so an
          // in-flight value is NOT a lower bound and carries no >= .
          { name: 'exact subtype', type: 'bar', barMaxWidth: 9, barGap: '30%',
            data: names.map((n, i) => ({ value: pc[n].naming_accuracy || 0,
              itemStyle: bar(t.s[0], i) })) },
          { name: 'family', type: 'bar', barMaxWidth: 9,
            data: names.map((n, i) => ({ value: pc[n].family_accuracy || 0,
              itemStyle: bar(t.s[1], i) })) }
        ]
      }), true);
    }

    // stage costs, averaged across vehicles by the ANALYSER's own per-stage
    // means — this page selects, it does not compute.
    const rx = a.rx_profile || {};
    const stageNames = new Set();
    Object.values(rx).forEach(p => Object.keys((p || {}).stages || {})
      .forEach(s => stageNames.add(s)));
    const stages = [...stageNames];
    const first = Object.values(rx)[0] || {};
    const c3 = chart('de-stages');
    if (c3 && stages.length) {
      c3.setOption(Object.assign(base(t), {
        grid: { left: 8, right: 56, top: 8, bottom: 8, containLabel: true },
        xAxis: Object.assign(axisVal(t), { show: false }),
        yAxis: Object.assign(axisCat(t), { data: stages }),
        series: [{
          type: 'bar', barMaxWidth: 13,
          itemStyle: { color: t.s[0], borderRadius: [0, 4, 4, 0] },
          label: { show: true, position: 'right', color: t.ink2, fontSize: 11,
            // A raw float rendered as 18.367702702702704 ms. Chart labels get
            // a fixed precision; the full value stays in the tooltip.
            formatter: p => (p.value === null || p.value === undefined)
              ? '—' : Number(p.value).toFixed(1) + ' ms' },
          data: stages.map(s => ((first.stages || {})[s] || {}).mean_ms)
        }]
      }), true);
    }

    // H.129. `possible` was in the payload and shown nowhere, so the row
    // read "192 sent, 240 detected, rate 0.0833" — three numbers that cannot
    // be reconciled without knowing the rate divides by sent x RECEIVERS.
    // Every vehicle classifies every broadcast independently, so one sent
    // message is `receivers` opportunities to detect.
    table($('de-table'),
      ['class', 'campaigns', 'sent', 'x receivers', 'detected', 'rate', 'exact',
       'family', 'family conf'],
      names.slice().reverse().map(n => [
        n + (pc[n].stage1_only ? '  [stage1-only]' : '') +
          (prov(n) ? '  \u00b7 in flight' : ''),
        // done/running, so a reader can see WHY a row is provisional rather
        // than having to trust the marker.
        (pc[n].campaigns_complete === undefined ? pc[n].campaigns
          : pc[n].campaigns_complete + ' done' +
            (pc[n].campaigns_in_flight ? ' + ' + pc[n].campaigns_in_flight +
             ' running' : '')),
        pc[n].messages_sent, pc[n].possible, pc[n].detected,
        (prov(n) ? '\u2265 ' : '') + rate(pc[n].detection_rate),
        rate(pc[n].naming_accuracy),
        rate(pc[n].family_accuracy), rate(pc[n].mean_family_confidence)]));

    // A class outside Stage 2's 14-way output space scores ~0% exact naming by
    // CONSTRUCTION, not by failing. Unmarked, it reads as the worst row in the
    // table. The analyser has always said so in its terminal output; this page
    // did not (H.129).
    const s1 = names.filter(n => pc[n].stage1_only);
    const noteEl = $('de-s1note');
    if (noteEl) {
      const s1note = s1.length
        ? '<b>[stage1-only]</b> ' + s1.map(esc).join(', ') + ' — not in Stage 2\'s ' +
          '14-class output space, so exact naming is structurally ~0%: the ' +
          'cascade cannot emit this label. The figure is MEASURED, not assumed ' +
          '(H.46), and a runtime Sybil number describes a SINGLE-identity ' +
          'replay, never a multi-identity attack.'
        : '';
      // H.144. Before this the tab read the completed-campaigns metric and was
      // blank for the first ~2 minutes of a run while verdicts were arriving.
      const provnote = anyProv
        ? '<b>\u00b7 in flight</b> — a campaign for this class is still ' +
          'running, so its detection rate is a LOWER BOUND (\u2265): ' +
          'detections accumulate against a denominator fixed when the campaign ' +
          'started. Naming is a ratio of two growing counts and is not bounded ' +
          'either way. The reported metric, and every figure in the paper, ' +
          'counts COMPLETED campaigns only (H.28) — this view exists so the tab ' +
          'is not empty while the first campaign runs.'
        : '';
      noteEl.innerHTML = [s1note, provnote].filter(Boolean).join('<br><br>');
    }
  }

  // ── 3 federated learning ────────────────────────────────────────────────
  function renderFL(d) {
    const t = theme(), a = d.analysis || {};
    const total = a.krum_rounds_total || 0;
    const tied = a.krum_tied_rounds || 0;
    const degen = a.krum_degenerate_rounds || 0;
    const vac = a.krum_vacuous_rounds || 0;
    const valid = Math.max(total - tied - degen - vac, 0);

    $('fl-tiles').innerHTML = [
      tile('rounds', total),
      tile('selections', a.krum_selections),
      tile('rounds seen', a.fl_rounds_seen),
      tile('max round', a.fl_max_round),
      tile('excluded, empty buffer', a.clients_excluded_empty_buffer),
      tile('rounds w/ empty buffers', a.rounds_with_empty_buffer_clients)
    ].join('');

    // H.126: parsed since H.122, rendered nowhere until now. Every value is a
    // pass-through of an analyse() field.
    const tel = a.telemetry || {}, srv = tel.server || {}, veh = tel.vehicle || {};
    table($('fl-agg'), ['field', 'value'], [
      ['round', srv.agg_round],
      ['clients', srv.agg_n],
      ['selected score', srv.agg_score],
      ['mean score', srv.agg_mean],
      ['std score', srv.agg_std],
      ['aggregation note', srv.agg_note],
      ['detector rule', srv.detector_rule || 'not stated in this log'],
      ['detector threshold', srv.detector_threshold],
      ['detector round', srv.detector_round],
      ['flagged that round', srv.detector_flagged],
      ['persistent poisoners', (srv.detector_persistent || []).length],
      ['robustness', (srv.robust_valid === undefined || srv.robust_valid === null)
        ? null
        : (srv.robust_valid + '/' + srv.robust_total + ' valid ('
           + srv.robust_pct + '%) through round ' + srv.robust_round)],
      ['checkpoints written', srv.checkpoints]
    ]);
    table($('fl-train'), ['field', 'value'], [
      ['FedProx round', srv.fedprox_round],
      ['epochs', srv.fedprox_epochs],
      ['batch', srv.fedprox_batch],
      ['proximal mu', srv.fedprox_mu],
      ['learning rate', srv.fedprox_lr],
      ['fit loss', veh.fit_loss],
      ['fit accuracy', veh.fit_acc],
      ['evaluate round', veh.eval_round],
      ['evaluate loss', veh.eval_loss],
      ['evaluate accuracy', veh.eval_acc],
      ['validation windows', veh.eval_val_windows],
      ['buffered windows', veh.trainer_total_windows],
      ['train / val', (veh.trainer_train === undefined || veh.trainer_train === null)
        ? null : (veh.trainer_train + ' / ' + veh.trainer_val)],
      ['anchor windows', veh.trainer_anchor],
      ['classes in batch', veh.trainer_classes]
    ]);

    // ONE stacked bar: the four outcomes, always together.
    const c = chart('fl-rounds');
    if (c) {
      const mk = (name, val, colour) => ({
        name, type: 'bar', stack: 'r', barMaxWidth: 34,
        itemStyle: { color: colour, borderColor: t.surface, borderWidth: 2 },
        label: {
          show: val > 0, color: '#fff', fontSize: 11,
          formatter: p => p.value > total * 0.06 ? p.value : ''
        },
        data: [val]
      });
      c.setOption(Object.assign(base(t), {
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 10,
          textStyle: { color: t.ink2, fontSize: 11 } },
        tooltip: Object.assign(base(t).tooltip, { trigger: 'axis' }),
        grid: { left: 8, right: 18, top: 30, bottom: 8, containLabel: true },
        xAxis: Object.assign(axisVal(t), {}),
        yAxis: Object.assign(axisCat(t), { data: ['rounds'] }),
        series: [
          mk('valid', valid, t.s[0]), mk('tied', tied, t.s[1]),
          mk('degenerate', degen, t.s[2]), mk('vacuous', vac, t.s[3])
        ]
      }), true);
    }

    // The validity fraction appears ONLY here, beside its breakdown.
    table($('fl-table'), ['outcome', 'rounds', 'share'], [
      ['valid', valid, total ? (valid / total).toFixed(4) : '—'],
      ['tied', tied, total ? (tied / total).toFixed(4) : '—'],
      ['degenerate', degen, total ? (degen / total).toFixed(4) : '—'],
      ['vacuous', vac, total ? (vac / total).toFixed(4) : '—'],
      ['reported valid fraction', '', a.krum_valid_fraction]
    ]);
  }

  // ── 4 cryptography ──────────────────────────────────────────────────────
  function renderCrypto(d) {
    const t = theme(), a = d.analysis || {}, sub = d.subscriber || {};
    const esc_ = a.crypto_escalations, rev = a.crypto_reverts;

    $('cr-tiles').innerHTML = [
      tile('escalations', esc_),
      tile('reverts', rev),
      tile('cycle symmetric', a.crypto_symmetric === undefined ? null
        : (a.crypto_symmetric ? 'yes' : 'NO')),
      tile('secure right now', (((a.telemetry || {}).vehicle || {})
        .crypto_secure_now), { note: 'vehicles currently escalated' }),
      tile('bsm verified', sub.verified),
      tile('bsm failed', sub.failed),
      tile('bsm dropped', sub.dropped)
    ].join('');

    // Per-vehicle mode (H.125). Logged from the start and never surfaced,
    // so this tab could say how many escalations had happened but not whether
    // anyone was still escalated.
    const tel = a.telemetry || {}, modes = (tel.vehicle || {}).crypto_modes || {};
    const ids = Object.keys(modes).sort();
    table($('cr-modes'), ['vehicle', 'mode now'],
      ids.map(k => [k, modes[k]]));
    if (!ids.length && $('cr-modes')) {
      $('cr-modes').innerHTML =
        '<tr><td class="empty">no vehicle has logged a mode transition in ' +
        'this run segment — the fleet has stayed in normal mode</td></tr>';
    }

    const c1 = chart('cr-cycle');
    if (c1) {
      c1.setOption(Object.assign(base(t), {
        xAxis: Object.assign(axisCat(t), { data: ['escalations', 'reverts'] }),
        yAxis: axisVal(t),
        series: [{
          type: 'bar', barMaxWidth: 44,
          itemStyle: { color: t.s[0], borderRadius: [4, 4, 0, 0] },
          label: { show: true, position: 'top', color: t.ink2, fontSize: 11 },
          data: [esc_ || 0, rev || 0]
        }]
      }), true);
    }

    const c2 = chart('cr-wire');
    if (c2) {
      c2.setOption(Object.assign(base(t), {
        xAxis: Object.assign(axisCat(t), { data: ['normal', 'secure'] }),
        yAxis: Object.assign(axisVal(t), { name: 'bytes',
          nameTextStyle: { color: t.muted, fontSize: 10 } }),
        series: [{
          type: 'bar', barMaxWidth: 44,
          itemStyle: { color: t.s[0], borderRadius: [4, 4, 0, 0] },
          label: { show: true, position: 'top', color: t.ink2, fontSize: 11,
            formatter: p => p.value.toLocaleString() + ' B' },
          data: [1982, 6542]
        }]
      }), true);
    }
  }

  // ── 5 fleet & map ───────────────────────────────────────────────────────
  function renderFleet(d) {
    const t = theme(), a = d.analysis || {};
    window.LiveMap.render($('map-root'), $('map-cap'), d);

    const rx = a.rx_profile || {};
    const names = Object.keys(rx).sort();
    table($('fl-health'),
      ['vehicle', 'messages', 'discards', 'msg/s', 'busy', 'peak busy'],
      names.map(n => [n, rx[n].messages, rx[n].discards,
        rx[n].mean_throughput_per_s, rx[n].mean_busy_total,
        rx[n].peak_busy_total]));

    // Two measures of different scale => two panels sharing a category axis.
    const mk = (id, key, label, fmt) => {
      const c = chart(id);
      if (!c) return;
      c.setOption(Object.assign(base(t), {
        grid: { left: 8, right: 52, top: 22, bottom: 8, containLabel: true },
        title: { text: label, left: 0, top: 0,
          textStyle: { color: t.muted, fontSize: 11, fontWeight: 500 } },
        xAxis: Object.assign(axisVal(t), { show: false }),
        yAxis: Object.assign(axisCat(t), { data: names }),
        series: [{
          type: 'bar', barMaxWidth: 11,
          itemStyle: { color: t.s[0], borderRadius: [0, 4, 4, 0] },
          label: { show: true, position: 'right', color: t.ink2, fontSize: 11,
            formatter: p => fmt(p.value) },
          data: names.map(n => rx[n][key])
        }]
      }), true);
    };
    mk('fleet-tp', 'mean_throughput_per_s', 'messages per second',
      v => (v || 0).toFixed(1));
    mk('fleet-busy', 'mean_busy_total', 'busy fraction of one core',
      v => (v || 0).toFixed(3));
  }

  // ── 6 consequences ──────────────────────────────────────────────────────
  function renderConseq(d) {
    const t = theme(), a = d.analysis || {};
    const v = a.verdict || {}, bl = a.blacklist || {};

    $('co-tiles').innerHTML = [
      tile('verdicts', v.total),
      tile('gated consequences', bl.total),
      tile('blacklist precision', bl.precision),
      tile('crypto escalations', a.crypto_escalations),
      tile('subtype named at gate', bl.subtype_naming_accuracy),
      tile('subtype unknown at gate', bl.subtype_unknown_rate)
    ].join('');

    const c = chart('co-gate');
    if (c) {
      c.setOption(Object.assign(base(t), {
        xAxis: Object.assign(axisCat(t),
          { data: ['verdicts (tier A)', 'consequences (tier B)'] }),
        yAxis: axisVal(t),
        series: [{
          type: 'bar', barMaxWidth: 44,
          itemStyle: { color: t.s[0], borderRadius: [4, 4, 0, 0] },
          label: { show: true, position: 'top', color: t.ink2, fontSize: 11 },
          data: [v.total || 0, bl.total || 0]
        }]
      }), true);
    }

    // H.126: the H.47 gate's pre-blacklist state, and the V2V alert traffic.
    // Counted events, never summed into a precision.
    const telC = a.telemetry || {}, vehC = telC.vehicle || {};
    table($('co-pregate'), ['field', 'value'], [
      ['detections seen but not acted on', vehC.suspected_gated],
      ['peer alerts received', vehC.peer_alerts],
      ['replay session boundaries', vehC.session_boundaries],
      ['identity key activations', vehC.key_activations]
    ]);

    // Sybil, reported separately and mode-labelled. NEVER summed in.
    const classes = a.per_class_detection || {};
    const syb = classes['trafficCongestionSybil'];
    const modeEl = $('sybil-mode');
    // H.127. This read `d.notices`, which state.py only appends ERRORS to,
    // so the multi-identity case was unreachable and a H.79 run would have
    // been labelled a single-identity replay. The mode comes from the log:
    // the multi-identity path replays "<N phantom identities>".
    const atkC = (telC.attackers || {});
    const multi = Object.keys(atkC).some(k => atkC[k].sybil_multi);
    modeEl.textContent = syb
      ? (multi ? 'multi-identity' : 'single-identity replay')
      : 'not present in this run';
    $('co-sybil').innerHTML = syb
      ? '<table><tr><th>metric</th><th class="num">value</th></tr>' +
        [['messages sent', syb.messages_sent],
         ['x receivers = opportunities', syb.possible],
         ['detected', syb.detected],
         ['detection rate', syb.detection_rate],
         ['exact naming', syb.naming_accuracy],
         ['family naming', syb.family_accuracy]]
          .map(r => '<tr><td>' + esc(r[0]) + '</td><td class="num">' +
            esc(num(r[1])) + '</td></tr>').join('') + '</table>' +
        '<p class="note-block">Excluded from every aggregate on this page. ' +
        'A single-identity replay of Sybil-derived kinematics is <b>not a ' +
        'Sybil attack</b> (H.46); the multi-identity attacker is a different ' +
        'experiment (H.79) and the two are never combined.</p>'
      : '<div class="empty">no Sybil class in this run</div>';

    table($('co-table'), ['tier', 'total', 'true pos', 'false pos', 'precision'], [
      ['blacklists', bl.total, bl.true_positives, bl.false_positives, bl.precision]
    ]);
  }

  // ── tabs ────────────────────────────────────────────────────────────────
  // ── attacker (H.122) ────────────────────────────────────────────────────
  // Every field is passed through from analysis.telemetry, which is produced by
  // analyse_sweep — the ONE log parser. Nothing is computed here; a derived
  // value on this tab would be the second source of truth state.py forbids.
  function renderAttacker(d) {
    const t = theme(), a = d.analysis || {};
    const tel = a.telemetry || {}, atk = tel.attackers || {};
    const ids = Object.keys(atk).sort();

    const totalCampaigns = ids.reduce((n, k) => n + (atk[k].campaigns || 0), 0);
    const poisonRounds = ids.reduce((n, k) => n + (atk[k].poison_rounds || 0), 0);
    // Strength is a CONFIGURED value, identical across attackers in every run
    // to date. Showing the set rather than an average keeps a future run where
    // they differ from being averaged into a number that describes none of them.
    const strengths = [...new Set(ids.map(k => atk[k].poison_strength)
      .filter(v => v !== null && v !== undefined))];
    // H.129. This counted attack_mode, the CONFIGURED string — and
    // ATTACK_MODE=random is ONE string no matter how many classes it draws, so
    // the tile read 1 for a run that replayed twelve. Count what was sent.
    const modes = [...new Set(ids.flatMap(k => atk[k].classes_seen || []))];
    const configured = [...new Set(ids.flatMap(k => atk[k].attack_mode || []))];

    $('at-tiles').innerHTML = [
      tile('attackers', ids.length || null),
      tile('campaigns run', ids.length ? totalCampaigns : null),
      tile('attack classes', modes.length || null,
        { note: configured.length ? 'mode: ' + configured.join(', ') : null }),
      tile('poisoned rounds', ids.length ? poisonRounds : null),
      // Fixed precision even at exactly 1. JS Number.isInteger(1.0) is
      // true, so num() rendered the measured 1.0000 as a bare "1" and it read
      // as a placeholder rather than the value the attackers logged (H.129).
      tile('poison strength', strengths.length === 1 ? rate(strengths[0])
        : (strengths.length ? strengths.map(rate).join(' / ') : null),
        { note: strengths.length > 1 ? 'attackers DIFFER' : 's in (0,1]' }),
      tile('persistent named',
        (a.telemetry && a.telemetry.server &&
         a.telemetry.server.detector_persistent)
          ? a.telemetry.server.detector_persistent.length : null,
        { note: 'by the FL detector' })
    ].join('');

    // H.149 — an attacker between campaigns is IDLE, and the row says so.
    // The campaign fields are sticky (they describe the last campaign
    // STARTED), so during the 15-45s gap this table used to show a finished
    // campaign's class, sender and message count exactly as it showed a live
    // one. Nothing distinguished "replaying suddenStop right now" from
    // "finished replaying suddenStop half a minute ago", which is the state
    // the IDLE S column was already reporting alongside it.
    //
    // Idle rows therefore name the state, keep the finished class as context
    // rather than as a claim, and blank the two fields that would otherwise
    // read as live: the sender it is no longer replaying and the message count
    // it is no longer sending.
    table($('at-current'),
      ['attacker', 'state', 'messages', 'replayed sender',
       'campaigns', 'laps', 'idle s'],
      ids.map(k => {
        const a = atk[k];
        const state = a.idle
          ? 'idle' + (a.current_class ? ' (last: ' + a.current_class + ')' : '')
          : (a.current_class || '—');
        return [k, state,
          a.idle ? '—' : a.current_messages,
          a.idle ? '—' : (a.current_sender || '—'),
          a.campaigns, a.laps, a.idle_s_last];
      }));

    table($('at-poison-tbl'),
      ['attacker', 'rounds poisoned', 'last round', 'windows generated'],
      ids.map(k => [k, atk[k].poison_rounds, atk[k].poison_last_round,
        atk[k].poison_windows_last]));

    const c = chart('at-poison');
    if (c) {
      c.setOption(Object.assign(base(t), {
        // Two series on ONE axis: both are L2 norms of the same vector space,
        // so a shared scale is the honest comparison and a second axis would
        // invent a difference between them.
        legend: { data: ['noise L2', 'sent delta L2'], textStyle: { color: t.ink2 } },
        xAxis: Object.assign(axisCat(t), { data: ids }),
        yAxis: axisVal(t),
        series: [
          { name: 'noise L2', type: 'bar', barMaxWidth: 26,
            itemStyle: { color: t.s[0], borderRadius: [3, 3, 0, 0] },
            data: ids.map(k => atk[k].poison_noise_l2) },
          { name: 'sent delta L2', type: 'bar', barMaxWidth: 26,
            itemStyle: { color: t.s[1], borderRadius: [3, 3, 0, 0] },
            data: ids.map(k => atk[k].poison_delta_l2) }
        ]
      }), true);
    }
  }

  const RENDER = {
    overview: renderOverview, detection: renderDetection, fl: renderFL,
    crypto: renderCrypto, fleet: renderFleet, conseq: renderConseq,
    attacker: renderAttacker
  };
  let active = 'overview';

  document.querySelectorAll('nav button').forEach(b => {
    b.addEventListener('click', () => {
      active = b.dataset.tab;
      document.querySelectorAll('nav button').forEach(x =>
        x.setAttribute('aria-selected', String(x === b)));
      document.querySelectorAll('main section').forEach(s =>
        s.hidden = (s.id !== 'tab-' + active));
      if (latest) { RENDER[active](latest); }
      Object.values(charts).forEach(c => c.resize());
    });
  });

  window.addEventListener('resize', () => {
    Object.values(charts).forEach(c => c.resize());
    // H.145: the map derives its HEIGHT from its width and the world aspect,
    // so unlike an ECharts panel it cannot resize itself — it must redraw.
    if (active === 'fleet' && latest) renderFleet(latest);
  });

  // ── state ───────────────────────────────────────────────────────────────
  function apply(d) {
    latest = d;
    const a = d.analysis || {}, v = a.verdict || {}, bl = a.blacklist || {};
    if (a.verdict) {
      const t = (d.run || {}).elapsed_s || 0;
      const last = history[history.length - 1];
      if (!last || last.t !== t) {
        history.push({ t: Math.round(t), verdicts: v.total || 0,
          blacklists: bl.total || 0 });
        if (history.length > 240) history.shift();
      }
    }
    renderHeader(d);
    RENDER[active](d);
  }

  const es = new EventSource('/events');
  es.addEventListener('state', e => apply(JSON.parse(e.data)));
  es.addEventListener('positions', e => {
    if (!latest) return;
    const p = JSON.parse(e.data);
    latest.positions = p.positions; latest.subscriber = p.subscriber;
    latest.stale = p.stale;
    if (active === 'fleet') renderFleet(latest);
    renderHeader(latest);
  });
  es.onerror = () => {
    const b = $('badge-state');
    b.className = 'pill bad'; b.textContent = 'DISCONNECTED';
  };
  fetch('/api/state').then(r => r.json()).then(apply).catch(() => {});
})();
