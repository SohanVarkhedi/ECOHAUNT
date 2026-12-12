(function () {
  'use strict';

  const IS_DEMO = new URLSearchParams(window.location.search).get('demo') === '1';
  const inrFmt = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
  const actionCallbacks = [];
  const state = {
    engine: null,
    roomAlerts: {},
    hud: { time: null, inrWasted: null, score: null },
    pendingMessages: [],
    pendingReport: null,
    pendingDeviceStates: {},
    menuDevice: null,
    reportOpen: false,
  };

  function el(id) {
    return document.getElementById(id);
  }

  function formatInr(val) {
    const n = Number(val);
    if (!Number.isFinite(n)) return String(val);
    return (n < 0 ? '−₹' : '₹') + inrFmt.format(Math.abs(Math.round(n)));
  }

  function applyHudDom() {
    const hudRow = el('apiHudRow');
    if (!hudRow) return;
    const { time, inrWasted, score } = state.hud;
    const hasAny = time !== null || inrWasted !== null || score !== null;
    hudRow.style.display = (hasAny || !IS_DEMO) ? 'flex' : 'none';
    if (el('hudTime')) {
      el('hudTime').textContent = (time !== null && time !== '') ? String(time) : '–';
    }
    if (el('hudInr')) {
      el('hudInr').textContent = (inrWasted !== null && inrWasted !== undefined)
        ? `${formatInr(inrWasted)} wasted`
        : '₹– wasted';
    }
    if (el('hudScore')) {
      el('hudScore').textContent = (score !== null && score !== undefined)
        ? `Score: ${score}`
        : 'Score: –';
    }
  }

  function openActionMenu(device) {
    if (!device) return;
    state.menuDevice = device;
    const wrap = el('actionModal');
    if (!wrap) return;
    el('actDevName').textContent = device.name || device.device_id;
    el('actDevId').textContent = device.device_id || device.code;
    el('actRoomId').textContent = device.roomId || device.room || '';
    const stEl = el('actDevState');
    if (device.on === null || device.on === undefined) {
      stEl.textContent = 'WAIT';
      stEl.className = 'act-state';
    } else {
      stEl.textContent = device.on ? 'ON' : 'OFF';
      stEl.className = 'act-state ' + (device.on ? 'on' : 'off');
    }
    wrap.classList.add('open');
  }

  function closeActionMenu() {
    state.menuDevice = null;
    const wrap = el('actionModal');
    if (wrap) wrap.classList.remove('open');
  }

  function dispatchAction(action) {
    const d = state.menuDevice;
    if (!d) return;
    const deviceId = d.device_id || d.code;
    closeActionMenu();

    if (actionCallbacks.length > 0) {
      for (const cb of actionCallbacks) {
        try {
          cb({ deviceId, action });
        } catch (err) {
          console.error('[GameAPI.onPlayerAction callback error]', err);
        }
      }
    } else {
      GameAPI.showMessage(`Waiting for backend session (${deviceId})`, true);
    }
  }

  const GameAPI = {
    setRoomAlert(roomId, level) {
      if (!roomId) return;
      const norm = (level === 'warning' || level === 'critical') ? level : 'none';
      state.roomAlerts[roomId] = norm;
      if (state.engine && state.engine.onAlertChange) {
        state.engine.onAlertChange(roomId, norm);
      }
    },

    setDeviceState(deviceId, isOn) {
      const val = Boolean(isOn);
      state.pendingDeviceStates[deviceId] = val;
      if (state.engine && state.engine.setDeviceState) {
        state.engine.setDeviceState(deviceId, val);
      }
    },

    setHUD(metrics) {
      if (!metrics || typeof metrics !== 'object') return;
      if (metrics.time !== undefined) state.hud.time = metrics.time;
      if (metrics.inrWasted !== undefined) state.hud.inrWasted = metrics.inrWasted;
      if (metrics.score !== undefined) state.hud.score = metrics.score;
      applyHudDom();
    },

    showMessage(text) {
      const msg = String(text ?? '');
      if (state.engine && state.engine.showToast) {
        state.engine.showToast(msg, false);
      } else {
        state.pendingMessages.push(msg);
      }
    },

    showReport(data) {
      const modal = el('reportModal');
      const body = el('reportSummary');
      if (!modal || !body) {
        state.pendingReport = data || { summary: '' };
        return;
      }
      const summary = data && data.summary !== undefined ? String(data.summary) : '';
      body.textContent = summary;
      state.reportOpen = true;
      modal.classList.add('open');
    },

    closeReport() {
      const modal = el('reportModal');
      if (modal) modal.classList.remove('open');
      state.reportOpen = false;
    },

    onPlayerAction(callback) {
      if (typeof callback === 'function') {
        actionCallbacks.push(callback);
      }
    },

    // Internal helpers for frontend/game/index.html engine integration
    _getRoomAlerts() {
      return state.roomAlerts;
    },
    _isModalOpen() {
      return Boolean(state.menuDevice || state.reportOpen);
    },
    _openMenuForDevice(device) {
      openActionMenu(device);
    },
    _closeActionMenu() {
      closeActionMenu();
    },
    _triggerMenuAction(action) {
      dispatchAction(action);
    },
    _bindEngine(engineApi) {
      state.engine = engineApi;
      applyHudDom();
      for (const [id, on] of Object.entries(state.pendingDeviceStates)) {
        engineApi.setDeviceState(id, on);
      }
      if (state.pendingMessages.length > 0) {
        engineApi.showToast(state.pendingMessages[state.pendingMessages.length - 1], false);
        state.pendingMessages = [];
      }
      if (state.pendingReport) {
        GameAPI.showReport(state.pendingReport);
        state.pendingReport = null;
      }
      if (IS_DEMO) {
        initDemoMode();
      }
    },
  };

  function initDemoMode() {
    let demoScore = 1240;
    let demoWasted = 482;

    GameAPI.setHUD({ time: '23:45', inrWasted: demoWasted, score: demoScore });
    GameAPI.setRoomAlert('LAB', 'critical');
    GameAPI.setRoomAlert('PUMP', 'warning');
    GameAPI.setRoomAlert('C1A', 'warning');
    GameAPI.setDeviceState('C1B-FAN-1', false);
    GameAPI.showMessage('DEMO MODE: LAB critical, PUMP & C1A warning — walk up & press E near a device!');

    GameAPI.onPlayerAction(({ deviceId, action }) => {
      if (action === 'switch_off') {
        GameAPI.setDeviceState(deviceId, false);
        demoScore += 50;
        demoWasted = Math.max(0, demoWasted - 35);
        GameAPI.setHUD({ inrWasted: demoWasted, score: demoScore });
        GameAPI.showMessage(`[DEMO] ${deviceId}: switched off (+50 score)`);
      } else if (action === 'set_timer') {
        demoScore += 25;
        GameAPI.setHUD({ score: demoScore });
        GameAPI.showMessage(`[DEMO] ${deviceId}: timer set (+25 score)`);
      } else if (action === 'report_maintenance') {
        demoScore += 20;
        GameAPI.setHUD({ score: demoScore });
        GameAPI.showMessage(`[DEMO] ${deviceId}: reported for maintenance`);
      } else if (action === 'leave_on') {
        GameAPI.showMessage(`[DEMO] ${deviceId}: left running`);
      }
    });

    const tr = document.querySelector('.hud-tr');
    if (tr && !el('btnDemoReport')) {
      const btn = document.createElement('button');
      btn.id = 'btnDemoReport';
      btn.className = 'btn';
      btn.textContent = 'Demo Report (R)';
      btn.onclick = () => {
        GameAPI.showReport({
          summary:
            'DEMO END-OF-NIGHT REPORT (06:00)\n' +
            '--------------------------------\n' +
            'Campus Audit Score : ' + demoScore + '\n' +
            'Estimated Waste    : ₹' + demoWasted + '\n' +
            'Critical Alert     : LAB (Computer Lab)\n' +
            'Warnings           : PUMP, C1A\n\n' +
            'Walk near any interactable device and press E to test all 4 menu actions.'
        });
      };
      tr.appendChild(btn);
    }

    window.addEventListener('keydown', (e) => {
      if (e.code === 'KeyR' && !GameAPI._isModalOpen()) {
        const btn = el('btnDemoReport');
        if (btn) btn.click();
      }
    });
  }

  window.GameAPI = GameAPI;
})();
