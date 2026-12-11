/* charts.js: one Chart.js theme for every chart on the site.
   Series colours are role-based and CVD-validated on the panel surface:
   base = doing nothing / rookie, rule = threshold / greedy rule / you, ai = the AI. Text never takes a series colour. */
(function () {
  const GC = (window.GC = window.GC || {});
  const css = getComputedStyle(document.documentElement);
  const v = (n) => css.getPropertyValue(n).trim();
  GC.C = {
    base: v('--s-base') || '#DB6C8E', rule: v('--s-rule') || '#B88F22', ai: v('--s-ai') || '#3AA3C2',
    text: v('--chalk') || '#F2EEE3', mist: v('--chalk-2') || '#C9CFC4', dim: v('--chalk-3') || '#8FA197',
    grid: 'rgba(242,238,227,.08)', surface: v('--board') || '#1E2B26', torch: v('--yellow') || '#F4D35E',
    band: 'rgba(143,211,232,.16)',
    ramp: ['#CDEBF4', '#8FD3E8', '#4FAFCB', '#2B87A3'], // sequential chalk blue (light → dark) for ordered variants
  };
  GC.alpha = (hex, a) => { const h = hex.replace('#', ''); const n = parseInt(h.length === 3 ? h.split('').map((c) => c + c).join('') : h, 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };

  GC.chartTheme = function () {
    if (!window.Chart || GC._themed) return;
    GC._themed = true;
    const C = GC.C, D = Chart.defaults;
    D.font.family = '"Hanken Grotesk", "Rupee", system-ui, sans-serif';
    D.font.size = 13;
    D.color = C.mist;
    D.borderColor = C.grid;
    D.animation.duration = GC.reduced ? 0 : 900;
    D.animation.easing = 'easeOutCubic';
    D.maintainAspectRatio = false;
    D.plugins.legend.display = false;
    Object.assign(D.plugins.tooltip, {
      backgroundColor: '#16201C', borderColor: 'rgba(242,238,227,.3)', borderWidth: 1, titleColor: C.text, bodyColor: C.mist,
      padding: 10, cornerRadius: 8, displayColors: true, boxWidth: 10, boxHeight: 10, boxPadding: 4,
      titleFont: { family: '"Azeret Mono", monospace', size: 11, weight: '600' }, bodyFont: { size: 13 },
    });
    D.elements.line.borderWidth = 2;
    D.elements.line.tension = 0.25;
    D.elements.point.radius = 0;
    D.elements.point.hoverRadius = 5;
    D.elements.bar.borderRadius = 4;
    D.elements.bar.borderSkipped = 'start';
    D.scale.grid.color = C.grid;
    D.scale.grid.drawTicks = false;
    D.scale.border = { display: false };
    D.scale.ticks.padding = 8;
    D.scale.ticks.color = C.dim;
    D.scale.ticks.font = { family: '"Azeret Mono", monospace', size: 10 };
  };

  /* draw a chart only when it scrolls into view (so its entry animation is seen) */
  GC.lazyChart = function (canvas, make) {
    GC.chartTheme();
    let chart = null;
    const go = () => { if (!chart) chart = make(canvas.getContext('2d')); return chart; };
    if (!('IntersectionObserver' in window) || GC.reduced) return go();
    const io = new IntersectionObserver((es) => { if (es[0].isIntersecting) { go(); io.disconnect(); } }, { rootMargin: '0px 0px -12% 0px' });
    io.observe(canvas);
    return { get chart() { return chart; }, ensure: go };
  };

  /* plugin: write a value label at the end of each bar (selective direct labels) */
  GC.barLabels = (fmt) => ({
    id: 'barLabels',
    afterDatasetsDraw(chart) {
      const { ctx } = chart;
      ctx.save();
      ctx.font = '600 12px "Azeret Mono", "Rupee", monospace';
      ctx.fillStyle = GC.C.text;
      chart.data.datasets.forEach((ds, di) => {
        if (ds.noLabels) return;
        chart.getDatasetMeta(di).data.forEach((bar, i) => {
          const val = ds.data[i];
          if (val == null || Array.isArray(val)) return;
          const horiz = chart.options.indexAxis === 'y';
          ctx.textAlign = horiz ? 'left' : 'center';
          ctx.textBaseline = horiz ? 'middle' : 'bottom';
          ctx.fillText(fmt(val, i, ds), horiz ? bar.x + 8 : bar.x, horiz ? bar.y : bar.y - 6);
        });
      });
      ctx.restore();
    },
  });
})();
