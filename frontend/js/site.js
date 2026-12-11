/* site.js: shared shell for every page.
   Nav + footer injection, smooth scroll (Lenis) wired to GSAP ScrollTrigger, torch-circle page transitions,
   scroll reveals, number formatting, and the torch-light cursor used on the welcome map and page heroes. */
(function () {
  const GC = (window.GC = window.GC || {});
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  GC.reduced = reduced;
  document.documentElement.classList.remove('no-js');
  if (reduced) document.documentElement.classList.add('reduced');

  /* ---------- formatting ---------- */
  const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
  GC.fmt = {
    inr: (v) => (v == null || isNaN(v) ? '–' : (v < 0 ? '−₹' : '₹') + nf.format(Math.abs(Math.round(v)))),
    num: (v, d = 0) => (v == null || isNaN(v) ? '–' : new Intl.NumberFormat('en-IN', { maximumFractionDigits: d, minimumFractionDigits: d }).format(v)),
    pct: (v, d = 0) => (v == null || isNaN(v) ? '–' : (v * 100).toFixed(d) + '%'),
  };
  GC.esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  /* ---------- nav + footer ---------- */
  const PAGES = [
    ['index.html', 'Story'],
    ['solution.html', 'Solution'],
    ['play.html', 'Play'],
    ['results.html', 'Dashboard'],
  ];
  const here = (location.pathname.split('/').pop() || 'index.html').toLowerCase();
  const torchIcon =
    '<svg viewBox="0 0 32 32" aria-hidden="true" style="filter:url(#chalk-edge)"><path d="M6 21 L17 10 L23 16 L12 27 Z" fill="none" stroke="#F2EEE3" stroke-width="2" stroke-linejoin="round"/><path d="M17 10 L21 6 L27 12 L23 16" fill="#F4D35E"/><path d="M24 4 l2 -2 M28 8 l2 -1 M26 6 l3 -3" stroke="#F4D35E" stroke-width="1.6" stroke-linecap="round"/></svg>';
  function buildNav() {
    if (document.querySelector('.nav')) return;
    const nav = document.createElement('header');
    nav.className = 'nav';
    nav.innerHTML =
      `<a class="brand" href="index.html" aria-label="GreenCampus home">${torchIcon}<span>GreenCampus<small>Night warden</small></span></a>` +
      `<button class="menu-btn" aria-expanded="false" aria-controls="navlist">Menu</button>` +
      `<nav aria-label="Main"><ul id="navlist">${PAGES.map(([h, t]) => `<li><a class="link" href="${h}"${h === here ? ' aria-current="page"' : ''}><span>${t}</span></a></li>`).join('')}</ul></nav>`;
    document.body.prepend(nav);
    const skip = document.createElement('a');
    skip.className = 'skip';
    skip.href = '#main';
    skip.textContent = 'Skip to content';
    document.body.prepend(skip);
    const btn = nav.querySelector('.menu-btn'), ul = nav.querySelector('ul');
    btn.addEventListener('click', () => {
      const o = ul.classList.toggle('open');
      btn.setAttribute('aria-expanded', o);
    });
    let last = 0;
    const onScroll = () => {
      const y = window.scrollY;
      nav.classList.toggle('solid', y > 40 && !document.body.dataset.navClear);
      nav.classList.toggle('hide', y > last && y > 400 && !ul.classList.contains('open'));
      last = y;
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }
  function buildFoot() {
    if (document.querySelector('.foot') || document.body.dataset.noFoot) return;
    const f = document.createElement('footer');
    f.className = 'foot';
    f.innerHTML = `<div class="wrap"><span class="sticks" aria-hidden="true"><i></i><i></i><i></i><b></b></span><span>GreenCampus · Night Warden · EDGE-SW-04</span><span>Runs fully offline: simulated campus, local models, no cloud.</span></div>`;
    document.body.append(f);
  }

  /* ---------- page transitions: an eraser wipes the board ---------- */
  function curtain() {
    const c = document.createElement('div');
    c.className = 'curtain';
    c.setAttribute('aria-hidden', 'true');
    document.body.append(c);
    if (sessionStorage.getItem('gc-curtain') && !reduced) {
      sessionStorage.removeItem('gc-curtain');
      requestAnimationFrame(() => requestAnimationFrame(() => c.classList.add('open')));
    } else c.classList.add('open');
    document.addEventListener('click', (e) => {
      const a = e.target.closest('a[href]');
      if (!a || reduced || e.metaKey || e.ctrlKey || e.shiftKey || a.target === '_blank') return;
      const href = a.getAttribute('href');
      if (!href || href.startsWith('#') || href.startsWith('http') || href.startsWith('mailto')) return;
      if (!/\.html(\?|#|$)/.test(href)) return;
      e.preventDefault();
      c.style.transition = 'none';
      c.classList.remove('open');
      c.classList.add('from-left', 'open');
      void c.offsetWidth;
      c.style.transition = '';
      c.classList.remove('open');
      c.classList.add('closing');
      sessionStorage.setItem('gc-curtain', '1');
      setTimeout(() => (location.href = href), 680);
    });
    window.addEventListener('pageshow', (e) => {
      if (e.persisted) { c.classList.remove('closing', 'from-left'); c.classList.add('open'); }
    });
  }

  /* ---------- shared SVG filters (chalk edges) ---------- */
  function filters() {
    const d = document.createElement('div');
    d.setAttribute('aria-hidden', 'true');
    d.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden';
    d.innerHTML = `<svg width="0" height="0"><defs>
      <filter id="chalk-edge" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence type="fractalNoise" baseFrequency="1.1" numOctaves="2" seed="3" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="2.6" xChannelSelector="R" yChannelSelector="G"/></filter>
      <filter id="chalk-line" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" seed="7" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="3.2" xChannelSelector="R" yChannelSelector="G" result="d"/><feTurbulence type="fractalNoise" baseFrequency="2.4" numOctaves="1" seed="2" result="g"/><feColorMatrix in="g" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 -2.2 1.7" result="mask"/><feComposite in="d" in2="mask" operator="in"/></filter>
    </defs></svg>`;
    document.body.prepend(d);
  }

  /* ---------- the living board: chalk dust, smudges, doodles that draw and erase themselves ---------- */
  function board() {
    if (document.body.dataset.board === 'off') return;
    const cv = document.createElement('canvas');
    cv.id = 'board-bg';
    cv.setAttribute('aria-hidden', 'true');
    document.body.prepend(cv);
    const ctx = cv.getContext('2d');
    let W = 0, H = 0, dpr = Math.min(devicePixelRatio || 1, 1.5), tex = null;
    const R = (a, b) => a + Math.random() * (b - a);
    const dust = Array.from({ length: 70 }, () => ({ x: Math.random(), y: Math.random(), r: R(0.6, 2.2), a: R(0.05, 0.28), vx: R(-0.004, 0.004), vy: R(-0.006, -0.0015), tw: R(0, 6) }));
    function texture() {
      // board base: colour + soft eraser smudges + a faint grain, drawn once at a quarter of the size
      const t = document.createElement('canvas'), q = 0.25;
      t.width = Math.max(1, W * q); t.height = Math.max(1, H * q);
      const g = t.getContext('2d');
      g.fillStyle = '#1E2B26'; g.fillRect(0, 0, t.width, t.height);
      for (let i = 0; i < 14; i++) {
        const x = R(0, t.width), y = R(0, t.height), rx = R(40, 160) * q * 4, ry = rx * R(0.25, 0.6);
        const gr = g.createRadialGradient(x, y, 0, x, y, rx);
        gr.addColorStop(0, `rgba(242,238,227,${R(0.025, 0.06)})`); gr.addColorStop(1, 'rgba(242,238,227,0)');
        g.save(); g.translate(x, y); g.rotate(R(-0.4, 0.4)); g.scale(1, ry / rx); g.translate(-x, -y);
        g.fillStyle = gr; g.beginPath(); g.arc(x, y, rx, 0, Math.PI * 2); g.fill(); g.restore();
      }
      const id = g.getImageData(0, 0, t.width, t.height), p = id.data;
      for (let i = 0; i < p.length; i += 4) { const n = (Math.random() - 0.5) * 10; p[i] += n; p[i + 1] += n; p[i + 2] += n; }
      g.putImageData(id, 0, 0);
      const v = g.createRadialGradient(t.width / 2, t.height / 2, t.height * 0.2, t.width / 2, t.height / 2, Math.max(t.width, t.height) * 0.75);
      v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(0,0,0,.35)');
      g.fillStyle = v; g.fillRect(0, 0, t.width, t.height);
      tex = t;
    }
    function size() {
      W = innerWidth; H = innerHeight;
      cv.width = W * dpr; cv.height = H * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      texture();
    }
    // doodles: little sketches a teacher leaves on the board (polylines in a 0..1 box)
    const SHAPES = [
      () => { const pts = []; for (let i = 0; i <= 40; i++) pts.push([i / 40, 0.55 - Math.sin(i / 40 * Math.PI * 2.2) * 0.25 - (i > 26 && i < 31 ? 0.35 : 0)]); return [[[0, 0], [0, 1], [1, 1]], pts]; },
      () => [[[0, 0], [0, 1], [1, 1]], ...[0.15, 0.35, 0.55, 0.75].map((x, i) => { const h = [0.5, 0.7, 0.35, 0.9][i]; return [[x, 1], [x, 1 - h], [x + 0.12, 1 - h], [x + 0.12, 1]]; })],
      () => [[[0, 0.5], [0.85, 0.5]], [[0.65, 0.3], [0.88, 0.5], [0.65, 0.7]]],
      () => { const c = []; for (let i = 0; i <= 36; i++) c.push([0.5 + Math.cos(i / 36 * Math.PI * 2) * 0.45, 0.5 + Math.sin(i / 36 * Math.PI * 2) * 0.45]); return [c, [[0.3, 0.52], [0.45, 0.7], [0.75, 0.3]]]; },
      () => [[[0.55, 0], [0.25, 0.55], [0.5, 0.55], [0.35, 1], [0.8, 0.4], [0.52, 0.4], [0.7, 0]]],
      () => { const d = []; for (let i = 0; i <= 30; i++) { const t = i / 30 * Math.PI * 2; d.push([0.5 + Math.sin(t) * 0.32 * (1 - Math.cos(t)) * 0.7, 0.15 + (1 - Math.cos(t)) * 0.4]); } return [d]; },
      () => [[[0.1, 0.45], [0.5, 0.1], [0.9, 0.45]], [[0.18, 0.45], [0.18, 0.95], [0.82, 0.95], [0.82, 0.45]], [[0.42, 0.95], [0.42, 0.68], [0.58, 0.68], [0.58, 0.95]]],
      () => [0, 1, 2, 3].map((i) => [[0.12 + i * 0.16, 0.1], [0.12 + i * 0.16, 0.9]]).concat([[[0.02, 0.75], [0.7, 0.25]]]),
    ];
    const doodles = [];
    function spawn(now) {
      const s = R(90, 170), x = R(20, W - s - 20), y = R(H * 0.08, H - s - 20);
      if (doodles.some((d) => Math.abs(d.x - x) < s * 1.6 && Math.abs(d.y - y) < s * 1.6)) return;
      const paths = SHAPES[(Math.random() * SHAPES.length) | 0]().map((p) => p.map(([u, v]) => [x + u * s + R(-1.5, 1.5), y + v * s + R(-1.5, 1.5)]));
      const len = paths.reduce((a, p) => a + p.length, 0);
      doodles.push({ x, y, paths, len, t0: now, draw: 2600, hold: R(5000, 8000), fade: 2200, a: R(0.09, 0.15), rot: R(-0.08, 0.08) });
    }
    let last = 0, nextSpawn = 600, visible = true;
    document.addEventListener('visibilitychange', () => (visible = !document.hidden));
    function frame(now) {
      requestAnimationFrame(frame);
      if (!visible || now - last < 33) return;
      last = now;
      ctx.drawImage(tex, 0, 0, W, H);
      // doodles
      if (now > nextSpawn && doodles.length < 3) { spawn(now); nextSpawn = now + R(2500, 4500); }
      for (let i = doodles.length - 1; i >= 0; i--) {
        const d = doodles[i], t = now - d.t0, life = d.draw + d.hold + d.fade;
        if (t > life) { doodles.splice(i, 1); continue; }
        const prog = Math.min(1, t / d.draw), alpha = t > d.draw + d.hold ? d.a * (1 - (t - d.draw - d.hold) / d.fade) : d.a;
        let budget = prog * d.len;
        ctx.save();
        ctx.strokeStyle = `rgba(242,238,227,${alpha})`; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        for (const pass of [2.4, 1.2]) {
          ctx.lineWidth = pass;
          let b = budget;
          for (const p of d.paths) {
            if (b <= 0) break;
            ctx.beginPath(); ctx.moveTo(p[0][0], p[0][1]);
            const n = Math.min(p.length, Math.ceil(b));
            for (let k = 1; k < n; k++) ctx.lineTo(p[k][0] + (pass === 1.2 ? 0.8 : 0), p[k][1] + (pass === 1.2 ? -0.6 : 0));
            ctx.stroke(); b -= p.length;
          }
        }
        ctx.restore();
      }
      // dust
      for (const p of dust) {
        p.x += p.vx / 10; p.y += p.vy / 10;
        if (p.y < -0.02) { p.y = 1.02; p.x = Math.random(); }
        if (p.x < -0.02) p.x = 1.02; if (p.x > 1.02) p.x = -0.02;
        const a = p.a * (0.6 + 0.4 * Math.sin(now / 1000 + p.tw));
        ctx.fillStyle = `rgba(242,238,227,${a})`;
        ctx.beginPath(); ctx.arc(p.x * W, p.y * H, p.r, 0, Math.PI * 2); ctx.fill();
      }
    }
    size();
    let rt; addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(size, 150); });
    if (reduced) { ctx.drawImage(tex, 0, 0, W, H); return; }
    requestAnimationFrame(frame);
  }

  /* ---------- smooth scroll ---------- */
  function smooth() {
    if (!window.gsap) return;
    gsap.registerPlugin(ScrollTrigger);
    if (reduced || document.body.dataset.lenis === 'off' || !window.Lenis) return;
    const lenis = new Lenis({ duration: 1.25, easing: (t) => 1 - Math.pow(1 - t, 3.2), smoothWheel: true, wheelMultiplier: 0.9 });
    GC.lenis = lenis;
    lenis.on('scroll', ScrollTrigger.update);
    gsap.ticker.add((t) => lenis.raf(t * 1000));
    gsap.ticker.lagSmoothing(0);
    document.addEventListener('click', (e) => {
      const a = e.target.closest('a[href^="#"]');
      if (!a) return;
      const t = document.querySelector(a.getAttribute('href'));
      if (t) { e.preventDefault(); lenis.scrollTo(t, { offset: -70 }); }
    });
  }

  /* ---------- reveals ---------- */
  GC.reveal = function (root = document) {
    const els = root.querySelectorAll('.reveal:not(.revealed)');
    if (!window.gsap || reduced) { els.forEach((e) => e.classList.add('revealed')); return; }
    els.forEach((el) => {
      el.classList.add('revealed');
      gsap.to(el, { opacity: 1, y: 0, duration: 1.1, ease: 'power3.out', delay: +(el.dataset.delay || 0), scrollTrigger: { trigger: el, start: 'top 88%', once: true } });
    });
  };

  /* ---------- count-up numbers: <span data-count="1234" data-fmt="inr"> ---------- */
  GC.countUp = function (el, to, fmt = 'num', dur = 1.6) {
    const f = GC.fmt[fmt] || GC.fmt.num;
    if (to == null || isNaN(to)) { el.textContent = f(to); return; }
    if (!window.gsap || reduced) { el.textContent = f(to); return; }
    const o = { v: 0 };
    gsap.to(o, { v: to, duration: dur, ease: 'power2.out', onUpdate: () => (el.textContent = f(o.v)), scrollTrigger: { trigger: el, start: 'top 92%', once: true } });
  };

  /* ---------- torch-light cursor over a dark layer ----------
     host: element with position:relative. Adds a darkness layer whose radial "hole" follows the pointer.
     With no pointer (touch / idle) the beam sweeps slowly on its own. */
  GC.torch = function (host, { radius = 190, idle = true } = {}) {
    const dark = document.createElement('div');
    dark.className = 'torch-dark';
    dark.setAttribute('aria-hidden', 'true');
    host.append(dark);
    let x = 0.5, y = 0.5, tx = 0.5, ty = 0.5, active = false, t0 = performance.now(), visible = true;
    const set = () => {
      dark.style.setProperty('--tx', (x * 100).toFixed(2) + '%');
      dark.style.setProperty('--ty', (y * 100).toFixed(2) + '%');
      dark.style.setProperty('--tr', radius + 'px');
    };
    host.addEventListener('pointermove', (e) => {
      const r = host.getBoundingClientRect();
      tx = (e.clientX - r.left) / r.width;
      ty = (e.clientY - r.top) / r.height;
      active = true;
    });
    host.addEventListener('pointerleave', () => (active = false));
    new IntersectionObserver(([en]) => (visible = en.isIntersecting)).observe(host);
    const loop = (now) => {
      if (visible) {
        if (!active && idle && !reduced) {
          const t = (now - t0) / 1000;
          tx = 0.5 + Math.sin(t * 0.35) * 0.3;
          ty = 0.55 + Math.sin(t * 0.52 + 1) * 0.18;
        }
        x += (tx - x) * 0.09;
        y += (ty - y) * 0.09;
        set();
      }
      requestAnimationFrame(loop);
    };
    set();
    if (reduced) { dark.classList.add('soft'); } else requestAnimationFrame(loop);
    return dark;
  };

  document.addEventListener('DOMContentLoaded', () => {
    filters();
    board();
    buildNav();
    buildFoot();
    curtain();
    smooth();
    GC.reveal();
  });
  // re-measure scroll positions once images/fonts settle and after async content renders
  GC.refresh = () => { if (window.ScrollTrigger) ScrollTrigger.refresh(); };
  window.addEventListener('load', () => setTimeout(GC.refresh, 60));
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => setTimeout(GC.refresh, 60));
})();
