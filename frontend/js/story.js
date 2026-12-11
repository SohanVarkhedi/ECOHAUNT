/* story.js: the night-shift story, scrubbed by scroll (GSAP ScrollTrigger, pinned), then the torch-lit welcome map.
   Timeline runs 0 → 100 "beats"; the pin is 10 screens long. Scenes: cabin (0–25), corridor (25–48), meter room (48–100). */
(function () {
  const GC = window.GC;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

  document.addEventListener('DOMContentLoaded', () => {
    buildWelcome();
    if (GC.reduced || !window.gsap) return staticStory();
    // wait for the sprites so offset-based geometry (torch beam) is right
    const imgs = $$('#story img');
    Promise.all(imgs.map((i) => (i.complete ? Promise.resolve() : i.decode().catch(() => {})))).then(buildStory);
  });

  /* ------------------------------------------------------------------ */
  function staticStory() {
    $$('.scene').forEach((s) => s.classList.add('on'));
    $('#sc-meter .ghost').style.display = 'none';
    $('#sc-meter .wisps').style.display = 'none';
    $('#sc-meter .thumbs').style.opacity = 1;
  }

  /* ------------------------------------------------------------------ */
  function buildStory() {
    gsap.registerPlugin(ScrollTrigger);
    const story = $('#story'), stage = $('.stage', story);
    const S = { cabin: $('#sc-cabin'), corr: $('#sc-corridor'), meter: $('#sc-meter') };
    const F = { cabin: $('.frame', S.cabin), corr: $('.frame', S.corr), meter: $('.frame', S.meter) };
    Object.values(F).forEach((f) => gsap.set(f, { '--focus': +f.dataset.focus }));
    const caps = $$('.cap');
    const clock = $('.hud .clock');

    // initial states
    gsap.set([S.corr, S.meter], { autoAlpha: 0 });
    gsap.set(S.cabin, { autoAlpha: 1 });
    gsap.set($$('#sc-cabin .warden .pose'), { opacity: 0 });
    gsap.set('#sc-cabin .p-sleep', { opacity: 1 });
    gsap.set($$('#sc-meter .ghost .pose'), { opacity: 0 });
    gsap.set('#sc-meter .g-slurp', { opacity: 1 });
    gsap.set('#sc-meter .hero', { opacity: 0, xPercent: -45 });
    gsap.set('#sc-meter .thumbs', { opacity: 0, y: 30 });
    gsap.set(caps, { opacity: 0, y: 24 });

    // particles for the ghost's exit
    const pBox = $('#sc-meter .particles');
    const parts = Array.from({ length: 46 }, () => { const i = document.createElement('i'); pBox.append(i); return i; });

    // torch beam geometry: from the torch tip (fraction of the hero sprite) to the ghost's centre, in frame pixels
    const beam = $('#sc-meter .beam'), hero = $('#sc-meter .hero'), ghost = $('#sc-meter .ghost');
    function placeBeam() {
      const tip = { x: hero.offsetLeft + hero.offsetWidth * 0.965, y: hero.offsetTop + hero.offsetHeight * 0.235 };
      const tgt = { x: ghost.offsetLeft + ghost.offsetWidth * 0.5, y: ghost.offsetTop + ghost.offsetHeight * 0.45 };
      const dx = tgt.x - tip.x, dy = tgt.y - tip.y, len = Math.hypot(dx, dy) * 1.25;
      const h = F.meter.offsetHeight * 0.46;
      Object.assign(beam.style, { left: tip.x + 'px', top: tip.y - h / 2 + 'px', width: len + 'px', height: h + 'px', transform: `rotate(${Math.atan2(dy, dx)}rad)` });
      const c = { x: ghost.offsetLeft + ghost.offsetWidth * 0.5, y: ghost.offsetTop + ghost.offsetHeight * 0.5 };
      Object.assign(pBox.style, { left: c.x + 'px', top: c.y + 'px' });
    }
    placeBeam();
    window.addEventListener('resize', placeBeam);

    const tl = gsap.timeline({ defaults: { ease: 'none' } });
    const capIn = (i, at, out) => {
      tl.to(caps[i], { opacity: 1, y: 0, duration: 1.4, ease: 'power2.out' }, at);
      if (out != null) tl.to(caps[i], { opacity: 0, y: -18, duration: 1.1, ease: 'power2.in' }, out);
    };
    const pose = (group, which, at) => {
      tl.set(group, { opacity: 0 }, at);
      tl.set(which, { opacity: 1 }, at);
    };
    const wardenPoses = $$('#sc-cabin .warden .pose');
    const ghostPoses = $$('#sc-meter .ghost .pose');

    /* ---------------- scene 1: cabin (0 → 25) ---------------- */
    tl.to('.hint', { opacity: 0, duration: 1.5 }, 0.3);
    tl.fromTo(F.cabin, { scale: 1.08 }, { scale: 1, duration: 24, ease: 'sine.out' }, 0);
    capIn(0, 0.6, 6.8);
    // ghost peeks from the doorway
    tl.to(F.cabin, { '--focus': 0.22, duration: 3, ease: 'sine.inOut' }, 8);
    tl.to('#sc-cabin .g-door', { opacity: 0.95, left: '8%', duration: 2.6, ease: 'power2.out' }, 8.6);
    tl.to('#sc-cabin .monitors', { keyframes: { opacity: [0, 0.8, 0.1, 1, 0, 0.7, 0] }, duration: 3 }, 9.5);
    capIn(1, 9.2, 14.6);
    pose(wardenPoses, '#sc-cabin .p-groggy', 12.5);
    tl.to('.zzz', { opacity: 0, duration: 0.6 }, 12.3);
    tl.to('#sc-cabin .g-door', { opacity: 0, left: '-60%', duration: 1.6, ease: 'power2.in' }, 14.2);
    tl.to(F.cabin, { '--focus': 0.36, duration: 2, ease: 'sine.inOut' }, 14.5);
    // the noise: shake, lamp flicker, startled
    tl.to(F.cabin, { keyframes: { x: [0, -16, 13, -10, 8, -4, 0] }, duration: 1.1 }, 16.4);
    tl.to('#sc-cabin .lamp', { keyframes: { opacity: [1, 0.15, 1, 0.05, 0.9, 0.3, 1] }, duration: 1.6 }, 16.4);
    pose(wardenPoses, '#sc-cabin .p-startled', 16.6);
    // ghost passes the window
    tl.to(F.cabin, { '--focus': 0.5, duration: 2.4, ease: 'sine.inOut' }, 17.4);
    tl.to('#sc-cabin .g-win', { keyframes: { opacity: [0, 0.85, 0.85, 0] }, left: '110%', duration: 4.6 }, 17.8);
    pose(wardenPoses, '#sc-cabin .p-nervous', 20.4);
    tl.to(F.cabin, { '--focus': 0.38, duration: 2, ease: 'sine.inOut' }, 21);
    capIn(2, 18.2, 23.4);
    // to corridor
    tl.to('.blackout', { opacity: 1, duration: 1.4, ease: 'power1.in' }, 23.6);
    tl.set(S.cabin, { autoAlpha: 0 }, 25);
    tl.set(S.corr, { autoAlpha: 1 }, 25);
    tl.to('.blackout', { opacity: 0, duration: 1.6, ease: 'power1.out' }, 25.1);

    /* ---------------- scene 2: corridor (25 → 48) ---------------- */
    tl.fromTo('#sc-corridor .cam', { scale: 1 }, { scale: 1.55, duration: 22, ease: 'sine.in' }, 25);
    tl.fromTo('#sc-corridor .walker', { left: '-4%', scale: 1 }, { left: '30%', scale: 0.74, transformOrigin: '50% 100%', duration: 21, ease: 'none' }, 25);
    tl.fromTo(F.corr, { '--focus': 0.14 }, { '--focus': 0.5, duration: 21, ease: 'none' }, 25);
    tl.to('#sc-corridor .tube', { keyframes: { opacity: [0.65, 0.1, 0.7, 0, 0.6, 0.05, 0.65] }, duration: 1.8 }, 30.5);
    capIn(3, 27, 34.6);
    tl.to('#sc-corridor .dart', { keyframes: { opacity: [0, 0.9, 0.9, 0] }, left: '45%', duration: 3.2, ease: 'power1.inOut' }, 35.2);
    tl.to('#sc-corridor .tube', { keyframes: { opacity: [0.65, 0, 0.4, 0] }, duration: 1.4 }, 36);
    capIn(4, 37.6, 44.8);
    tl.to('#sc-corridor .hazard', { scale: 2.4, opacity: 1, duration: 4, ease: 'power2.in' }, 43.8);
    tl.to('.flash', { opacity: 0.55, duration: 1.6, ease: 'power2.in', background: 'radial-gradient(circle at 56% 50%, #e8fffe, #8EEBE6 45%, #1d5d68 100%)' }, 46);
    tl.set(S.corr, { autoAlpha: 0 }, 48);
    tl.set(S.meter, { autoAlpha: 1 }, 48);
    tl.to('.flash', { opacity: 0, duration: 1.8, ease: 'power2.out' }, 48.1);

    /* ---------------- scene 3: meter room (48 → 100) ---------------- */
    gsap.set(F.meter, { '--focus': 0.58 });
    tl.fromTo(F.meter, { scale: 1.12 }, { scale: 1, duration: 14, ease: 'sine.out' }, 48);
    tl.fromTo('#sc-meter .ghost', { opacity: 0, y: 30 }, { opacity: 1, y: 0, duration: 2.4, ease: 'power2.out' }, 49);
    tl.to('#sc-meter .wisps', { opacity: 1, duration: 2 }, 50);
    tl.to('.meter-hud', { opacity: 1, duration: 1.6 }, 50.5);
    const m = { v: 0 }, mval = $('#mval'), mkwh = $('#mkwh'), ml = $('#ml');
    tl.to(m, {
      v: 1, duration: 22, ease: 'power1.in',
      onUpdate: () => { mval.textContent = GC.fmt.inr(-1460 * m.v); mkwh.textContent = (26.9 * m.v).toFixed(1) + ' kWh'; ml.textContent = GC.fmt.num(6931 * m.v) + ' L'; },
    }, 51);
    tl.to('#sc-meter .needle', { rotation: 2520, duration: 24, ease: 'power1.in' }, 49);
    tl.to('#sc-meter .bulb', { keyframes: { opacity: [1, 0.3, 1, 0.1, 1, 0.4, 1, 0.2, 1] }, duration: 6 }, 54);
    capIn(5, 51.6, 59.6);
    // the warden arrives
    tl.to(F.meter, { '--focus': 0.4, duration: 3, ease: 'sine.inOut' }, 61.5);
    tl.to('#sc-meter .hero', { opacity: 1, xPercent: 0, duration: 3.4, ease: 'power3.out' }, 62);
    capIn(6, 64, 70.2);
    // torch on
    tl.fromTo(beam, { opacity: 0, scaleX: 0.05 }, { opacity: 1, scaleX: 1, duration: 2, ease: 'power3.out' }, 70);
    pose(ghostPoses, '#sc-meter .g-shock', 71.2);
    tl.to('#sc-meter .wisps', { opacity: 0, duration: 0.8 }, 71.2);
    tl.to('.flash', { opacity: 0.85, duration: 0.8, ease: 'power2.in', background: 'radial-gradient(circle at 55% 45%, #fff8e6, #ffd98a 40%, #f5b942 75%)' }, 72);
    tl.to('.flash', { opacity: 0, duration: 1.6, ease: 'power2.out' }, 72.9);
    pose(ghostPoses, '#sc-meter .g-scared', 73.2);
    pose(ghostPoses, '#sc-meter .g-fade', 75);
    tl.to('#sc-meter .ghost', { opacity: 0, scale: 0.85, y: -30, duration: 2.6, ease: 'power2.in' }, 75.4);
    parts.forEach((p, i) => {
      const a = (i / parts.length) * Math.PI * 2 + Math.random() * 0.4, d = 80 + Math.random() * 260;
      tl.fromTo(p, { x: 0, y: 0, opacity: 0, scale: 0.4 + Math.random() }, { keyframes: { opacity: [0, 1, 0] }, x: Math.cos(a) * d, y: Math.sin(a) * d - 60, duration: 3.6, ease: 'power2.out' }, 75.2 + Math.random() * 0.8);
    });
    const mlbl = $('.meter-hud .lbl');
    tl.to({}, { duration: 0.01,
      onComplete: () => { mval.classList.add('ok'); mlbl.textContent = 'Meter room · ghost gone, drain stopped'; },
      onReverseComplete: () => { mval.classList.remove('ok'); mlbl.textContent = 'Meter room · tonight'; } }, 76.2);
    tl.to('#sc-meter .needle', { rotation: '+=40', duration: 6, ease: 'power3.out' }, 76);
    tl.to(beam, { opacity: 0, duration: 1.4 }, 78);
    tl.to('#sc-meter .hero', { opacity: 0, xPercent: -30, duration: 2, ease: 'power2.in' }, 78.2);
    tl.to(F.meter, { '--focus': 0.14, duration: 2.4 }, 79);
    tl.to('#sc-meter .thumbs', { opacity: 1, y: 0, duration: 2, ease: 'back.out(1.6)' }, 79.6);
    capIn(7, 80.2, 87);
    tl.to('.meter-hud', { opacity: 0, duration: 1.4 }, 86);
    // closing: warm torch flash fades to night, final line
    tl.to('.flash', { opacity: 1, duration: 2.4, ease: 'power2.in' }, 88);
    tl.to('.blackout', { opacity: 1, duration: 0.1 }, 90.6);
    tl.to('.flash', { opacity: 0, duration: 2.4, ease: 'power2.out' }, 90.7);
    tl.to('.hud', { opacity: 0, duration: 1 }, 89);
    capIn(8, 92, null);
    tl.set({}, {}, 100);

    // clock 02:07 → 02:31
    const ck = { m: 127 };
    tl.to(ck, { m: 151, duration: 100, onUpdate: () => { const v = Math.floor(ck.m); clock.textContent = String(Math.floor(v / 60)).padStart(2, '0') + ':' + String(v % 60).padStart(2, '0'); } }, 0);

    const prog = $('.progress');
    ScrollTrigger.create({
      trigger: story, start: 'top top', end: '+=' + Math.round(innerHeight * 10), pin: true, scrub: 1, animation: tl,
      anticipatePin: 1, invalidateOnRefresh: true,
      onUpdate: (st) => gsap.set(prog, { scaleX: st.progress }),
      onRefresh: placeBeam,
    });

    // skip: jump straight to the welcome map (no long scrub)
    $('.skip-story').addEventListener('click', (e) => {
      e.preventDefault(); e.stopPropagation();
      const y = $('#welcome').getBoundingClientRect().top + scrollY;
      if (GC.lenis) GC.lenis.scrollTo(y, { immediate: true }); else window.scrollTo(0, y);
    });
  }

  /* ------------------------------------------------------------------ */
  async function buildWelcome() {
    const sec = $('#welcome');
    if (!sec) return;
    // "GreenCampus" is written on the board line by line
    const h1 = $('.chalkwrite');
    if (window.gsap && !GC.reduced) {
      gsap.to($$('span', h1), { clipPath: 'inset(0 0% 0 0)', duration: 1.1, stagger: 0.45, ease: 'power1.inOut', scrollTrigger: { trigger: sec, start: 'top 65%', once: true }, onComplete: () => h1.classList.add('done') });
      gsap.from('.welcome .copy > :not(h1)', { opacity: 0, y: 24, duration: 1, stagger: 0.12, delay: 0.6, ease: 'power3.out', scrollTrigger: { trigger: sec, start: 'top 65%', once: true } });
      gsap.from('#pinned', { opacity: 0, y: 40, rotate: -4, duration: 1.2, ease: 'power3.out', scrollTrigger: { trigger: sec, start: 'top 70%', once: true } });
    } else h1.classList.add('done');

    // chalk notes on the plan: the costliest incident per room, circled with an arrow and a label
    const an = await GC.api.anomalies();
    const cost = (a) => (a.excess || 0) * (a.unit === 'L' ? 0.05 : 7.3);
    const best = {};
    an.items.forEach((a) => { if (GC.MAP_POS[a.zone_id] && (!best[a.zone_id] || cost(a) > cost(best[a.zone_id]))) best[a.zone_id] = a; });
    const picks = Object.values(best).sort((a, b) => cost(b) - cost(a)).slice(0, 4);
    const fig = $('#pinned'), svg = $('#notes'), box = $('#note-labels');
    const draw = () => {
      const img = $('img', fig), padPx = img.offsetTop, P = (padPx / img.offsetWidth) * 100;
      const ups = picks.filter((a) => GC.MAP_POS[a.zone_id][1] < 40).sort((a, b) => GC.MAP_POS[a.zone_id][0] - GC.MAP_POS[b.zone_id][0]);
      const dns = picks.filter((a) => GC.MAP_POS[a.zone_id][1] >= 40).sort((a, b) => GC.MAP_POS[a.zone_id][0] - GC.MAP_POS[b.zone_id][0]);
      let paths = '', labels = '';
      const colors = ['#F28FAD', '#F4D35E', '#8FD3E8', '#F2EEE3'];
      [[ups, 'up'], [dns, 'dn']].forEach(([list, dir]) => list.forEach((a, i) => {
        const [px, py] = GC.MAP_POS[a.zone_id], x = px, y = (py * 56.25) / 100;
        const lx = list.length === 1 ? Math.min(78, Math.max(22, x + (x < 50 ? 8 : -8))) : (100 / (list.length + 1)) * (i + 1) + (i ? 6 : -6);
        const ly = dir === 'up' ? -P * 0.42 : 56.25 + P * 0.42;
        const col = colors[(picks.indexOf(a)) % colors.length];
        const ey = dir === 'up' ? y - 3.6 : y + 3.6;
        paths += `<ellipse cx="${x}" cy="${y}" rx="7" ry="4.2" stroke="${col}" stroke-width=".55" transform="rotate(-6 ${x} ${y})"/>`;
        paths += `<path d="M${lx} ${ly} Q ${(lx + x) / 2 + (dir === 'up' ? 4 : -4)} ${(ly + ey) / 2} ${x} ${ey}" stroke="${col}" stroke-width=".45"/>`;
        paths += `<path d="M${x - 1.4} ${ey + (dir === 'up' ? -1.6 : 1.6)} L${x} ${ey} L${x + 1.5} ${ey + (dir === 'up' ? -1.4 : 1.4)}" stroke="${col}" stroke-width=".45"/>`;
        const name = GC.ZONES[a.zone_id]?.name || a.zone_id, lab = GC.LABELS[a.label]?.name || a.label;
        const amt = a.unit === 'L' ? `${GC.fmt.num(a.excess)} L` : `${GC.fmt.num(a.excess, 1)} kWh`;
        labels += `<span class="nl ${dir}" style="left:${lx}%;${dir === 'up' ? 'top:2px' : 'bottom:2px'}"><b style="color:${col}">${GC.esc(name)}</b>${GC.esc(lab)}, ${amt} extra</span>`;
      }));
      svg.innerHTML = paths;
      box.innerHTML = labels;
      if (window.gsap && !GC.reduced) {
        $$('path,ellipse', svg).forEach((el) => { const L = el.getTotalLength(); el.style.strokeDasharray = L; el.style.strokeDashoffset = L; });
        gsap.to($$('path,ellipse', svg), { strokeDashoffset: 0, duration: 1.1, stagger: 0.18, ease: 'power1.inOut', scrollTrigger: { trigger: fig, start: 'top 70%', once: true } });
        gsap.from($$('.nl', box), { opacity: 0, duration: 0.8, stagger: 0.25, delay: 0.6, scrollTrigger: { trigger: fig, start: 'top 70%', once: true } });
      }
    };
    const img = $('img', fig);
    if (img.complete) draw(); else img.addEventListener('load', draw, { once: true });

    const s = await GC.api.summary();
    $('#t-src').innerHTML = GC.srcChip(s);
    GC.countUp($('#k-waste'), s.kpis.inr_wasted_today, 'inr');
    GC.countUp($('#k-kwh'), s.kpis.kwh_today, 'num');
    GC.countUp($('#k-l'), s.kpis.l_today, 'num');
    GC.countUp($('#k-alerts'), s.kpis.open_alerts, 'num', 1);
    if (s._source === 'none' && an._source === 'none') {
      const note = $('#note-labels');
      if (note) note.insertAdjacentHTML('beforeend', GC.emptyState());
    }
  }
})();
