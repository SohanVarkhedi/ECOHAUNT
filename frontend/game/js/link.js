/* link.js: connects Aditya's GameAPI (hooks.js) to Siddharth's backend via Net.startSession
   and forwards every session WS event to window.parent when embedded in an iframe. */
(function () {
  'use strict';

  const params = new URLSearchParams(window.location.search);
  if (params.get('demo') === '1') {
    return;
  }

  const GameAPI = window.GameAPI;
  const Net = window.Net;
  if (!GameAPI || !Net) {
    console.error('[link.js] Missing window.GameAPI or window.Net');
    return;
  }

  let session = null;
  const alertSeverity = {};

  function forward(msg) {
    if (window.parent !== window) {
      window.parent.postMessage({ source: 'greencampus-game', msg }, '*');
    }
  }

  function formatReport(msg) {
    const t = msg.totals || {};
    const base = msg.baseline_if_nobody || {};
    const pts = t.points != null ? Number(t.points).toFixed(1) : '0.0';
    const maxPts = t.max_points != null ? Number(t.max_points).toFixed(1) : '?';
    const savedInr = t.inr_saved != null ? Math.round(Number(t.inr_saved)) : 0;
    const wastedInr = t.inr_wasted != null ? Math.round(Number(t.inr_wasted)) : 0;
    const baseInr = base.inr_wasted != null ? Math.round(Number(base.inr_wasted)) : null;
    const kwh = t.kwh_saved != null ? Number(t.kwh_saved).toFixed(1) : '0.0';
    const litres = t.l_saved != null ? Math.round(Number(t.l_saved)) : 0;
    const co2 = t.co2_kg_saved != null ? Number(t.co2_kg_saved).toFixed(1) : '0.0';

    const lines = [
      `END-OF-NIGHT REPORT (06:00) - ${msg.night_id || 'shift'}`,
      '----------------------------------------',
      `Score  : ${pts} / ${maxPts} pts`,
      `Saved  : ₹${savedInr} (${kwh} kWh, ${litres} L, ${co2} kg CO2)`,
      `Wasted : ₹${wastedInr}` + (baseInr !== null ? ` (vs ₹${baseInr} with nobody on duty)` : ''),
    ];

    if (Array.isArray(msg.items) && msg.items.length > 0) {
      lines.push('', 'Events:');
      for (const it of msg.items) {
        const res = String(it.result || '').replace(/_/g, ' ');
        const ip = it.points != null ? Number(it.points).toFixed(1) : '0.0';
        lines.push(`- ${it.event_id || '?'} (${it.zone_id || '?'}): ${res} (+${ip} pts)`);
      }
    }
    return lines.join('\n');
  }

  GameAPI.onPlayerAction(({ deviceId, action }) => {
    if (session && deviceId && action) {
      session.act(deviceId, action);
    }
  });

  async function boot() {
    const seedParam = params.get('seed');
    const levelParam = params.get('level') || params.get('level_id');
    const mode = params.get('mode') || 'assisted';
    const player = params.get('player') || 'Warden';

    const opts = { mode, player };
    if (seedParam !== null && seedParam !== '' && Number.isFinite(Number(seedParam))) {
      opts.seed = Number(seedParam);
    } else {
      opts.level_id = levelParam || 'level1';
    }

    try {
      session = await Net.startSession(opts);
    } catch (err) {
      console.error('[link.js] Failed to start session:', err);
      GameAPI.showMessage('Could not connect to backend session.');
      return;
    }

    session.on('tick', (msg) => {
      forward(msg);
      const sc = msg.score || {};
      GameAPI.setHUD({
        time: msg.clock,
        inrWasted: sc.inr_wasted,
        score: sc.points,
      });
      if (Array.isArray(msg.zones)) {
        for (const z of msg.zones) {
          if (!z || !z.zone_id) continue;
          if (z.alert_id) {
            GameAPI.setRoomAlert(z.zone_id, alertSeverity[z.zone_id] || 'critical');
          } else {
            delete alertSeverity[z.zone_id];
            GameAPI.setRoomAlert(z.zone_id, 'none');
          }
        }
      }
      if (Array.isArray(msg.devices)) {
        for (const d of msg.devices) {
          if (d && d.device_id) {
            GameAPI.setDeviceState(d.device_id, Boolean(d.on));
          }
        }
      }
    });

    session.on('alert', (msg) => {
      forward(msg);
      const level = msg.confidence === 'high' ? 'critical' : 'warning';
      if (msg.zone_id) {
        alertSeverity[msg.zone_id] = level;
        GameAPI.setRoomAlert(msg.zone_id, level);
      }
      if (msg.message) {
        GameAPI.showMessage(msg.message);
      }
    });

    session.on('outcome', (msg) => {
      forward(msg);
      const resLabel = msg.result ? `[${String(msg.result).replace(/_/g, ' ')}] ` : '';
      const text = msg.message ? resLabel + msg.message : `${resLabel}${msg.action || ''} on ${msg.device_id || ''}`;
      GameAPI.showMessage(text);
      if (msg.result === 'fixed_right' || msg.result === 'partial_fix') {
        if (msg.zone_id) {
          delete alertSeverity[msg.zone_id];
          GameAPI.setRoomAlert(msg.zone_id, 'none');
        }
        if (msg.action === 'switch_off' && msg.device_id) {
          GameAPI.setDeviceState(msg.device_id, false);
        }
      }
    });

    session.on('report', (msg) => {
      forward(msg);
      GameAPI.showReport({ summary: formatReport(msg) });
    });

    const speedParam = params.get('speed');
    if (speedParam !== null && speedParam !== '' && Number.isFinite(Number(speedParam)) && Number(speedParam) > 0) {
      session.speed(Number(speedParam));
    }

    forward({ type: 'ready' });
  }

  if (document.readyState === 'loading') {
    window.addEventListener('DOMContentLoaded', boot, { once: true });
  } else {
    boot();
  }
})();
