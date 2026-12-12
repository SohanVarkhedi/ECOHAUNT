/* data.js: the website's data layer.
   Every getter calls the real backend (through js/net.js when it is loaded, else plain fetch on the same origin)
   and normalises the response into ONE shape the pages draw from. There is no demo/fallback data: if the backend
   is unreachable or an endpoint errors, the getter returns an empty, zero/[]-valued skeleton tagged
   `_source: "none"`. Pages check `_source` and show "No data, start the backend with run_demo.bat" instead of
   drawing. A live response with zero matching rows is still `_source: "live"` (genuinely empty, not missing).

   INTEGRATION: if a live endpoint's shape differs from what a normaliser expects, fix the normaliser here
   (the pages only ever see the normalised shape). See INTEGRATION.md and contracts/CONTRACTS.md. */
(function () {
  const GC = (window.GC = window.GC || {});
  const OFFLINE = location.protocol === 'file:';
  GC.NO_DATA = 'No data, start the backend with run_demo.bat.';

  async function raw(path) {
    if (OFFLINE) throw new Error('offline');
    if (window.Net && Net.get) return Net.get(path);
    const r = await fetch(path, { headers: { Accept: 'application/json' } });
    if (!r.ok) throw new Error(path + ' ' + r.status);
    return r.json();
  }
  async function load(path, norm, empty) {
    try {
      const out = norm(await raw(path));
      out._source = 'live';
      return out;
    } catch (e) {
      const d = typeof empty === 'function' ? empty() : JSON.parse(JSON.stringify(empty));
      d._source = 'none';
      return d;
    }
  }
  const num = (v, d = null) => (v == null || v === '' || isNaN(+v) ? d : +v);
  const pick = (o, ...keys) => { for (const k of keys) if (o && o[k] != null) return o[k]; return null; };
  const arr = (v) => (Array.isArray(v) ? v : v && typeof v === 'object' ? Object.values(v) : []);

  /* ---------- reference data (zone names, map layout, scenario vocabulary; from contracts/CONTRACTS.md, not live data) ---------- */
  GC.ZONES = {
    C1A: { name: 'Classroom 1A', metric: 'energy' },
    C1B: { name: 'Classroom 1B', metric: 'energy' },
    LAB: { name: 'Computer lab', metric: 'energy' },
    STAFF: { name: 'Staffroom', metric: 'energy' },
    WASH: { name: 'Washrooms', metric: 'water' },
    AUDI: { name: 'Auditorium', metric: 'energy' },
    PUMP: { name: 'Pump room', metric: 'water' },
  };
  GC.ZONE_ORDER = ['C1A', 'C1B', 'LAB', 'STAFF', 'WASH', 'AUDI', 'PUMP'];
  /* room centres on the campus map image (1280x720), in % */
  GC.MAP_POS = {
    C1A: [17.5, 26], C1B: [17.5, 44], LAB: [18, 69], WASH: [42.5, 17], PUMP: [61.5, 16],
    AUDI: [85, 40], STAFF: [83, 74], CABIN: [32, 83], COURTYARD: [50, 47],
  };
  GC.LABELS = {
    phantom_load: { name: 'Phantom load', blurb: 'Standby power with nobody in the room: PCs, monitors, chargers.' },
    empty_but_powered: { name: 'Empty but powered', blurb: 'Lights, fans or ACs running at near-full load in an empty room.' },
    night_leak: { name: 'Night leak', blurb: 'Water flowing at night when no one is using it, like a running cistern.' },
    overflow: { name: 'Overflow', blurb: 'The pump keeps filling a tank that is already full.' },
    drift: { name: 'Drift', blurb: 'Use creeping up slowly over days, like an AC losing efficiency.' },
    unusual: { name: 'Unusual', blurb: 'Out of pattern, needs a human look.' },
    genuine: { name: 'Genuine', blurb: 'High use that is expected: a booked event, the server, the fridge.' },
  };
  const unit = (m) => (m === 'water' ? 'L' : 'kWh');

  /* ---------- getters ---------- */
  GC.api = {
    summary: () => load('/api/summary', (d) => {
      const k = d.kpis || d;
      return {
        as_of: d.as_of || null,
        kpis: { inr_wasted_today: num(k.inr_wasted_today), kwh_today: num(k.kwh_today), l_today: num(k.l_today), open_alerts: num(k.open_alerts), inr_saved: num(pick(k, 'inr_saved_by_wardens', 'inr_saved')) },
        zones: arr(d.zones).map((z) => ({ zone_id: z.zone_id, status: z.status || 'normal', ratio: num(z.ratio, 1) })),
        priority: arr(d.priority).map((p) => ({ zone_id: p.zone_id, inr_per_day: num(p.inr_per_day), confidence: p.confidence })),
      };
    }, { as_of: null, kpis: { inr_wasted_today: null, kwh_today: null, l_today: null, open_alerts: null, inr_saved: null }, zones: [], priority: [] }),

    readings: (zone, metric) => {
      metric = metric || GC.ZONES[zone]?.metric || 'energy';
      return load(`/api/readings?zone_id=${zone}&metric=${metric}`, (d) => {
        const rows = arr(d.points || d.readings || d.rows || d);
        const pts = rows.slice(-288).map((p) => {
          const exp = num(pick(p, 'expected', 'expected_kwh', 'expected_l'), 0);
          return {
            ts: p.ts, actual: num(pick(p, 'actual', 'value', 'energy_kwh', 'water_l'), 0), expected: exp,
            lo: num(pick(p, 'p10', 'lo'), exp * 0.8), hi: num(pick(p, 'p90', 'hi'), exp * 1.2),
            flag: !!(p.flag || p.anomaly_id), label: p.label || null,
          };
        });
        return { zone_id: zone, metric, unit: unit(metric), points: pts };
      }, { zone_id: zone, metric, unit: unit(metric), points: [] });
    },

    anomalies: () => load('/api/anomalies', (d) => {
      const rows = arr(d.anomalies || d);
      return {
        items: rows.map((a) => ({
          id: a.anomaly_id || a.id, zone_id: a.zone_id, metric: a.metric, label: a.label, confidence: a.confidence,
          start: a.start || a.ts, end: a.end || a.ts, excess: num(pick(a, 'excess', 'excess_total')), unit: unit(a.metric),
          robust_z: num(pick(a, 'robust_z_max', 'robust_z')), explanation: a.explanation || '',
          actual_total: num(pick(a, 'actual_total', 'actual')), expected_total: num(pick(a, 'expected_total', 'expected')),
          n_intervals: num(a.n_intervals),
        })),
      };
    }, { items: [] }),

    recommendations: () => load('/api/recommendations', (d) => ({
      items: arr(d.recommendations || d).map((r) => ({
        id: r.rec_id, anomaly_id: r.anomaly_id || null, zone_id: r.zone_id, label: r.label, title: r.title, detail: r.detail,
        measured_inr: num(r.observed_excess?.inr), est: r.estimated_annual?.inr || null,
      })),
    }), { items: [] }),

    levels: () => load('/api/levels', (d) => ({
      items: arr(d.levels || d).map((l) => ({
        level_id: l.level_id, n: num(l.n), title: l.title || l.level_id, blurb: l.blurb || '', minutes: num(l.minutes),
        faults: num(pick(l, 'n_faults', 'fault_count', 'faults', 'events_count')),
      })),
    }), { items: [] }),

    assumptions: () => load('/api/assumptions', (d) => ({
      items: arr(d.assumptions || d).map((a) => ({ key: a.key, label: a.label || a.key, value: a.value ?? (a.low != null ? `${a.low}–${a.high}` : ''), unit: a.unit || '', basis: a.basis || a.source || '' })),
    }), { items: [] }),

    scorecard: () => load('/api/analytics/scorecard', (d) => {
      const sc = arr(d.scenarios).map((s) => ({ scenario: s.scenario || s.label, precision: num(s.precision), recall: num(s.recall), delay: num(pick(s, 'median_delay_steps', 'intervals_to_first_flag')), iforest: num(pick(s, 'iforest_hit_rate', 'iforest_rate')) }));
      let ab = d.ablation;
      if (ab && !Array.isArray(ab)) ab = Object.entries(ab).map(([k, v]) => ({ variant: k, ...v }));
      ab = arr(ab).map((v) => {
        let recall = v.recall;
        if (!recall && Array.isArray(v.scenarios)) recall = Object.fromEntries(v.scenarios.map((s) => [s.scenario || s.label, num(s.recall)]));
        if (!recall) recall = Object.fromEntries(Object.entries(v).filter(([k, x]) => GC.LABELS[k] && typeof x === 'number'));
        return { variant: v.variant || v.name, recall, false_alarms: num(pick(v, 'false_alarms', 'false_alarm_count')) };
      });
      const dt = d.drift_trace;
      const driftTrace = dt ? {
        zone_id: dt.zone_id, metric: dt.metric, k: num(dt.k), h: num(dt.h),
        days: arr(dt.days).map((x) => ({ date: x.date, z: num(x.daily_residual_z), s: num(x.S), alarm: !!x.alarm })),
      } : null;
      return {
        scenarios: sc, ablation: ab, false_alarms_per_week: num(d.false_alarms_per_week),
        confirmed_high: num(pick(d, 'confirmed_high', 'genuine_high_count')), confirmed_total: num(pick(d, 'confirmed_total')),
        genuine_high: num(d.genuine_high), genuine_total: num(d.genuine_total),
        drift_trace: driftTrace,
      };
    }, { scenarios: [], ablation: [], false_alarms_per_week: null, confirmed_high: null, confirmed_total: null, genuine_high: null, genuine_total: null, drift_trace: null }),

    montecarlo: () => load('/api/analytics/montecarlo', (d) => {
      const pol = arr(d.policies).map((p) => {
        const q = p.inr || p.inr_waste || p;
        return { policy: p.policy || p.name, p10: num(q.p10), p50: num(q.p50), p90: num(q.p90), hist: arr(p.hist || p.histogram) };
      });
      const top = arr(d.top_incidents).map((t) => ({
        id: t.anomaly_id || t.id, zone_id: t.zone_id, label: t.label, start: t.start, excess: num(t.excess), unit: unit(t.metric),
        measured_inr: num(t.measured_inr), est_inr: t.estimated_annual_inr || t.inr || null, est_qty: t.estimated_annual_l || t.estimated_annual_kwh || null,
      }));
      return { runs: num(d.runs), policies: pol, top, p_ai_beats: num(pick(d, 'p_ai_beats_status_quo', 'p_ai_beats')) };
    }, { runs: null, policies: [], top: [], p_ai_beats: null }),

    rl: () => load('/api/analytics/rl', (d) => {
      const curve = arr(d.learning_curve || d.curve).map((p) => ({ episode: num(p.episode), avg_reward: num(pick(p, 'avg_reward', 'reward', 'rolling_mean')) }));
      let pols = d.policies || d.evaluation || d.comparison || d.held_out || d.baselines;
      if (pols && !Array.isArray(pols)) pols = Object.entries(pols).map(([k, v]) => ({ policy: k, ...v }));
      pols = arr(pols).map((p) => ({ policy: p.policy || p.name, reward: num(pick(p, 'avg_reward', 'reward')), inr: num(pick(p, 'avg_inr_saved', 'inr_saved')), points: num(pick(p, 'avg_points', 'points')) }));
      return { algorithm: d.algorithm || null, episodes: num(pick(d, 'episodes', 'episodes_trained')), converged: d.converged ?? null, curve, policies: pols };
    }, { algorithm: null, episodes: null, converged: null, curve: [], policies: [] }),

    ghost: (night = 'seed42') => load('/api/ghost/' + night, (d) => ({
      night_id: d.night_id || night,
      path: arr(d.path).map((p) => ({ step: num(p.step), zone_id: p.zone_id })),
      actions: arr(d.actions).map((a) => ({ step: num(a.step), device_id: a.device_id, action: a.action })),
      score: { points: num(d.score?.points), inr_saved: num(d.score?.inr_saved) },
    }), { night_id: night, path: [], actions: [], score: { points: null, inr_saved: null } }),

    comparison: (night = 'seed42') => load('/api/results/comparison?night_id=' + night, (d) => {
      // v1.6: {night_id, title, entries:[{key, label, source, inr_wasted, kwh_wasted, l_wasted, inr_saved, points}]}
      // key is one of nobody/rookie/greedy/assisted/ai_warden; source is "computed" or "recorded".
      let rows = d.entries || d.runs || d.players || d.bars || d.comparison;
      if (!rows) rows = Object.entries(d).filter(([, v]) => v && typeof v === 'object' && ('inr_saved' in v || 'points' in v)).map(([k, v]) => ({ who: k, ...v }));
      rows = arr(rows).map((r) => ({
        who: r.key || r.who || r.mode || r.name, label: r.label || null, source: r.source || null,
        points: num(r.points), inr_saved: num(r.inr_saved),
        inr_wasted: num(r.inr_wasted), kwh_wasted: num(r.kwh_wasted), l_wasted: num(r.l_wasted),
      }));
      return { night_id: d.night_id || night, title: d.title || null, rows };
    }, { night_id: night, title: null, rows: [] }),

    forecast: (zone, metric) => load('/api/forecast' + (zone ? `?zone_id=${zone}&metric=${metric || GC.ZONES[zone]?.metric || 'energy'}` : ''), (d) => ({
      as_of: d.as_of || null, horizon: num(d.horizon_hours, 24), basis: d.basis || '',
      series: arr(d.zones).map((z) => ({ zone_id: z.zone_id, metric: z.metric, unit: z.unit || unit(z.metric), points: arr(z.points).map((p) => ({ ts: p.ts, expected: num(p.expected), p10: num(p.p10), p90: num(p.p90) })), total: z.total || null })),
    }), { as_of: null, horizon: 24, basis: '', series: [] }),

    modelCard: () => load('/api/model-card', (d) => ({
      version: d.version, trained_at: d.trained_at, train_weeks: d.train_weeks, valid_weeks: d.valid_weeks,
      model: d.baseline?.model || null, features: d.baseline?.features || [],
      per_zone: arr(d.baseline?.per_zone).map((z) => ({ zone_id: z.zone_id, metric: z.metric, cv_rmse: num(z.cv_rmse), nmbe: num(z.nmbe), r2: num(z.r2), pass: !!z.passes_g14 })),
      z_threshold: num(d.robust_z?.threshold), labels: d.labels || d.definitions || null,
      cusum: d.cusum || null, iforest: d.iforest || null,
    }), { version: null, trained_at: null, train_weeks: null, valid_weeks: null, model: null, features: [], per_zone: [], z_threshold: null, labels: null, cusum: null, iforest: null }),
  };

  /* convenience: small badge describing where a panel's numbers come from */
  GC.srcChip = (d) => (d && d._source === 'live' ? '<span class="chip" title="Served by the local backend">Live data</span>' : '<span class="chip demo" title="Backend not reachable">No data</span>');
  /* a clear empty-state block for a panel whose data is {_source:"none"} */
  GC.emptyState = (msg) => `<p class="empty-state">${GC.esc(msg || GC.NO_DATA)}</p>`;
})();
