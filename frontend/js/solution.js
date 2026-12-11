/* solution.js: the chalk lesson. One pinned board; scrolling draws seven steps and snaps to each one.
   Steps: 1 meters · 2 normal · 3 gap · 4 Isolation Forest · 5 CUSUM · 6 recommendation · 7 act & check
   Every number in steps 3, 5 and 6 (the gap, the CUSUM drift and the recommendation) comes from the backend:
   a real empty_but_powered incident (/api/anomalies), its recommendation (/api/recommendations), the detector
   settings (/api/model-card) and the stated assumptions (/api/assumptions). The drawing itself is unchanged;
   only those numbers and labels are live. If the backend has no such incident, the panel shows "–", never an
   invented number. */
(function () {
  const GC = window.GC;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const NS = 'http://www.w3.org/2000/svg';
  const CH = '#F2EEE3', YE = '#F4D35E', PI = '#F28FAD', BL = '#8FD3E8', MI = '#9BE3B5', DIM = 'rgba(242,238,227,.45)';
  const FONT = '"Cabin Sketch", "Rupee", sans-serif', MONO = '"Azeret Mono", monospace';

  function el(tag, attrs = {}, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.append(e);
    return e;
  }
  const rnd = (() => { let s = 7; return () => ((s = (s * 16807) % 2147483647) / 2147483647); })();
  const j = (a) => (rnd() - 0.5) * a;
  // a hand-drawn rectangle: four slightly wobbly strokes with overshoot
  function wrect(x, y, w, h, a = 3) {
    const o = 4;
    return `M${x - o + j(a)} ${y + j(a)} L${x + w + o + j(a)} ${y + j(a)} M${x + w + j(a)} ${y - o + j(a)} L${x + w + j(a)} ${y + h + o + j(a)} M${x + w + o + j(a)} ${y + h + j(a)} L${x - o + j(a)} ${y + h + j(a)} M${x + j(a)} ${y + h + o + j(a)} L${x + j(a)} ${y - o + j(a)}`;
  }
  const line = (pts) => pts.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ');
  const text = (g, x, y, s, size = 22, fill = CH, extra = {}) => { const t = el('text', { x, y, fill, 'font-size': size, 'font-family': FONT, ...extra }, g); t.textContent = s; return t; };
  const truncate = (s, n) => (s && s.length > n ? s.slice(0, n - 1).trim() + '…' : s);

  /* graph scales: x = hours since 16:00 (0..14), y = kWh per 15 min (0..0.2) */
  const X = (h) => 500 + h * (620 / 14), Y = (v) => 560 - v * (380 / 0.2);
  const exp = (h) => (h < 0.5 ? 0.13 : h < 1 ? 0.13 - (h - 0.5) * 0.22 : 0.02);
  const act = (h, fixAt = 99) => (h < 3.75 || h >= fixAt ? exp(h) * (0.94 + 0.12 * ((Math.sin(h * 9) + 1) / 2)) : 0.163 + 0.006 * Math.sin(h * 1.9) + 0.003 * Math.sin(h * 4.3));

  document.addEventListener('DOMContentLoaded', async () => {
    const svg = $('#lboard');
    const G = {};
    ['plan', 'graph', 'actual', 'gap', 'iforest', 'cusum', 'note', 'fixed'].forEach((k) => (G[k] = el('g', { id: 'g-' + k, filter: 'url(#chalk-edge)' }, svg)));
    const data = await loadLessonData();
    build(G, data);
    fillCaptions(data);
    buildScenarios();
    honest(data);
    const steps = $('#lsteps');
    steps.innerHTML = $$('.lcap').map((_, i) => `<li><span>${i + 1}</span></li>`).join('');
    if (!window.gsap || GC.reduced) return staticLesson(G);
    animate(G);
  });

  /* ------------------------------------------------------------ live data for the lesson */
  async function loadLessonData() {
    const [an, recs, as, mc, sc, rl] = await Promise.all([
      GC.api.anomalies(), GC.api.recommendations(), GC.api.assumptions(), GC.api.modelCard(), GC.api.scorecard(), GC.api.rl(),
    ]);
    const A = (k) => as.items.find((x) => x.key === k);
    const gap = an.items.find((a) => a.label === 'empty_but_powered') || null;
    const gapRec = gap ? recs.items.find((r) => (r.anomaly_id && r.anomaly_id === gap.id) || (r.zone_id === gap.zone_id && r.label === gap.label)) : null;
    const drift = an.items.find((a) => a.label === 'drift') || null;

    let cusum = null;
    if (drift && mc.cusum && drift.start && drift.end) {
      const rd = await GC.api.readings(drift.zone_id, 'energy');
      const by = {};
      rd.points.forEach((p) => {
        const ts = p.ts || '';
        if (!ts || ts.slice(0, 10) < drift.start.slice(0, 10) || ts.slice(0, 10) > drift.end.slice(0, 10)) return;
        const day = ts.slice(0, 10);
        (by[day] = by[day] || { a: 0, e: 0 }).a += p.actual || 0;
        by[day].e += p.expected || 0;
      });
      const keys = Object.keys(by).sort().slice(0, 14);
      if (keys.length >= 4) {
        const k = mc.cusum.k ?? 0.5, h = mc.cusum.h ?? 5;
        let S = 0, dayAlert = null;
        const ratios = keys.map((day, i) => {
          const r = by[day].e > 0 ? by[day].a / by[day].e : 1;
          S = Math.max(0, S + r - (1 + k));
          if (dayAlert == null && S >= h) dayAlert = i;
          return r;
        });
        cusum = { zone: drift.zone_id, days: keys.length, ratios, k, h, dayAlert };
      }
    }
    return { gap, gapRec, drift, cusum, A, mc, sc, rl };
  }

  function fillCaptions(data) {
    const g = data.gap;
    const per = (total) => (g && g.n_intervals ? total / g.n_intervals : null);
    $('#lc-zone').textContent = g ? (GC.ZONES[g.zone_id]?.name || g.zone_id) : 'A room';
    const pa = per(g?.actual_total), pe = per(g?.expected_total);
    $('#lc-actual').textContent = pa != null ? `${GC.fmt.num(pa, 2)} ${g.unit}` : '–';
    $('#lc-expected').textContent = pe != null ? `${GC.fmt.num(pe, 2)} ${g.unit}` : '–';
    $('#lc-z').textContent = g && g.robust_z != null ? GC.fmt.num(g.robust_z, 1) : '–';
    $('#lc-zline').textContent = data.mc?.z_threshold != null ? GC.fmt.num(data.mc.z_threshold, 1) : '3.5';
  }

  /* ------------------------------------------------------------ drawing */
  function build(G, data) {
    // 1 · floor plan
    const rooms = [
      ['C1A', 'Classroom 1A', 80, 90, 230, 130, '0.03 kWh'], ['C1B', 'Classroom 1B', 80, 240, 230, 130, '0.02 kWh'],
      ['LAB', 'Computer lab', 80, 390, 230, 170, '0.06 kWh'], ['WASH', 'Washrooms', 370, 70, 200, 110, '3 L'],
      ['PUMP', 'Pump room', 600, 70, 200, 110, '4 L'], ['AUDI', 'Auditorium', 870, 90, 250, 260, '0.04 kWh'],
      ['STAFF', 'Staffroom', 870, 380, 250, 180, '0.05 kWh'],
    ];
    rooms.forEach(([id, name, x, y, w, h, r]) => {
      el('path', { d: wrect(x, y, w, h), stroke: CH, 'stroke-width': 3, fill: 'none', class: 'd', 'data-room': id }, G.plan);
      text(G.plan, x + 14, y + 34, name, 24, CH, { class: 't' });
      text(G.plan, x + w - 14, y + h - 16, r, 15, BL, { 'font-family': MONO, 'text-anchor': 'end', class: 'reading' });
    });
    el('path', { d: wrect(370, 210, 430, 260, 2), stroke: DIM, 'stroke-width': 2, 'stroke-dasharray': '10 9', fill: 'none', class: 'dd' }, G.plan);
    text(G.plan, 585, 350, 'courtyard', 22, DIM, { 'text-anchor': 'middle', class: 't' });
    el('path', { d: wrect(370, 500, 190, 70), stroke: CH, 'stroke-width': 3, fill: 'none', class: 'd' }, G.plan);
    text(G.plan, 384, 542, 'security cabin', 20, CH, { class: 't' });
    const clock = el('g', { class: 't' }, G.plan);
    el('circle', { cx: 640, cy: 600, r: 22, stroke: YE, 'stroke-width': 3, fill: 'none' }, clock);
    el('path', { d: 'M640 586 L640 600 L651 607', stroke: YE, 'stroke-width': 3, fill: 'none', 'stroke-linecap': 'round' }, clock);
    text(clock, 676, 608, 'a reading every 15 minutes', 26, YE);
    el('path', { d: wrect(80, 240, 230, 130, 4), stroke: YE, 'stroke-width': 5, fill: 'none', class: 'hl', opacity: 0 }, G.plan);

    // 2 · graph of normal
    el('path', { d: `M${X(0)} ${Y(0.2) - 10} L${X(0)} ${Y(0)} L${X(14) + 14} ${Y(0)}`, stroke: CH, 'stroke-width': 3, fill: 'none', class: 'd' }, G.graph);
    [[0, '16:00'], [2, '18:00'], [4, '20:00'], [6, '22:00'], [8, '00:00'], [10, '02:00'], [12, '04:00'], [14, '06:00']].forEach(([h, s]) => {
      el('path', { d: `M${X(h)} ${Y(0)} L${X(h)} ${Y(0) + 8}`, stroke: CH, 'stroke-width': 2, class: 'd' }, G.graph);
      text(G.graph, X(h), Y(0) + 32, s, 17, DIM, { 'text-anchor': 'middle', 'font-family': MONO, class: 't' });
    });
    text(G.graph, X(0) - 12, Y(0.2) - 20, 'kWh per 15 min · Classroom 1B', 20, DIM, { class: 't' });
    const bandPts = [], expPts = [];
    for (let h = 0; h <= 14.001; h += 0.25) { expPts.push([X(h), Y(exp(h))]); bandPts.push([X(h), Y(exp(h) * 1.3 + 0.012)]); }
    for (let h = 14; h >= -0.001; h -= 0.25) bandPts.push([X(h), Y(Math.max(0, exp(h) * 0.75 - 0.004))]);
    el('path', { d: line(bandPts) + 'Z', fill: 'rgba(143,211,232,.13)', stroke: 'none', class: 'f' }, G.graph);
    el('path', { d: line(expPts), stroke: BL, 'stroke-width': 3.5, 'stroke-dasharray': '12 9', fill: 'none', class: 'dd' }, G.graph);
    text(G.graph, X(14) - 6, Y(0.02) - 20, 'expected', 24, BL, { 'text-anchor': 'end', class: 't' });
    text(G.graph, X(1.2), Y(0.135), 'class ends', 20, DIM, { class: 't' });
    el('path', { d: `M${325} ${305} C 390 330, 430 360, ${X(0) - 16} ${Y(0.1)}`, stroke: YE, 'stroke-width': 3, fill: 'none', class: 'd arrow' }, G.graph);

    // 3 · the gap (real empty_but_powered incident, or "–" if the backend has none)
    const ap = []; for (let h = 0; h <= 14.001; h += 0.25) ap.push([X(h), Y(act(h))]);
    el('path', { d: line(ap), stroke: CH, 'stroke-width': 4, fill: 'none', class: 'd' }, G.actual);
    const gp = []; for (let h = 3.75; h <= 14.001; h += 0.25) gp.push([X(h), Y(act(h))]);
    for (let h = 14; h >= 3.749; h -= 0.25) gp.push([X(h), Y(exp(h))]);
    el('path', { d: line(gp) + 'Z', fill: 'rgba(242,143,173,.22)', stroke: 'none', class: 'f' }, G.gap);
    el('ellipse', { cx: X(4.05), cy: Y(0.168), rx: 46, ry: 30, stroke: YE, 'stroke-width': 4, fill: 'none', class: 'd', transform: `rotate(-8 ${X(4.05)} ${Y(0.168)})` }, G.gap);
    const zText = data.gap?.robust_z != null ? GC.fmt.num(data.gap.robust_z, 1) : '–';
    const zLine = data.mc?.z_threshold != null ? GC.fmt.num(data.mc.z_threshold, 1) : '3.5';
    text(G.gap, X(4.6), Y(0.2) + 4, `robust z = ${zText}`, 30, YE, { class: 't', id: 'lv-z' });
    text(G.gap, X(4.6), Y(0.2) + 34, `flag line is ${zLine}`, 20, CH, { class: 't' });
    text(G.gap, X(9), Y(0.09), 'the gap = waste', 26, PI, { 'text-anchor': 'middle', class: 't' });

    // 4 · isolation forest
    el('path', { d: wrect(520, 130, 600, 430, 2), stroke: CH, 'stroke-width': 2.5, fill: 'rgba(30,43,38,.92)', class: 'd' }, G.iforest);
    text(G.iforest, 540, 162, 'normal nights for this room', 20, DIM, { class: 't' });
    text(G.iforest, 1100, 545, 'hour of night →', 17, DIM, { 'text-anchor': 'end', 'font-family': MONO, class: 't' });
    text(G.iforest, 534, 548, 'use ÷ normal ↑', 17, DIM, { 'font-family': MONO, class: 't', transform: 'rotate(-90 534 548)' });
    const pr = (() => { let s = 11; return () => ((s = (s * 48271) % 2147483647) / 2147483647); })();
    for (let i = 0; i < 46; i++) el('circle', { cx: 560 + pr() * 520, cy: 445 + pr() * 80 - pr() * 30, r: 5, fill: CH, opacity: 0.85, class: 'dot' }, G.iforest);
    el('circle', { cx: 760, cy: 205, r: 10, fill: PI, class: 'dot odd' }, G.iforest);
    [['M700 140 L700 556'], ['M700 300 L1116 300'], ['M820 140 L820 300']].forEach(([d], i) => el('path', { d, stroke: YE, 'stroke-width': 3, 'stroke-dasharray': '9 7', fill: 'none', class: 'cut cut' + i }, G.iforest));
    text(G.iforest, 838, 190, 'cut off in 3 cuts', 26, YE, { class: 't' });
    text(G.iforest, 838, 220, 'a normal reading needs 10+', 19, CH, { class: 't' });
    const stamp = el('g', { class: 't stamp', transform: 'rotate(-7 960 400)' }, G.iforest);
    el('path', { d: wrect(880, 370, 210, 56, 2), stroke: YE, 'stroke-width': 3.5, fill: 'none' }, stamp);
    text(stamp, 985, 408, 'HIGH CONFIDENCE', 26, YE, { 'text-anchor': 'middle' });

    // 5 · cusum (real daily actual/expected ratio for a real drift incident, from /api/readings, if one exists)
    el('path', { d: wrect(520, 130, 600, 430, 2), stroke: CH, 'stroke-width': 2.5, fill: 'rgba(30,43,38,.92)', class: 'd' }, G.cusum);
    const cu = data.cusum;
    const headTxt = cu ? `${GC.ZONES[cu.zone]?.name || cu.zone} · ${cu.days} days, from the meter` : '–';
    text(G.cusum, 540, 162, headTxt, 20, DIM, { class: 't', id: 'lv-cusum-head' });
    const ratios = cu ? cu.ratios : [1, 1, 1, 1, 1, 1, 1];
    const h = cu ? cu.h : 5, k = cu ? cu.k : 0.5;
    const limitY = 540 - h * 30;
    let S = 0; const sp = [];
    ratios.forEach((v, i) => {
      const x = 570 + i * 38;
      el('path', { d: `M${x} 540 L${x} ${540 - v * 34}`, stroke: BL, 'stroke-width': 14, 'stroke-linecap': 'round', class: 'd bar' }, G.cusum);
      S = Math.max(0, S + v - (1 + k)); sp.push([x, 540 - S * 30]);
    });
    el('path', { d: `M550 ${limitY} L1100 ${limitY}`, stroke: PI, 'stroke-width': 2.5, 'stroke-dasharray': '10 8', class: 'dd' }, G.cusum);
    text(G.cusum, 1100, limitY - 10, cu ? `limit h = ${GC.fmt.num(h, 1)}` : '–', 20, PI, { 'text-anchor': 'end', class: 't', id: 'lv-cusum-h' });
    el('path', { d: line(sp), stroke: YE, 'stroke-width': 4, fill: 'none', class: 'd' }, G.cusum);
    text(G.cusum, 556, 470, 'daily use ÷ expected, from the meter', 18, BL, { class: 't' });
    if (cu && cu.dayAlert != null) {
      const ax = 570 + cu.dayAlert * 38;
      el('ellipse', { cx: ax, cy: limitY, rx: 28, ry: 22, stroke: YE, 'stroke-width': 3.5, fill: 'none', class: 'd' }, G.cusum);
      text(G.cusum, ax + 36, 240, 'running total crosses', 22, YE, { class: 't' });
      text(G.cusum, ax + 36, 268, `the limit → drift alert, day ${cu.dayAlert + 1}`, 22, YE, { class: 't', id: 'lv-cusum-day' });
    } else {
      text(G.cusum, 700, 254, 'no drift incident flagged yet', 22, YE, { class: 't', id: 'lv-cusum-day' });
    }

    // 6 · the recommendation note (real incident + its backend recommendation)
    el('path', { d: wrect(520, 120, 610, 450, 2), stroke: CH, 'stroke-width': 3, fill: 'rgba(30,43,38,.94)', class: 'd' }, G.note);
    const g = data.gap, rec = data.gapRec;
    const noteHead = g ? `${GC.ZONES[g.zone_id]?.name || g.zone_id} · ${GC.LABELS[g.label]?.name || g.label}` : '–';
    text(G.note, 548, 168, noteHead, 30, PI, { class: 't', id: 'lv-note-head' });
    text(G.note, 548, 204, truncate(g?.explanation, 70) || '–', 19, CH, { class: 't', id: 'lv-note-expl' });
    text(G.note, 548, 248, 'Do this:', 24, YE, { class: 't' });
    text(G.note, 548, 278, truncate(rec?.detail, 62) || truncate(rec?.title, 62) || '–', 20, CH, { class: 't', id: 'lv-note-step1' });
    text(G.note, 548, 306, 'Check it again after the fix at the next review.', 20, CH, { class: 't' });
    el('path', { d: wrect(548, 340, 260, 190, 2), stroke: MI, 'stroke-width': 3, fill: 'none', class: 'd' }, G.note);
    text(G.note, 566, 374, 'MEASURED', 18, MI, { 'font-family': MONO, class: 't' });
    const measQty = g ? `${GC.fmt.num(g.excess, 1)} ${g.unit}` : '–', measInr = rec?.measured_inr != null ? GC.fmt.inr(rec.measured_inr) : '–';
    text(G.note, 566, 420, `${measQty} · ${measInr}`, 30, CH, { class: 't', id: 'lv-measured' });
    text(G.note, 566, 452, 'tonight, from the meter:', 16, DIM, { class: 't' });
    text(G.note, 566, 474, 'actual − expected', 16, DIM, { class: 't' });
    el('path', { d: wrect(838, 340, 270, 190, 2), stroke: YE, 'stroke-width': 3, 'stroke-dasharray': '11 8', fill: 'none', class: 'dd' }, G.note);
    text(G.note, 856, 374, 'ESTIMATED / YEAR', 18, YE, { 'font-family': MONO, class: 't' });
    const est = rec?.est;
    text(G.note, 856, 420, est ? `${GC.fmt.inr(est.p10)} – ${GC.fmt.inr(est.p90)}` : 'no estimate yet', est ? 28 : 22, CH, { class: 't', id: 'lv-est-range' });
    text(G.note, 856, 452, est ? `median ${GC.fmt.inr(est.p50)} if fixed` : '', 16, DIM, { class: 't', id: 'lv-est-median' });
    const tariff = data.A('tariff'), recur = g && data.A('recurrence_' + g.label), fix = data.A('fix_rate');
    const assum1 = tariff ? `assumes ₹${GC.fmt.num(+tariff.value, 1)}/kWh, ${recur ? `${recur.value} ${recur.unit || ''}`.trim() : '–'}` : '–';
    const fixPct = fix ? (fix.unit === 'share' ? `${Math.round(fix.value * 100)}%` : `${fix.value}${fix.unit || ''}`) : null;
    const assum2 = fixPct ? `repeats/yr, fix works ${fixPct}` : '';
    text(G.note, 856, 474, assum1, 16, DIM, { class: 't', id: 'lv-assum1' });
    text(G.note, 856, 496, assum2, 16, DIM, { class: 't', id: 'lv-assum2' });

    // 7 · act and check
    const fp = []; for (let h = 0; h <= 14.001; h += 0.25) fp.push([X(h), Y(act(h, 4.75))]);
    el('path', { d: line(fp), stroke: MI, 'stroke-width': 4.5, fill: 'none', class: 'd' }, G.fixed);
    el('path', { d: `M${X(4.9) - 14} ${Y(0.06)} l12 14 l24 -30`, stroke: MI, 'stroke-width': 5, fill: 'none', 'stroke-linecap': 'round', class: 'd' }, G.fixed);
    text(G.fixed, X(5.4), Y(0.075), 'switched off, back to normal', 24, MI, { class: 't' });
    text(G.fixed, X(5.4), Y(0.075) + 30, 'saving counted from real readings at dawn', 19, CH, { class: 't' });
  }

  /* ------------------------------------------------------------ animation */
  function prep(g) {
    $$('.d, .dd, .cut', g).forEach((p) => {
      const L = p.getTotalLength ? p.getTotalLength() : 0;
      p.style.strokeDasharray = p.classList.contains('dd') || p.classList.contains('cut') ? p.getAttribute('stroke-dasharray') : L + ' ' + L;
      if (!p.classList.contains('dd') && !p.classList.contains('cut')) p.style.strokeDashoffset = L;
    });
  }
  function animate(G) {
    gsap.registerPlugin(ScrollTrigger);
    Object.values(G).forEach(prep);
    gsap.set([G.graph, G.actual, G.gap, G.iforest, G.cusum, G.note, G.fixed], { opacity: 0 });
    gsap.set($$('.t, .reading, .f', $('#lboard')), { opacity: 0 });
    gsap.set($$('.dd, .cut', $('#lboard')), { opacity: 0 });
    gsap.set($$('.dot', G.iforest), { opacity: 0, scale: 0, transformOrigin: '50% 50%' });

    const tl = gsap.timeline({ defaults: { ease: 'none' } });
    const draw = (sel, at, dur = 2.5, stagger = 0.15) => tl.to(sel, { strokeDashoffset: 0, duration: dur, stagger }, at);
    const show = (sel, at, dur = 1.2, stagger = 0.08) => tl.to(sel, { opacity: 1, duration: dur, stagger }, at);
    const hide = (sel, at, dur = 1) => tl.to(sel, { opacity: 0, duration: dur }, at);
    const caps = $$('.lcap'), lis = $$('#lsteps li');
    gsap.set(caps, { opacity: 0, y: 20 });
    caps.forEach((c, i) => {
      tl.to(c, { opacity: 1, y: 0, duration: 1.2 }, i * 10 + 0.3);
      if (i < caps.length - 1) tl.to(c, { opacity: 0, y: -16, duration: 1 }, i * 10 + 9);
    });

    // 1 meters
    draw($$('.d', G.plan), 0.2, 3, 0.12);
    show($$('.dd', G.plan), 1.5);
    show($$('.t', G.plan), 2, 1.4, 0.1);
    show($$('.reading', G.plan), 3.6, 0.8, 0.12);
    tl.add('s0', 7);
    // 2 normal: plan shrinks to the corner, Classroom 1B is picked out, the graph is drawn
    tl.to(G.plan, { scale: 0.34, x: 20, y: 18, transformOrigin: '0 0', duration: 2.5, ease: 'power2.inOut' }, 10);
    tl.to('.hl', { opacity: 1, duration: 0.8 }, 11.5);
    tl.to(G.graph, { opacity: 1, duration: 0.6 }, 11.2);
    draw($$('.d:not(.arrow)', G.graph), 11.4, 2, 0.05);
    show($$('.t', G.graph), 12.5, 1, 0.05);
    show($$('.f', G.graph), 13.5, 1.2);
    show($$('.dd', G.graph), 13.5, 1.2);
    draw($$('.arrow', G.graph), 14.2, 1.4);
    tl.add('s1', 17);
    // 3 gap
    tl.to(G.actual, { opacity: 1, duration: 0.4 }, 20.2);
    draw($$('.d', G.actual), 20.3, 3);
    tl.to(G.gap, { opacity: 1, duration: 0.4 }, 22.6);
    show($$('.f', G.gap), 22.8, 1.2);
    draw($$('.d', G.gap), 23.2, 1.4);
    show($$('.t', G.gap), 23.8, 1, 0.2);
    tl.add('s2', 27);
    // 4 isolation forest
    tl.to([G.graph, G.actual, G.gap], { opacity: 0.12, duration: 1 }, 30);
    tl.to(G.iforest, { opacity: 1, duration: 0.6 }, 30.4);
    draw($$('.d', G.iforest), 30.5, 1.4);
    show($$('.t:not(.stamp)', G.iforest), 31.2, 0.8, 0.1);
    tl.to($$('.dot', G.iforest), { opacity: 1, scale: 1, duration: 0.6, stagger: 0.02, ease: 'back.out(2)' }, 31.4);
    $$('.cut', G.iforest).forEach((c, i) => tl.to(c, { opacity: 1, duration: 0.6 }, 33 + i * 0.7));
    tl.to('.stamp', { opacity: 1, scale: 1, duration: 0.6, ease: 'back.out(3)' }, 35.4);
    gsap.set('.stamp', { scale: 1.4, transformOrigin: '50% 50%' });
    tl.add('s3', 37);
    // 5 cusum
    hide(G.iforest, 40);
    tl.to(G.cusum, { opacity: 1, duration: 0.6 }, 40.4);
    draw($$('.d:not(.bar)', G.cusum).slice(0, 1), 40.5, 1.2);
    show($$('.t', G.cusum), 41, 0.8, 0.1);
    draw($$('.bar', G.cusum), 41.4, 0.5, 0.12);
    show($$('.dd', G.cusum), 42.8, 0.6);
    draw($$('.d:not(.bar)', G.cusum).slice(1), 43.2, 2.4, 0.5);
    tl.add('s4', 47);
    // 6 recommendation
    hide(G.cusum, 50);
    tl.to(G.note, { opacity: 1, duration: 0.6 }, 50.4);
    draw($$('.d', G.note), 50.5, 1.6, 0.2);
    show($$('.dd', G.note), 51.6, 0.6);
    show($$('.t', G.note), 51.2, 0.7, 0.18);
    tl.add('s5', 57);
    // 7 act & check
    hide(G.note, 60);
    tl.to([G.graph], { opacity: 1, duration: 1 }, 60.4);
    tl.to([G.actual, G.gap], { opacity: 0.2, duration: 1 }, 60.4);
    tl.to(G.fixed, { opacity: 1, duration: 0.4 }, 61);
    draw($$('.d', G.fixed), 61.2, 2.6, 0.6);
    show($$('.t', G.fixed), 63, 1, 0.3);
    tl.add('s6', 67);
    tl.set({}, {}, 70);

    const n = lis.length;
    const st = ScrollTrigger.create({
      trigger: '#lesson', start: 'top top', end: () => '+=' + Math.round(innerHeight * 7), pin: true, scrub: 0.6, animation: tl,
      anticipatePin: 1, invalidateOnRefresh: true,
      snap: { snapTo: 'labelsDirectional', duration: { min: 0.35, max: 0.9 }, delay: 0.08, ease: 'power2.inOut' },
      onUpdate: (self) => {
        const step = Math.min(n - 1, Math.floor((tl.time() + 0.01) / 10));
        lis.forEach((li, i) => { li.classList.toggle('on', i === step); li.classList.toggle('done', i < step); });
        $('#lhint').style.opacity = self.progress > 0.97 ? 0 : 1;
      },
    });
    lis.forEach((li, i) => li.addEventListener('click', () => {
      const y = st.start + (st.end - st.start) * (tl.labels['s' + i] / tl.duration());
      GC.lenis ? GC.lenis.scrollTo(y) : window.scrollTo({ top: y, behavior: 'smooth' });
    }));
    lis.forEach((li) => (li.style.cursor = 'pointer'));
    $('#lsteps').removeAttribute('aria-hidden');
  }

  function staticLesson(G) {
    G.iforest.style.display = G.cusum.style.display = G.note.style.display = G.fixed.style.display = 'none';
    G.plan.setAttribute('transform', 'translate(20 18) scale(.34)');
    $('.hl').setAttribute('opacity', 1);
    $('#lesson').classList.add('static');
  }

  /* ------------------------------------------------------------ below the lesson */
  function buildScenarios() {
    const list = [
      ['phantom_load', 'Computer lab, weekends', 'Robust z-score'],
      ['empty_but_powered', 'Classrooms, auditorium after a booking', 'z-score + Isolation Forest'],
      ['night_leak', 'Washrooms after midnight', 'z-score, 4 readings in a row'],
      ['overflow', 'Pump room, early morning', 'z-score, flags instantly'],
      ['drift', 'Old AC in Classroom 1A', 'CUSUM over days'],
    ];
    $('#scen').innerHTML = list.map(([k, where, how], i) => `<div class="sitem reveal" data-delay="${i * 0.06}"><h3>${GC.LABELS[k].name}</h3><p>${GC.LABELS[k].blurb}</p><span class="label">${where}</span><span class="how">${how}</span></div>`).join('');
    GC.reveal($('#scen'));
  }
  function honest(data) {
    const sc = data.sc, rl = data.rl;
    const ab = sc.ablation || [];
    const med = ab.find((v) => /median/.test(v.variant)), gbr = ab.find((v) => /^gbr(_baseline)?$/.test(v.variant));
    $('#h-fa').textContent = med && gbr ? `${GC.fmt.num(med.false_alarms)} → ${GC.fmt.num(gbr.false_alarms)}` : '–';
    const d = sc.scenarios.find((s) => s.scenario === 'drift');
    $('#h-drift').textContent = d && d.recall != null ? GC.fmt.pct(d.recall) : '–';
    const q = rl.policies.find((p) => /q_learn/.test(p.policy)), r = rl.policies.find((p) => /random/.test(p.policy)), gr = rl.policies.find((p) => /greedy/.test(p.policy));
    if (q && gr && gr.reward) {
      const ratio = q.reward / gr.reward;
      $('#h-rl').textContent = ratio > 0.97 && ratio < 1.03 ? '≈ greedy' : `${GC.fmt.num(ratio, 2)}× greedy`;
    } else if (q && r && r.reward) {
      $('#h-rl').textContent = `${GC.fmt.num(q.reward / r.reward, 1)}× rookie`;
    } else {
      $('#h-rl').textContent = '–';
    }
  }
})();
