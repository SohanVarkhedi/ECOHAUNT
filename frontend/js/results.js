/* results.js: the campus dashboard.
   Brief: run an anomaly-detection method, detect ≥2 test scenarios, show results, give a zone-specific recommendation
   linked to each detected condition, estimate savings with stated assumptions, keep estimated apart from measured. */
(function () {
  const GC = window.GC;
  const $ = (s, r = document) => r.querySelector(s);
  const C = () => GC.C;
  const AX = (t) => ({ display: true, text: t, color: GC.C.dim, font: { family: '"Azeret Mono",monospace', size: 10 } });
  const LBL = { family: '"Hanken Grotesk","Rupee",sans-serif', size: 12 };

  /* specific recommendations, by zone + detected condition (the backend's own text wins when it has one) */
  const REC = {
    'LAB|phantom_load': ['Shut the lab down properly after hours', ['Set the 30 PCs to shut down automatically at 18:30 (power policy).', 'Put monitors and chargers on one switched strip per row and switch off at the wall.', 'Lab assistant does a two-minute switch-off check every Friday.'], 'Standby power kept flowing all weekend with nobody in the lab.'],
    'AUDI|empty_but_powered': ['Tie the auditorium AC to the booking', ['Switch the AC bank off within 30 minutes of a booking ending.', 'Fit a booking-linked timer so it turns off by itself.'], 'The AC bank kept running after the event ended.'],
    'C1A|empty_but_powered': ['Auto-off for Classroom 1A lights and fans', ['Switch off at the classroom board tonight.', 'Fit a 17:00 auto-off timer on the lights and fans circuit.', 'Last teacher out checks the switches.'], 'Lights and fans on with nobody inside and no class booked.'],
    'C1B|empty_but_powered': ['Auto-off for Classroom 1B lights and fans', ['Switch off at the classroom board tonight.', 'Fit a 17:00 auto-off timer on the lights and fans circuit.', 'Last teacher out checks the switches.'], 'Lights and fans on with nobody inside and no class booked.'],
    'WASH|night_leak': ['Fix the running cistern', ['Report the boys’ toilet cistern for repair: replace the flapper and flush valve.', 'Close its isolation valve overnight until it is fixed.'], 'Water kept flowing all night with nobody using the washrooms.'],
    'PUMP|overflow': ['Stop the overhead tank overflowing', ['Repair or replace the tank’s float valve.', 'Add a level switch that cuts the pump when the tank is full.', 'Until then, switch the pump off by hand once the tank fills.'], 'The pump kept filling a tank that was already full.'],
    'STAFF|phantom_load': ['Cut the staffroom’s overnight standby', ['Put the water cooler and microwave on a timer that is off 19:00–07:00.', 'Leave only the fridge on overnight.'], 'Appliances drew standby power all night.'],
    drift: ['Service the ageing AC', ['Clean the filters and check the refrigerant charge.', 'Watch its daily use for a week after the service.'], 'Its use has crept up a little every day for two weeks.'],
    phantom_load: ['Switch off standby loads after hours', ['Put the always-plugged devices on a switched strip or timer.', 'Add a closing-time switch-off check.'], 'Standby power with nobody inside.'],
    empty_but_powered: ['Switch off and add a timer', ['Switch off at the board.', 'Fit an auto-off timer for after-hours.'], 'Near-full load in an empty room.'],
    night_leak: ['Repair the leak', ['Report the fixture for repair.', 'Close the isolation valve overnight until fixed.'], 'Water flowing at night with nobody using it.'],
    overflow: ['Stop the overflow', ['Fix the float valve.', 'Add an automatic pump cut-off.'], 'Pump running with the tank full.'],
  };

  const S = { zone: 'LAB', inc: [], sel: null, chart: null, fc: null, recs: [], mc: null, as: null, tariff: 7.3, water: 0.05 };

  document.addEventListener('DOMContentLoaded', init);

  async function init() {
    GC.chartTheme();
    const [an, recs, mc, as, sc] = await Promise.all([GC.api.anomalies(), GC.api.recommendations(), GC.api.montecarlo(), GC.api.assumptions(), GC.api.scorecard()]);
    S.recs = recs.items; S.mc = mc; S.as = as;
    S.tariff = +(as.items.find((a) => a.key === 'tariff')?.value) || 7.3;
    S.water = (+(as.items.find((a) => a.key === 'water_cost')?.value) || 50) / 1000;
    $('#src').innerHTML = GC.srcChip(an);
    if (an._source === 'none' && recs._source === 'none' && mc._source === 'none' && as._source === 'none' && sc._source === 'none') {
      $('main').insertAdjacentHTML('afterbegin', GC.emptyState());
    }

    const cost = (a) => (a.excess || 0) * (a.unit === 'L' ? S.water : S.tariff);
    S.inc = an.items.map((a) => ({ ...a, inr: cost(a) })).sort((a, b) => b.inr - a.inr);
    kpis(sc);
    zonePicker();
    incidentList();
    tests(sc);
    evidence(sc);
    modelCard();
    if (S.inc.length) select(S.inc[0], false); else drawZone();
    $('#fc-toggle').addEventListener('change', drawZone);
    if (window.gsap && !GC.reduced) gsap.from('.kpis > div, .dgrid > *, .rec, .tests, .evidence > *', { opacity: 0, y: 20, duration: 0.8, stagger: 0.07, ease: 'power3.out', clearProps: 'all' });
  }

  /* ---------------- headline numbers ---------------- */
  function kpis(sc) {
    $('#k-inc').textContent = GC.fmt.num(S.inc.length);
    const zones = new Set(S.inc.map((i) => i.zone_id));
    $('#k-inc-s').textContent = `in ${zones.size} of 7 zones`;
    const caught = sc.scenarios.filter((s) => (s.recall || 0) > 0);
    $('#k-sc').textContent = `${caught.length} / ${sc.scenarios.length}`;
    $('#k-sc-s').textContent = caught.length >= 2 ? 'planted fault types detected (brief asks for 2+)' : 'planted fault types detected';
    const kwh = S.inc.filter((a) => a.unit === 'kWh').reduce((s, a) => s + (a.excess || 0), 0), l = S.inc.filter((a) => a.unit === 'L').reduce((s, a) => s + (a.excess || 0), 0);
    $('#k-meas').textContent = GC.fmt.inr(kwh * S.tariff + l * S.water);
    $('#k-meas-s').textContent = `${GC.fmt.num(kwh)} kWh and ${GC.fmt.num(l)} L above expected`;
    const ests = S.inc.slice(0, 5).map(estimate).filter(Boolean);
    if (ests.length) {
      const sum = (k) => ests.reduce((s, e) => s + (e[k] || 0), 0);
      $('#k-est').textContent = GC.fmt.inr(sum('p50'));
      $('#k-est-s').textContent = `top ${ests.length} fixes · range ${GC.fmt.inr(sum('p10'))} to ${GC.fmt.inr(sum('p90'))}`;
    } else {
      $('#k-est').textContent = 'no estimate yet';
      $('#k-est-s').textContent = 'the backend has no Monte Carlo estimate for these incidents yet';
    }
  }

  /* ---------------- zones + chart ---------------- */
  function zonePicker() {
    const flagged = new Set(S.inc.map((i) => i.zone_id));
    const box = $('#zpick');
    box.innerHTML = GC.ZONE_ORDER.map((z) => `<button data-z="${z}" class="${flagged.has(z) ? 'alert' : ''}" aria-pressed="${z === S.zone}" title="${flagged.has(z) ? 'Has detected problems' : 'No problems detected'}">${GC.ZONES[z].name}</button>`).join('');
    box.addEventListener('click', (e) => { const b = e.target.closest('button'); if (!b) return; S.zone = b.dataset.z; mark(); drawZone(); });
  }
  const mark = () => document.querySelectorAll('#zpick button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.z === S.zone));

  async function drawZone() {
    const z = S.zone, meta = GC.ZONES[z];
    const r = await GC.api.readings(z, meta.metric);
    if (S.zone !== z) return;
    const showFc = $('#fc-toggle').checked;
    $('#fc-key').hidden = !showFc;
    const pts = r.points.slice(-192);
    let labels = pts.map((p) => (p.ts || '').slice(5, 16).replace('T', ' '));
    const pad = (arr, n) => arr.concat(Array(n).fill(null));
    let fcE = [], fcLo = [], fcHi = [], n = 0;
    if (showFc) {
      S.fc = S.fc || (await GC.api.forecast());
      const s = S.fc.series.find((x) => x.zone_id === z && x.metric === meta.metric) || S.fc.series.find((x) => x.zone_id === z);
      if (s) {
        n = s.points.length;
        labels = labels.concat(s.points.map((p) => 'next ' + (p.ts || '').slice(11, 16)));
        fcE = Array(pts.length).fill(null).concat(s.points.map((p) => p.expected));
        fcLo = Array(pts.length).fill(null).concat(s.points.map((p) => p.p10));
        fcHi = Array(pts.length).fill(null).concat(s.points.map((p) => p.p90));
      }
    }
    const data = {
      labels,
      datasets: [
        { label: 'low', data: pad(pts.map((p) => p.lo), n), borderWidth: 0, pointRadius: 0 },
        { label: 'Normal range', data: pad(pts.map((p) => p.hi), n), borderWidth: 0, pointRadius: 0, fill: '-1', backgroundColor: C().band },
        { label: 'Expected', data: pad(pts.map((p) => p.expected), n), borderColor: C().mist, borderDash: [5, 4], borderWidth: 1.5 },
        { label: 'Actual', data: pad(pts.map((p) => p.actual), n), borderColor: C().ai, pointRadius: pad(pts.map((p) => (p.flag ? 4 : 0)), n), pointBackgroundColor: C().base, pointBorderColor: C().surface, pointBorderWidth: 2 },
        { label: 'Forecast P10', data: fcLo, borderWidth: 0, pointRadius: 0 },
        { label: 'Forecast P90', data: fcHi, borderWidth: 0, pointRadius: 0, fill: '-1', backgroundColor: 'rgba(244,211,94,.14)' },
        { label: 'Forecast', data: fcE, borderColor: C().torch, borderDash: [6, 5], borderWidth: 2 },
      ],
    };
    $('#z-sub').textContent = `${meta.name} · ${r.unit} per 15 min · last 2 days${showFc ? ' + next 24 h' : ''}`;
    if (S.chart) { S.chart.data = data; S.chart.update(); return; }
    S.chart = new Chart($('#c-zone').getContext('2d'), {
      type: 'line', data,
      options: {
        interaction: { mode: 'index', intersect: false },
        scales: { x: { grid: { display: false }, ticks: { maxTicksLimit: 7, maxRotation: 0 } }, y: { beginAtZero: true, ticks: { maxTicksLimit: 5 } } },
        plugins: { tooltip: { filter: (i) => [2, 3, 6].includes(i.datasetIndex) && i.parsed.y != null, callbacks: { label: (i) => ` ${i.dataset.label}: ${GC.fmt.num(i.parsed.y, i.parsed.y < 10 ? 2 : 0)}` } } },
      },
    });
  }

  /* ---------------- incidents + the recommendation ---------------- */
  function incidentList() {
    const ul = $('#incidents');
    if (!S.inc.length) { ul.innerHTML = '<li class="sub">No problems detected.</li>'; return; }
    ul.innerHTML = S.inc.map((a, i) => {
      const amt = a.unit === 'L' ? `${GC.fmt.num(a.excess)} L` : `${GC.fmt.num(a.excess, 1)} kWh`;
      return `<li><button class="inc" data-i="${i}" aria-pressed="false"><span class="ic ${a.confidence === 'high' ? '' : 'review'}" title="${a.confidence === 'high' ? 'High confidence' : 'Needs review'}"></span><span><b>${GC.esc(GC.ZONES[a.zone_id]?.name || a.zone_id)}</b><small>${GC.esc(GC.LABELS[a.label]?.name || a.label)} · ${GC.esc((a.start || '').slice(0, 10))}</small></span><span class="amt">${GC.fmt.inr(a.inr)}<small>${amt}</small></span></button></li>`;
    }).join('');
    ul.addEventListener('click', (e) => { const b = e.target.closest('.inc'); if (b) select(S.inc[+b.dataset.i], true); });
  }

  function recFor(a) {
    const api = S.recs.find((r) => (r.id && a.id && r.anomaly_id === a.id) || (r.zone_id === a.zone_id && r.label === a.label));
    const t = REC[`${a.zone_id}|${a.label}`] || REC[a.label] || ['Check this room', ['Inspect the devices in this room after hours.'], ''];
    return { title: api?.title || t[0], steps: api?.detail ? [api.detail, ...t[1].slice(1)] : t[1], why: t[2], api };
  }
  /* estimated yearly saving: only the backend's Monte Carlo estimate for this incident. No formula fallback:
     if the backend has no estimate for it, there is no estimate (null), and the page says so. */
  function estimate(a) {
    const api = S.recs.find((r) => r.zone_id === a.zone_id && r.label === a.label && r.est);
    if (api) return { ...api.est, src: 'Monte Carlo, 10,000 draws' };
    const top = S.mc?.top?.find((t) => (t.id && t.id === a.id) || (t.zone_id === a.zone_id && t.label === a.label && (t.start || '').slice(0, 10) === (a.start || '').slice(0, 10)));
    if (top && top.est_inr) return { ...top.est_inr, src: 'Monte Carlo, 10,000 draws' };
    return null;
  }

  function select(a, scroll) {
    S.sel = a;
    document.querySelectorAll('.inc').forEach((b) => b.setAttribute('aria-pressed', S.inc[+b.dataset.i] === a));
    if (S.zone !== a.zone_id) { S.zone = a.zone_id; mark(); drawZone(); } else if (!S.chart) drawZone();
    const zone = GC.ZONES[a.zone_id]?.name || a.zone_id, lab = GC.LABELS[a.label] || { name: a.label, blurb: '' };
    $('#r-title').textContent = `${zone} · ${lab.name}`;
    $('#r-expl').textContent = a.explanation || lab.blurb;
    const hours = a.start && a.end ? Math.max(0.25, (new Date(a.end) - new Date(a.start)) / 36e5) : null;
    const rows = [
      ['When', `${(a.start || '').replace('T', ' ')}${a.end && a.end !== a.start ? ' → ' + a.end.slice(11, 16) : ''}`],
      ['Lasted', hours ? `${GC.fmt.num(hours, 1)} h` : '–'],
      ['Method', a.label === 'drift' ? 'CUSUM on daily residuals' : 'Robust z-score on actual − expected'],
      ['Peak score', a.robust_z != null ? `robust z ${GC.fmt.num(a.robust_z, 1)} (flag line 3.5)` : '–'],
      ['Confidence', a.confidence === 'high' ? 'High · Isolation Forest agrees' : 'Review · Isolation Forest did not confirm'],
    ];
    $('#r-dl').innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${GC.esc(v)}</dd>`).join('');
    const rec = recFor(a);
    $('#r-do-title').textContent = rec.title;
    $('#r-steps').innerHTML = rec.steps.map((s) => `<li>${GC.esc(s)}</li>`).join('');
    $('#r-why').textContent = rec.why ? 'Why: ' + rec.why : '';
    const amt = a.unit === 'L' ? `${GC.fmt.num(a.excess)} L` : `${GC.fmt.num(a.excess, 1)} kWh`;
    $('#r-meas').textContent = `${amt} · ${GC.fmt.inr(a.inr)}`;
    const e = estimate(a);
    if (e) {
      $('#r-est').textContent = `${GC.fmt.inr(e.p10)} – ${GC.fmt.inr(e.p90)}`;
      $('#r-est-s').textContent = `Median ${GC.fmt.inr(e.p50)} a year if the fix is made. Source: ${e.src}.`;
    } else {
      $('#r-est').textContent = 'no estimate yet';
      $('#r-est-s').textContent = 'The backend has no Monte Carlo estimate for this incident yet.';
    }
    const A = (k) => S.as.items.find((x) => x.key === k);
    const recur = A('recurrence_' + a.label), dur = A('duration_until_fixed_' + a.label);
    const items = [
      [a.unit === 'L' ? 'Water cost' : 'Electricity tariff', a.unit === 'L' ? `₹${GC.fmt.num(S.water * 1000)} per kL` : `₹${S.tariff} per kWh`, (a.unit === 'L' ? A('water_cost') : A('tariff'))?.basis],
      ['Repeats per year', recur?.value != null ? `${recur.value} ${recur.unit || ''}`.trim() : '–', recur?.basis || 'sampled in each draw'],
      ['Fix works', A('fix_rate')?.value != null ? (A('fix_rate').unit === 'share' ? `${Math.round(A('fix_rate').value * 100)}%` : `${A('fix_rate').value}${A('fix_rate').unit || ''}`) : '–', A('fix_rate')?.basis || 'sampled in each draw'],
      ['Days until fixed', dur?.value != null ? `${dur.value} ${dur.unit || ''}`.trim() : '–', dur?.basis || 'sampled in each draw'],
    ];
    $('#r-assump').innerHTML = '<li style="list-style:none;margin-left:-2px;color:var(--chalk-3);font:600 11px/1.6 var(--f-mono);letter-spacing:.08em;text-transform:uppercase">Assumptions behind the estimate</li>' + items.map(([k, v, b]) => `<li><b>${GC.esc(k)}:</b> ${GC.esc(v)}${b ? ` <span style="color:var(--chalk-3)">(${GC.esc(b)})</span>` : ''}</li>`).join('');
    if (window.gsap && !GC.reduced) gsap.fromTo('#rec > div', { opacity: 0.2, y: 8 }, { opacity: 1, y: 0, duration: 0.5, stagger: 0.06 });
    if (scroll && innerWidth < 1100) $('#rec').scrollIntoView({ behavior: GC.reduced ? 'auto' : 'smooth', block: 'start' });
  }

  /* ---------------- test scenarios ---------------- */
  function tests(sc) {
    const where = { phantom_load: 'Computer lab, weekends', empty_but_powered: 'Auditorium after bookings', night_leak: 'Washrooms at night', overflow: 'Pump room', drift: 'Classroom 1A, old AC' };
    const bar = (v) => `<span class="cell-bar">${GC.fmt.pct(v)}<i style="width:${Math.round((v || 0) * 70)}px"></i></span>`;
    const ok = '<svg viewBox="0 0 16 16"><path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>';
    const no = '<svg viewBox="0 0 16 16"><path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>';
    $('#tests').innerHTML = '<thead><tr><th>Scenario</th><th>Planted in</th><th>Detected</th><th class="num">Recall</th><th class="num">Precision</th><th class="num">First flag</th><th>Method</th></tr></thead><tbody>' +
      sc.scenarios.map((s) => `<tr><td>${GC.LABELS[s.scenario]?.name || s.scenario}</td><td style="color:var(--chalk-2)">${where[s.scenario] || '–'}</td><td>${(s.recall || 0) > 0 ? `<span class="status good">${ok}Yes</span>` : `<span class="status bad">${no}No</span>`}</td><td class="num">${bar(s.recall)}</td><td class="num">${bar(s.precision)}</td><td class="num">${s.delay != null ? GC.fmt.num(s.delay * 15) + ' min' : '–'}</td><td style="color:var(--chalk-2);font-size:14px">${s.scenario === 'drift' ? 'CUSUM' : 'Robust z' + ((s.iforest || 0) > 0 ? ' + Isolation Forest' : '')}</td></tr>`).join('') + '</tbody>';
    const gh = sc.genuine_high, gt = sc.genuine_total;
    $('#t-genuine').textContent = gh != null && gt != null
      ? `Genuine high-use events wrongly marked high confidence: ${GC.fmt.num(gh)} of ${GC.fmt.num(gt)}`
      : '–';
  }

  /* ---------------- evidence ---------------- */
  async function evidence(sc) {
    const ab = sc.ablation || [];
    const name = { median_baseline: 'Median', gbr_baseline: 'Boosting', gbr_plus_iforest: '+ IForest', gbr_plus_iforest_plus_cusum: '+ CUSUM' };
    if (ab.length) GC.lazyChart($('#c-fa'), (ctx) => new Chart(ctx, {
      type: 'bar',
      data: { labels: ab.map((v) => name[v.variant] || v.variant), datasets: [{ label: 'False alarms', data: ab.map((v) => v.false_alarms), backgroundColor: ab.map((_, i) => C().ramp[Math.min(3, i)]), maxBarThickness: 40 }] },
      options: { layout: { padding: { top: 20 } }, scales: { y: { display: false, beginAtZero: true }, x: { grid: { display: false }, ticks: { font: LBL, color: C().mist } } } },
      plugins: [GC.barLabels((v) => GC.fmt.num(v))],
    }));
    else $('#c-fa').closest('.slate').querySelector('.sub').textContent = 'Needs the ablation block from make eval.';

    const p50Tick = { id: 'p50', afterDatasetsDraw(ch) { const x = ch.scales.x, c = ch.ctx; ch.data.datasets.forEach((ds, di) => ds.p50 && ch.getDatasetMeta(di).data.forEach((b, i) => { const px = x.getPixelForValue(ds.p50[i]), h = b.height || 16; c.save(); c.fillStyle = '#F2EEE3'; c.fillRect(px - 1.5, b.y - h / 2 - 3, 3, h + 6); c.font = '600 11px "Azeret Mono","Rupee",monospace'; c.textAlign = 'center'; c.fillText(GC.fmt.inr(ds.p50[i]), px, b.y - h / 2 - 7); c.restore(); })); } };
    const POL = { no_action: 'No action', status_quo: 'No action', threshold_only: 'Threshold alerts', ai_alerts: 'AI warden', ai_warden_assisted: 'AI warden' };
    const pols = S.mc.policies, pc = (p) => (/no_action|status/.test(p) ? C().base : /threshold/.test(p) ? C().rule : C().ai);
    GC.lazyChart($('#c-pol'), (ctx) => new Chart(ctx, {
      type: 'bar',
      data: { labels: pols.map((p) => POL[p.policy] || p.policy), datasets: [{ label: 'P10–P90', data: pols.map((p) => [p.p10, p.p90]), p50: pols.map((p) => p.p50), backgroundColor: pols.map((p) => GC.alpha(pc(p.policy), 0.85)), borderRadius: 4, borderSkipped: false, maxBarThickness: 20 }] },
      options: { indexAxis: 'y', layout: { padding: { top: 16, right: 18 } }, scales: { x: { beginAtZero: true, ticks: { callback: (v) => '₹' + GC.fmt.num(v / 1000) + 'k', maxTicksLimit: 4 } }, y: { grid: { display: false }, ticks: { font: LBL, color: C().text } } },
        plugins: { tooltip: { callbacks: { label: (i) => ` P10 ${GC.fmt.inr(i.raw[0])} · P50 ${GC.fmt.inr(i.dataset.p50[i.dataIndex])} · P90 ${GC.fmt.inr(i.raw[1])}` } } } },
      plugins: [p50Tick],
    }));

    const rl = await GC.api.rl();
    const AG = { random: 'Rookie', greedy_threshold: 'Greedy rule', q_learning: 'Q-learning AI' };
    const ag = ['random', 'greedy_threshold', 'q_learning'].map((k) => rl.policies.find((p) => p.policy === k)).filter(Boolean);
    const col = (p) => (/random/.test(p.policy) ? C().base : /greedy/.test(p.policy) ? C().rule : C().ai);
    if (ag.length) GC.lazyChart($('#c-rl'), (ctx) => new Chart(ctx, {
      type: 'bar',
      data: { labels: ag.map((p) => AG[p.policy] || p.policy), datasets: [{ label: '₹ saved / night', data: ag.map((p) => p.inr), backgroundColor: ag.map(col), maxBarThickness: 40 }] },
      options: { layout: { padding: { top: 20 } }, scales: { y: { display: false, beginAtZero: true }, x: { grid: { display: false }, ticks: { font: LBL, color: C().mist } } }, plugins: { tooltip: { callbacks: { label: (i) => ' ' + GC.fmt.inr(i.parsed.y) } } } },
      plugins: [GC.barLabels((v) => GC.fmt.inr(v))],
    }));
    else $('#c-rl').closest('.slate').querySelector('.sub').textContent = 'Needs the held-out block in rl.json.';
  }

  async function modelCard() {
    const m = await GC.api.modelCard();
    const pass = m.per_zone.filter((z) => z.pass).length;
    $('#mc-sub').textContent = `Expected-use model: ${m.model}, trained on weeks ${(m.train_weeks || []).join('–')}, validated on weeks ${(m.valid_weeks || []).join('–')}. ${pass} of ${m.per_zone.length} zone and metric pairs meet ASHRAE Guideline 14 (CV(RMSE) ≤ 30%, |NMBE| ≤ 10%). Misses come from validation weeks that contain planted faults.`;
    const pct = (v) => (v == null ? '–' : (v * 100).toFixed(1) + '%');
    $('#g14').innerHTML = '<thead><tr><th>Zone</th><th>Metric</th><th class="num">CV(RMSE)</th><th class="num">NMBE</th><th>Guideline 14</th></tr></thead><tbody>' +
      m.per_zone.map((z) => `<tr><td>${GC.ZONES[z.zone_id]?.name || z.zone_id}</td><td style="color:var(--chalk-2)">${z.metric}</td><td class="num">${pct(z.cv_rmse)}</td><td class="num">${pct(z.nmbe)}</td><td>${z.pass ? '<span class="status good">✓ Pass</span>' : '<span class="status bad">✗ Miss</span>'}</td></tr>`).join('') + '</tbody>';
  }
})();
