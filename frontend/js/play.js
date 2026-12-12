/* play.js: game slot + live dashboard + dawn report.
   The game (frontend/game/index.html, wired by game/js/link.js) posts every backend message to this page:
     window.parent.postMessage({ source: "greencampus-game", msg }, "*")   msg.type ∈ ready | tick | alert | outcome | report
   The side panel, chart, alerts and dawn report are driven ONLY by those messages (the same session as the
   game). There is no local simulator: if the game iframe or the backend isn't running, the placeholder shows
   the empty state instead of a demo night. */
(function () {
  const GC = window.GC;
  const $ = (s, r = document) => r.querySelector(s);
  const C = () => GC.C;
  const READY_TIMEOUT_MS = 7000;
  const ICON = {
    ok: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    alert: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.8l6.6 11.7H1.4z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M8 6v3.6M8 11.6v.2" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    review: '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M8 4.6v4M8 11v.2" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
  };
  const ACTION_NAME = { switch_off: 'Switch off', set_timer: 'Set a timer', report_maintenance: 'Report for repair', leave_on: 'Leave on' };
  const RESULT = {
    fixed_right: ['Fixed, right call', 'good', 'ok'], correct_leave: ['Correctly left on', 'good', 'ok'], left_genuine: ['Correctly left on', 'good', 'ok'],
    partial_fix: ['Partly fixed', 'warn', 'review'], fixed_wrong: ['Wrong action', 'bad', 'alert'], false_alarm: ['Switched off something needed', 'bad', 'alert'],
    missed: ['Missed', 'bad', 'alert'],
  };

  const S = { mode: 'idle', zone: 'LAB', zones: {}, tonight: {}, feed: [], chart: null, hasGame: false };

  document.addEventListener('DOMContentLoaded', init);

  async function init() {
    GC.chartTheme();
    buildZoneButtons();
    makeChart();
    loadIdle();
    window.addEventListener('message', (e) => {
      const d = e.data;
      if (d && d.source === 'greencampus-game' && d.msg) handle(d.msg);
    });
    $('#fs').addEventListener('click', () => { const g = $('#gamebox'); (g.requestFullscreen || g.webkitRequestFullscreen || (() => {})).call(g); });
    $('#again').addEventListener('click', restart);
    $('#gamebox').addEventListener('click', focusGame);
    S.hasGame = await gameExists();
    await loadLevels();
    if (S.hasGame) {
      const f = $('#game');
      f.addEventListener('load', () => setTimeout(() => hidePlaceholder(), 400), { once: true });
      f.src = 'game/index.html' + location.search;
      setTimeout(() => { if (S.mode === 'idle') showEmptyGame(); }, READY_TIMEOUT_MS);
    } else {
      showEmptyGame();
    }
  }

  /* ---------------- night picker ---------------- */
  function currentNightParams() {
    const params = new URLSearchParams(location.search);
    const seed = params.get('seed');
    if (seed !== null && seed !== '' && Number.isFinite(Number(seed))) return { seed: Number(seed) };
    return { level: params.get('level') || params.get('level_id') || 'level1' };
  }
  async function loadLevels() {
    const lv = await GC.api.levels();
    S.levels = lv.items;
    const cur = currentNightParams();
    const box = $('#np-levels');
    box.innerHTML = S.levels.map((l) => `<button class="np-level" type="button" data-level="${l.level_id}" aria-pressed="${l.level_id === cur.level}"><b>Level ${l.n} · ${GC.esc(l.title)}</b>${l.faults != null ? `<span>${l.faults} fault${l.faults === 1 ? '' : 's'}</span>` : ''}</button>`).join('');
    box.addEventListener('click', (e) => {
      const b = e.target.closest('.np-level');
      if (!b) return;
      const l = S.levels.find((x) => x.level_id === b.dataset.level);
      if (!l) return;
      box.querySelectorAll('.np-level').forEach((x) => x.setAttribute('aria-pressed', x === b ? 'true' : 'false'));
      loadNight({ level: l.level_id }, l.title);
    });
    $('#np-random-btn').addEventListener('click', () => {
      const raw = parseInt($('#np-seed').value, 10);
      const seed = Number.isFinite(raw) ? raw : 42;
      box.querySelectorAll('.np-level').forEach((x) => x.setAttribute('aria-pressed', 'false'));
      loadNight({ seed }, `Random night · seed ${seed}`);
    });
    const label = cur.seed != null
      ? `Random night · seed ${cur.seed}`
      : (S.levels.find((l) => l.level_id === cur.level)?.title || cur.level);
    if (cur.seed != null) $('#np-seed').value = cur.seed;
    $('#night-title').textContent = 'Tonight · ' + label;
  }
  function loadNight(extra, label) {
    if (!S.hasGame) return;
    const params = new URLSearchParams(location.search);
    params.delete('level'); params.delete('level_id'); params.delete('seed');
    Object.entries(extra).forEach(([k, v]) => params.set(k, v));
    const qs = params.toString();
    S.mode = 'idle'; S.feed = []; S.tonight = {}; S.zones = {}; S.userPicked = false;
    $('#report').hidden = true;
    $('#live-dot').classList.remove('on');
    $('#mode-txt').textContent = 'Campus · latest night';
    $('#night-title').textContent = 'Tonight · ' + label;
    showPlaceholderAgain();
    renderFeed();
    drawTrend();
    const f = $('#game');
    f.src = 'game/index.html' + (qs ? '?' + qs : '');
    setTimeout(() => { if (S.mode === 'idle') showEmptyGame(); }, READY_TIMEOUT_MS);
    window.scrollTo({ top: 0, behavior: GC.reduced ? 'auto' : 'smooth' });
  }
  function showPlaceholderAgain() {
    const p = $('#placeholder');
    if (!p) return;
    p.hidden = false;
    p.style.display = '';
    p.style.opacity = '';
    $('#ph-title').textContent = 'Loading the night shift…';
    $('#ph-text').textContent = 'Connecting to the game.';
    $('#gamebox .fs').hidden = false;
  }

  async function gameExists() {
    if (location.protocol === 'file:') return false;
    try { const r = await fetch('game/index.html', { method: 'HEAD', cache: 'no-store' }); return r.ok; } catch (e) { return false; }
  }
  function showEmptyGame() {
    if (S.mode !== 'idle') return;
    $('#ph-title').textContent = 'No data';
    $('#ph-text').textContent = GC.NO_DATA;
    $('#gamebox .fs').hidden = true;
  }
  function hidePlaceholder() {
    const p = $('#placeholder');
    if (!p || p.hidden) return;
    const done = () => { p.hidden = true; p.style.display = 'none'; focusGame(); };
    if (window.gsap && !GC.reduced) gsap.to(p, { opacity: 0, duration: 0.6, onComplete: done });
    else done();
  }
  function focusGame() {
    const f = $('#game');
    if (!f) return;
    f.focus();
    try { f.contentWindow.focus(); } catch (e) {}
  }

  /* ---------------- zones ---------------- */
  function buildZoneButtons() {
    const box = $('#zones');
    box.innerHTML = GC.ZONE_ORDER.map((z) => `<button class="zone ok" data-z="${z}" aria-pressed="${z === S.zone}"><span><span class="zn">${GC.ZONES[z].name}</span><span class="zr" id="zr-${z}">–</span></span><span class="st" id="zs-${z}">${ICON.ok}<span>OK</span></span></button>`).join('');
    box.addEventListener('click', (e) => {
      const b = e.target.closest('.zone');
      if (!b) return;
      S.zone = b.dataset.z;
      box.querySelectorAll('.zone').forEach((x) => x.setAttribute('aria-pressed', x === b));
      drawTrend();
    });
  }
  function setZone(z, { status, text }) {
    const b = document.querySelector(`.zone[data-z="${z}"]`);
    if (!b) return;
    if (status) {
      b.classList.remove('ok', 'alert', 'review');
      b.classList.add(status);
      $('#zs-' + z).innerHTML = ICON[status] + `<span>${status === 'ok' ? 'OK' : status === 'alert' ? 'Alert' : 'Check'}</span>`;
    }
    if (text != null) $('#zr-' + z).textContent = text;
  }
  const flash = (z) => { const b = document.querySelector(`.zone[data-z="${z}"]`); if (b) { b.classList.remove('flash'); void b.offsetWidth; b.classList.add('flash'); } };

  /* ---------------- idle: campus dashboard from the REST API ---------------- */
  async function loadIdle() {
    const [s, an] = await Promise.all([GC.api.summary(), GC.api.anomalies()]);
    if (S.mode !== 'idle') return;
    $('#d-src').innerHTML = GC.srcChip(s);
    if (s._source === 'none' && an._source === 'none') {
      renderFeed(true);
      drawTrend();
      return;
    }
    $('#h-clock').textContent = (s.as_of || '').slice(11, 16) || '–';
    $('#h-waste').textContent = GC.fmt.inr(s.kpis.inr_wasted_today);
    $('#h-saved').textContent = GC.fmt.inr(s.kpis.inr_saved);
    s.zones.forEach((z) => setZone(z.zone_id, { status: z.status === 'alert' ? 'alert' : z.status === 'review' ? 'review' : 'ok', text: z.ratio != null ? `×${GC.fmt.num(z.ratio, 1)} of expected` : '' }));
    const PRICE = { energy: 7.3, water: 0.05 };
    const cost = (a) => (a.excess || 0) * (a.unit === 'L' ? PRICE.water : PRICE.energy);
    S.feed = an.items.slice().sort((a, b) => cost(b) - cost(a)).slice(0, 6).map((a) => ({
      cls: a.confidence === 'high' ? 'alert' : 'review', t: (a.start || '').slice(5, 10).replace('-', '/'),
      title: `${GC.ZONES[a.zone_id]?.name || a.zone_id} · ${GC.LABELS[a.label]?.name || a.label}`,
      text: `${a.explanation || ''} ≈ ${GC.fmt.inr(cost(a))} lost.`,
    }));
    renderFeed();
    drawTrend();
  }

  /* ---------------- chart ---------------- */
  function makeChart() {
    const ctx = $('#trend').getContext('2d');
    S.chart = new Chart(ctx, {
      type: 'line',
      data: { labels: [], datasets: [
        { label: 'Normal range low', data: [], borderWidth: 0, pointRadius: 0, fill: false },
        { label: 'Normal range', data: [], borderWidth: 0, pointRadius: 0, backgroundColor: C().band, fill: '-1' },
        { label: 'Expected', data: [], borderColor: C().mist, borderDash: [5, 4], borderWidth: 1.5, pointRadius: 0 },
        { label: 'Actual', data: [], borderColor: C().ai, pointRadius: [], pointBackgroundColor: C().base, pointBorderColor: C().surface, pointBorderWidth: 2 },
      ] },
      options: {
        interaction: { mode: 'index', intersect: false },
        animation: { duration: GC.reduced ? 0 : 500 },
        scales: { x: { ticks: { maxTicksLimit: 5, maxRotation: 0 }, grid: { display: false } }, y: { beginAtZero: true, ticks: { maxTicksLimit: 4 } } },
        plugins: { tooltip: { filter: (i) => i.datasetIndex >= 2, callbacks: { label: (i) => ` ${i.dataset.label}: ${GC.fmt.num(i.parsed.y, i.parsed.y < 10 ? 2 : 0)}` } } },
      },
    });
  }
  async function drawTrend() {
    const z = S.zone, meta = GC.ZONES[z], unit = meta.metric === 'water' ? 'L' : 'kWh';
    $('#t-title').textContent = meta.name;
    const ch = S.chart;
    if (S.mode !== 'idle') {
      const ser = S.tonight[z] || [];
      $('#t-sub').textContent = `${unit} per 15 min · tonight`;
      ch.data.labels = ser.map((p) => p.clock);
      ch.data.datasets[0].data = ser.map((p) => p.expected * 0.8);
      ch.data.datasets[1].data = ser.map((p) => p.expected * 1.2 + (unit === 'L' ? 2 : 0.02));
      ch.data.datasets[2].data = ser.map((p) => p.expected);
      ch.data.datasets[3].data = ser.map((p) => p.actual);
      ch.data.datasets[3].pointRadius = ser.map((p) => (p.flag ? 4 : 0));
      ch.update();
      return;
    }
    const r = await GC.api.readings(z, meta.metric);
    if (S.mode !== 'idle' || S.zone !== z) return;
    const pts = r.points.slice(-192);
    $('#t-sub').textContent = pts.length ? `${unit} per 15 min · last 2 days` : (r._source === 'none' ? GC.NO_DATA : `${unit} per 15 min`);
    ch.data.labels = pts.map((p) => (p.ts || '').slice(5, 16).replace('T', ' '));
    ch.data.datasets[0].data = pts.map((p) => p.lo);
    ch.data.datasets[1].data = pts.map((p) => p.hi);
    ch.data.datasets[2].data = pts.map((p) => p.expected);
    ch.data.datasets[3].data = pts.map((p) => p.actual);
    ch.data.datasets[3].pointRadius = pts.map((p) => (p.flag ? 3.5 : 0));
    ch.update();
  }

  /* ---------------- feed ---------------- */
  function renderFeed(empty) {
    const ul = $('#feed');
    if (empty) { ul.innerHTML = `<li class="empty">${GC.esc(GC.NO_DATA)}</li>`; return; }
    if (!S.feed.length) { ul.innerHTML = '<li class="empty">All quiet. Alerts appear here the moment a room goes out of line.</li>'; return; }
    ul.innerHTML = S.feed.map((f, i) => `<li class="${f.cls}"><span class="t">${GC.esc(f.t)}</span><div><b>${GC.esc(f.title)}</b><span>${GC.esc(f.text)}</span>${f.actions ? `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">${f.actions.map((a) => `<button class="btn sm ${a === 'leave_on' ? 'btn-line' : 'btn-chalk'}" data-i="${i}" data-a="${a}">${ACTION_NAME[a]}</button>`).join('')}</div>` : ''}</div></li>`).join('');
  }
  const pushFeed = (f) => { S.feed.unshift(f); S.feed = S.feed.slice(0, 14); renderFeed(); };

  /* ---------------- message handling (game) ---------------- */
  function goLive() {
    if (S.mode === 'idle') {
      S.mode = 'live';
      S.feed = [];
      S.tonight = {};
      renderFeed();
      $('#live-dot').classList.add('on');
      $('#d-src').innerHTML = '<span class="chip">Live night</span>';
    }
    $('#mode-txt').textContent = 'Live · night in progress';
  }
  function handle(m) {
    switch (m.type) {
      case 'ready': goLive(); hidePlaceholder(); break;
      case 'tick': onTick(m); break;
      case 'alert': onAlert(m); break;
      case 'outcome': onOutcome(m); break;
      case 'report': onReport(m); break;
    }
  }
  function onTick(m) {
    goLive();
    $('#h-clock').textContent = m.clock || '–';
    if (m.score) {
      $('#h-waste').textContent = GC.fmt.inr(m.score.inr_wasted);
      $('#h-saved').textContent = GC.fmt.inr(m.score.inr_saved);
    }
    (m.zones || []).forEach((z) => {
      const water = z.water_l != null && (GC.ZONES[z.zone_id]?.metric === 'water' || z.energy_kwh == null);
      const actual = water ? z.water_l : z.energy_kwh, expected = water ? z.expected_l : z.expected_kwh;
      if (actual == null) return;
      (S.tonight[z.zone_id] = S.tonight[z.zone_id] || []).push({ clock: m.clock, actual, expected: expected || 0, flag: !!z.alert_id });
      const u = water ? 'L' : 'kWh';
      setZone(z.zone_id, { status: z.alert_id ? (S.zones[z.zone_id] === 'review' ? 'review' : 'alert') : 'ok', text: `${GC.fmt.num(actual, water ? 0 : 2)} ${u} · exp ${GC.fmt.num(expected, water ? 0 : 2)}` });
    });
    drawTrend();
  }
  function onAlert(m) {
    goLive();
    const st = m.confidence === 'high' ? 'alert' : 'review';
    S.zones[m.zone_id] = st;
    setZone(m.zone_id, { status: st });
    flash(m.zone_id);
    pushFeed({ cls: st, t: m.clock || '', title: `${GC.ZONES[m.zone_id]?.name || m.zone_id} · ${GC.LABELS[m.label]?.name || m.label || 'Alert'}`, text: m.message || '', event: m.event_id || m.alert_id, actions: m.actions });
    if (S.zone !== m.zone_id && !S.userPicked) { S.zone = m.zone_id; document.querySelectorAll('.zone').forEach((x) => x.setAttribute('aria-pressed', x.dataset.z === S.zone)); drawTrend(); }
  }
  function onOutcome(m) {
    const r = RESULT[m.result] || [m.result || 'Action taken', 'warn', 'review'];
    const z = m.zone_id || (m.device_id || '').split('-')[0];
    if (/fixed|partial/.test(m.result || '')) { S.zones[z] = 'ok'; setZone(z, { status: 'ok' }); }
    S.feed.forEach((f) => { if (f.event && f.event === m.event_id) f.actions = null; });
    pushFeed({ cls: r[1] === 'good' ? 'good' : r[1] === 'bad' ? 'alert' : 'review', t: m.clock || '', title: `${GC.ZONES[z]?.name || z} · ${r[0]}`, text: `${ACTION_NAME[m.action] || m.action || ''}${m.device_id ? ' · ' + m.device_id : ''}${m.points != null ? ` · ${m.points > 0 ? '+' : ''}${m.points} pts` : ''}` });
  }

  /* ---------------- dawn report ---------------- */
  async function onReport(m) {
    $('#live-dot').classList.remove('on');
    $('#mode-txt').textContent = 'Night over · 06:00';
    S.feed.forEach((f) => (f.actions = null));
    renderFeed();
    const t = m.totals || {}, base = m.baseline_if_nobody || {};
    $('#r-lede').textContent = base.inr_wasted != null
      ? `With nobody on duty this night would have wasted ${GC.fmt.inr(base.inr_wasted)}. You kept it to ${GC.fmt.inr(t.inr_wasted)}.`
      : `You saved ${GC.fmt.inr(t.inr_saved)} before sunrise.`;
    const tiles = [
      ['Points', `${GC.fmt.num(t.points, 1)}<small style="font-size:.5em;color:var(--chalk-3)"> / ${GC.fmt.num(t.max_points, 1)}</small>`, ''],
      ['Saved tonight', GC.fmt.inr(t.inr_saved), 'saved'],
      ['Still wasted', GC.fmt.inr(t.inr_wasted), 'waste'],
      ['Energy saved', `${GC.fmt.num(t.kwh_saved, 1)} kWh`, ''],
      [t.l_saved ? 'Water saved' : 'CO₂ avoided', t.l_saved ? `${GC.fmt.num(t.l_saved)} L` : `${GC.fmt.num(t.co2_kg_saved, 1)} kg`, ''],
    ];
    $('#r-tiles').innerHTML = tiles.map(([k, v, c]) => `<div><span class="k">${k}</span><span class="v ${c}">${v}</span></div>`).join('');
    const items = m.items || [];
    // a trap is a genuine (non-fault) event the right call was to leave alone: correct_leave/
    // left_genuine (left on, correctly) or false_alarm (left on, but switched off anyway).
    // everything else is a real fault (fixed_right/partial_fix/fixed_wrong/missed).
    const TRAP = new Set(['correct_leave', 'left_genuine', 'false_alarm']);
    const traps = items.filter((it) => TRAP.has(it.result));
    const faults = items.filter((it) => !TRAP.has(it.result));
    const fixed = faults.filter((it) => it.result === 'fixed_right').length;
    const leftOn = traps.filter((it) => it.result === 'correct_leave' || it.result === 'left_genuine').length;
    $('#r-faults').textContent = `This night had ${faults.length} fault${faults.length === 1 ? '' : 's'} and ${traps.length} trap${traps.length === 1 ? '' : 's'}. You fixed ${fixed} of ${faults.length} and left ${leftOn} of ${traps.length} on correctly.`;
    $('#r-items').innerHTML = (m.items || []).map((it) => {
      const r = RESULT[it.result] || [it.result, 'warn', 'review'];
      return `<li><span class="status ${r[1]}">${ICON[r[2]]}</span><div><b>${GC.esc(GC.ZONES[it.zone_id]?.name || it.zone_id)}</b><small>${GC.esc(r[0])}${it.label ? ' · ' + GC.esc(GC.LABELS[it.label]?.name || it.label) : ''}</small></div><span class="pts">${it.points > 0 ? '+' : ''}${GC.fmt.num(it.points, 1)}</span></li>`;
    }).join('') || '<li><div><b>No events tonight</b></div></li>';
    const sec = $('#report');
    sec.hidden = false;
    // comparison: you vs rookie vs AI warden, from the backend's own comparison endpoint
    const cmp = await GC.api.comparison(m.night_id || 'seed42');
    const row = (re) => cmp.rows.find((r) => re.test(r.who || ''));
    const rookie = row(/rookie|random/), ai = row(/ai|ghost|q_learn/);
    if (cmp._source === 'none' || !cmp.rows.length) {
      $('#r-cmp').closest('.slate').querySelector('.chartbox').outerHTML = GC.emptyState();
    } else {
      const names = ['Rookie', 'You', 'AI warden'];
      const vals = [rookie?.inr_saved ?? null, t.inr_saved ?? null, ai?.inr_saved ?? null];
      const srcs = [rookie?.source || null, 'recorded', ai?.source || null];
      const labels = names.map((n, i) => (srcs[i] ? `${n} (${srcs[i]})` : n));
      if (S.cmp) S.cmp.destroy();
      S.cmp = new Chart($('#r-cmp').getContext('2d'), {
        type: 'bar',
        data: { labels, datasets: [{ label: '₹ saved', data: vals, backgroundColor: [C().base, C().rule, C().ai], maxBarThickness: 70 }] },
        options: { layout: { padding: { top: 24 } }, scales: { y: { beginAtZero: true, ticks: { callback: (v) => '₹' + GC.fmt.num(v) } }, x: { grid: { display: false }, ticks: { font: { family: '"Hanken Grotesk",sans-serif', size: 14 }, color: C().text } } },
          plugins: { tooltip: { callbacks: { label: (i) => ` ${GC.fmt.inr(i.parsed.y)}${srcs[i.dataIndex] ? ' · ' + srcs[i.dataIndex] : ''}` } } } },
        plugins: [GC.barLabels((v) => GC.fmt.inr(v))],
      });
    }
    setTimeout(() => sec.scrollIntoView({ behavior: GC.reduced ? 'auto' : 'smooth', block: 'start' }), 300);
    if (window.gsap && !GC.reduced) gsap.from('#report .tiles > div', { opacity: 0, y: 24, duration: 0.8, stagger: 0.08, ease: 'power3.out', delay: 0.5 });
  }

  function restart() {
    $('#report').hidden = true;
    S.mode = 'idle'; S.feed = []; S.tonight = {}; S.zones = {}; S.userPicked = false;
    window.scrollTo({ top: 0, behavior: GC.reduced ? 'auto' : 'smooth' });
    if (S.hasGame) { const f = $('#game'); f.src = f.src; } else { showEmptyGame(); }
  }

  // remember when the user picks a zone by hand, so alerts don't yank the chart away
  document.addEventListener('click', (e) => { if (e.target.closest('.zone')) S.userPicked = true; });
})();
