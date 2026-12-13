/* unsaid page interactions */
(() => {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];

  /* ---------- hero title: split into words that rise in ---------- */
  $$('[data-split]').forEach((el) => {
    const words = el.textContent.trim().split(/\s+/);
    el.setAttribute('aria-label', el.textContent.trim());
    el.innerHTML = words.map((w, i) => `<span class="w" aria-hidden="true"><span style="--i:${i}">${w}</span></span>`).join(' ');
  });

  /* ---------- nav ---------- */
  const nav = $('.nav'), menu = $('.nav__menu');
  menu?.addEventListener('click', () => {
    const open = nav.classList.toggle('is-open');
    menu.setAttribute('aria-expanded', String(open));
    menu.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
  });
  $$('.nav__links a').forEach((a) => a.addEventListener('click', () => { nav.classList.remove('is-open'); menu.setAttribute('aria-expanded', 'false'); }));

  /* ---------- copy command ---------- */
  $$('[data-copy]').forEach((b) => b.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(b.dataset.copy); } catch (_) { /* clipboard blocked */ }
    const t = $('.cmd__text', b), was = t.textContent;
    b.classList.add('is-copied'); t.textContent = 'Copied to clipboard';
    setTimeout(() => { b.classList.remove('is-copied'); t.textContent = was; }, 1600);
  }));

  /* ---------- glyph fields ---------- */
  const RAMP = ' .·:-=+*x%#&@0S8$';
  const COLORS = ['#3a3a3a', '#5a3424', '#8a3f1f', '#c4521f', '#ff7a45', '#ffb08a', '#fff1e8'];
  const pointer = { x: -9999, y: -9999 };
  addEventListener('pointermove', (e) => { pointer.x = e.clientX; pointer.y = e.clientY; }, { passive: true });

  class Field {
    constructor(canvas) {
      this.c = canvas; this.ctx = canvas.getContext('2d'); this.mode = canvas.dataset.glyphs;
      this.visible = false; this.seed = Math.random() * 1000;
      this.resize(); new ResizeObserver(() => this.resize()).observe(canvas);
      new IntersectionObserver((es) => { this.visible = es[0].isIntersecting; }).observe(canvas);
    }
    resize() {
      const r = this.c.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 1.5);
      this.w = r.width; this.h = r.height;
      this.c.width = Math.max(1, r.width * dpr); this.c.height = Math.max(1, r.height * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.cw = this.mode === 'hero' ? 15 : 13; this.ch = this.mode === 'hero' ? 18 : 15;
      this.ctx.font = `500 ${this.mode === 'hero' ? 12 : 11}px "Geist Mono", ui-monospace, monospace`;
      this.ctx.textAlign = 'center'; this.ctx.textBaseline = 'middle';
    }
    intensity(x, y, t, px, py) {
      const u = x / this.w, v = y / this.h;
      let k = 0;
      if (this.mode === 'hero') {
        // a slow diagonal band of light plus two drifting blobs, like dawn light through fog
        const band = Math.exp(-Math.pow((u * 0.9 + v - 1.05 - 0.08 * Math.sin(t * 0.25)) / 0.22, 2));
        const b1x = 0.62 + 0.12 * Math.sin(t * 0.21), b1y = 0.62 + 0.1 * Math.cos(t * 0.17);
        const b2x = 0.3 + 0.1 * Math.cos(t * 0.13), b2y = 0.82 + 0.06 * Math.sin(t * 0.19);
        const g1 = Math.exp(-(((u - b1x) ** 2) / 0.05 + ((v - b1y) ** 2) / 0.03));
        const g2 = Math.exp(-(((u - b2x) ** 2) / 0.03 + ((v - b2y) ** 2) / 0.02));
        k = band * 0.26 + g1 * 0.3 + g2 * 0.22;
        k *= clamp((u - 0.18) * 1.4 + (v - 0.2) * 1.2); // keep the words' corner dark
      } else if (this.mode === 'panel') {
        k = Math.pow(v, 2.2) * 1.05 + 0.12 * Math.sin(u * 9 + t * 0.8) * v;
      } else {
        k = Math.pow(v, 1.4) * 0.95 + 0.08 * Math.sin(u * 7 - t * 0.6);
      }
      // the pointer lights the glyphs under it
      const d2 = (x - px) ** 2 + (y - py) ** 2;
      k += Math.exp(-d2 / (this.mode === 'hero' ? 26000 : 9000)) * 0.75;
      return k;
    }
    glow(t) {
      // a soft light under the glyphs, drawn first
      const { ctx, w, h } = this;
      const blobs = this.mode === 'hero'
        ? [[0.62 + 0.12 * Math.sin(t * 0.21), 0.62 + 0.1 * Math.cos(t * 0.17), 0.42, 0.20], [0.3 + 0.1 * Math.cos(t * 0.13), 0.85, 0.3, 0.12], [0.85, 0.35, 0.25, 0.08]]
        : [[0.5 + 0.2 * Math.sin(t * 0.2), 1.05, 0.7, 0.35]];
      for (const [bx, by, br, a] of blobs) {
        const g = ctx.createRadialGradient(bx * w, by * h, 0, bx * w, by * h, br * Math.max(w, h));
        g.addColorStop(0, `rgba(255,122,69,${a})`); g.addColorStop(0.5, `rgba(180,70,30,${a * 0.4})`); g.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
      }
    }
    draw(t) {
      const { ctx, w, h, cw, ch } = this;
      ctx.clearRect(0, 0, w, h);
      if (this.mode !== 'foot') this.glow(t);
      const r = this.c.getBoundingClientRect(), px = pointer.x - r.left, py = pointer.y - r.top;
      const frame = Math.floor(t * 7);
      for (let y = ch / 2; y < h; y += ch) {
        for (let x = cw / 2; x < w; x += cw) {
          let k = this.intensity(x, y, t, px, py);
          // sparkle: a few cells flicker each frame
          const hsh = Math.sin((x * 12.9898 + y * 78.233 + frame * 0.37 + this.seed)) * 43758.5453;
          const n = hsh - Math.floor(hsh);
          k += (n - 0.5) * 0.18;
          if (k < 0.05) { if (n > 0.86) { ctx.globalAlpha = 0.22; ctx.fillStyle = COLORS[0]; ctx.fillText(n > 0.95 ? '+' : '·', x, y); } continue; }
          const kk = clamp(k);
          const ch2 = RAMP[Math.min(RAMP.length - 1, 1 + Math.floor(Math.min(kk, .8) * (RAMP.length - 5) + n * 4))];
          ctx.globalAlpha = clamp(0.12 + kk * 0.7);
          ctx.fillStyle = COLORS[Math.min(COLORS.length - 1, Math.floor(kk * COLORS.length))];
          ctx.fillText(ch2, x, y);
        }
      }
      ctx.globalAlpha = 1;
    }
  }
  const fields = $$('canvas[data-glyphs]').map((c) => new Field(c));
  if (reduced) {
    document.fonts?.ready.then(() => fields.forEach((f) => f.draw(2)));
    fields.forEach((f) => f.draw(2));
  } else {
    let last = 0;
    const loop = (ms) => {
      requestAnimationFrame(loop);
      if (ms - last < 33) return; // about 30 frames a second is plenty for glyphs
      last = ms;
      const t = ms / 1000;
      for (const f of fields) if (f.visible) f.draw(t);
    };
    requestAnimationFrame(loop);
  }

  /* ---------- terminal scripts (real unsaid output from its README) ---------- */
  const SCRIPTS = [
    [
      ['cmd', 'pip install git+https://github.com/DhruvKhemka1/unsaid'],
      ['out', '<span class="d">Collecting unsaid</span>'],
      ['out', '<span class="ok">Successfully installed unsaid-0.2.0</span>'],
      ['gap'],
      ['cmd', 'unsaid serve --open'],
      ['out', '<span class="d">serving the page at</span> http://127.0.0.1:8765'],
    ],
    [
      ['cmd', 'unsaid "I installed it as you said, and texted it to do the legal thing but it doesn\'t work"'],
      ['out', '<span class="d">Setting:</span> remote  <span class="d">Shared context:</span> medium'],
      ['out', '<span class="d">Clarity:</span> <span class="c">32.2/100</span> (hard to act on)'],
      ['gap'],
      ['out', 'What\'s unsaid:'],
      ['out', '  • <span class="y">"it" ×3</span>          <span class="d">unresolved-reference, 1.59</span>'],
      ['out', '  • <span class="r">"as you said"</span>     <span class="d">back-reference, 1.3</span>'],
      ['out', '  • <span class="t">"the legal thing"</span> <span class="d">vague-object, 1.1</span>'],
      ['gap'],
      ['out', 'Best questions to ask:'],
      ['out', '  1. When you say \'it\', what exactly do you mean?'],
    ],
    [
      ['cmd', 'unsaid "I paid them already" --ask'],
      ['out', 'When you say \'them\', what exactly do you mean?'],
      ['ans', 'Ravi, the plumber'],
      ['out', 'How much did you pay, to whom, and how?'],
      ['ans', '$120 by Venmo'],
      ['gap'],
      ['out', 'Clarified message (<span class="c">19.2</span> → <span class="ok">100.0/100</span>):'],
      ['out', '  I paid <span class="ok">[$120 by Venmo]</span> them <span class="ok">[Ravi, the plumber]</span> already'],
    ],
  ];
  const term = $('[data-term]'), tabs = $$('[data-tab]');
  let runId = 0, currentTab = -1;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function runScript(i) {
    if (!term || i === currentTab) return;
    currentTab = i; const id = ++runId;
    tabs.forEach((t) => t.classList.toggle('on', +t.dataset.tab === i));
    $$('.scard').forEach((c) => c.classList.toggle('is-on', +c.dataset.card === i));
    const lines = SCRIPTS[i];
    if (reduced) {
      term.innerHTML = lines.map(([k, v]) => k === 'cmd' ? `<span class="c">$</span> ${v}` : k === 'ans' ? `<span class="b">&gt;</span> ${v}` : k === 'gap' ? '' : v).join('\n');
      return;
    }
    term.innerHTML = '';
    for (const [kind, text] of lines) {
      if (id !== runId) return;
      const line = document.createElement('div');
      term.append(line);
      if (kind === 'gap') { line.innerHTML = '&nbsp;'; continue; }
      if (kind === 'out') { await sleep(90); line.innerHTML = text; continue; }
      line.innerHTML = kind === 'cmd' ? '<span class="c">$</span> ' : '<span class="b">&gt;</span> ';
      const span = document.createElement('span'); line.append(span);
      const caret = document.createElement('span'); caret.className = 'caret'; line.append(caret);
      await sleep(kind === 'cmd' ? 250 : 400);
      for (const ch of text) { if (id !== runId) return; span.textContent += ch; await sleep(kind === 'cmd' ? 16 : 45); }
      caret.remove(); await sleep(180);
    }
    if (id === runId) { const l = document.createElement('div'); l.innerHTML = '<span class="c">$</span> <span class="caret"></span>'; term.append(l); }
  }
  tabs.forEach((t) => t.addEventListener('click', () => runScript(+t.dataset.tab)));

  /* ---------- statement words ---------- */
  const words = $('[data-words]');
  if (words) words.innerHTML = words.textContent.split(/\s+/).map((w) => `<span class="w">${w}</span>`).join(' ');

  /* ---------- scroll-driven pieces ---------- */
  const prog = (el) => { const r = el.getBoundingClientRect(); return clamp(-r.top / Math.max(1, r.height - innerHeight)); };
  const revealSec = $('[data-scroll="reveal"]'), revealFrame = $('.reveal__frame');
  const howSec = $('[data-scroll="how"]'), stack = $('.stack'), callouts = $$('.callout');
  const stmt = $('[data-scroll="statement"]'), stmtWords = $$('.statement__text .w');
  const cards = $$('.scard'), footWord = $('.foot__word');
  const smooth = (x) => x * x * (3 - 2 * x);
  const desktop = () => innerWidth > 960;

  function onScroll() {
    if (revealSec) {
      const p = reduced ? 1 : prog(revealSec);
      revealFrame.style.setProperty('--p', p.toFixed(3));
      revealSec.classList.toggle('is-b', p > 0.55);
    }
    if (howSec) {
      const p = reduced || !desktop() ? 1 : prog(howSec);
      stack.style.setProperty('--p', smooth(clamp(p * 1.5)).toFixed(3));
      const th = [0.72, 0.52, 0.32, 0.12];
      callouts.forEach((c) => c.classList.toggle('is-on', p >= th[+c.dataset.step]));
    }
    if (stmt) {
      const r = stmt.getBoundingClientRect();
      const p = reduced ? 1 : clamp((innerHeight * 0.75 - r.top) / (r.height * 0.6));
      const on = Math.round(p * stmtWords.length);
      stmtWords.forEach((w, i) => w.classList.toggle('on', i < on));
    }
    if (cards.length) {
      let active = 0;
      cards.forEach((c, i) => { if (c.getBoundingClientRect().top < innerHeight * 0.55) active = i; });
      const setup = $('#setup').getBoundingClientRect();
      if (setup.top < innerHeight * 0.7 && setup.bottom > 0) runScript(active);
    }
    if (footWord) {
      const r = footWord.getBoundingClientRect();
      footWord.style.setProperty('--fp', reduced ? 1 : clamp((innerHeight - r.top) / r.height).toFixed(3));
    }
  }
  let ticking = false;
  addEventListener('scroll', () => { if (!ticking) { ticking = true; requestAnimationFrame(() => { onScroll(); ticking = false; }); } }, { passive: true });
  addEventListener('resize', onScroll);
  onScroll();

  /* ---------- accordions ---------- */
  $$('[data-acc]').forEach((acc) => {
    const single = acc.dataset.acc === 'uses';
    $$('.acc__item', acc).forEach((item) => {
      $('.acc__head', item).addEventListener('click', () => {
        const open = !item.classList.contains('is-open');
        if (single) {
          if (!open) return; // one is always open
          $$('.acc__item', acc).forEach((o) => { o.classList.remove('is-open'); $('.acc__head', o).setAttribute('aria-expanded', 'false'); });
          $$('.pv').forEach((p) => p.classList.toggle('is-on', p.dataset.pv === item.dataset.i));
        }
        item.classList.toggle('is-open', open);
        $('.acc__head', item).setAttribute('aria-expanded', String(open));
      });
    });
  });

  /* ---------- benchmarks: dots fill and numbers count when in view ---------- */
  const bench = $('.bench');
  if (bench) {
    const count = () => $$('[data-count]').forEach((el) => {
      const to = parseFloat(el.dataset.count), t0 = performance.now();
      const step = (ms) => { const k = clamp((ms - t0) / 1200); el.textContent = (to * (1 - (1 - k) ** 3)).toFixed(2); if (k < 1) requestAnimationFrame(step); };
      if (reduced) el.textContent = to.toFixed(2); else requestAnimationFrame(step);
    });
    new IntersectionObserver((es, io) => { if (es[0].isIntersecting) { bench.classList.add('is-in'); count(); io.disconnect(); } }, { threshold: 0.35 }).observe(bench);
  }

  /* ---------- marquee: duplicate the cards for a seamless loop ---------- */
  $$('.marquee__track').forEach((t) => { t.innerHTML += t.innerHTML.replace(/<div class="mcard"/g, '<div class="mcard" aria-hidden="true"'); });
})();

/* =====================================================================
   orb, funnel, odometer, auto-advancing tabs
   ===================================================================== */
(() => {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const ptr = { x: -9999, y: -9999 };
  addEventListener('pointermove', (e) => { ptr.x = e.clientX; ptr.y = e.clientY; }, { passive: true });
  const fit = (c) => {
    const r = c.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 2);
    c.width = Math.max(1, r.width * dpr); c.height = Math.max(1, r.height * dpr);
    const ctx = c.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w: r.width, h: r.height };
  };
  const seen = (el) => { const o = { v: false }; new IntersectionObserver((es) => { o.v = es[0].isIntersecting; }).observe(el); return o; };

  /* ---------- the orb: a breathing dot-sphere that leans toward the pointer ---------- */
  const orbC = $('[data-orb]');
  if (orbC) {
    let S = fit(orbC); new ResizeObserver(() => { S = fit(orbC); }).observe(orbC);
    const vis = seen(orbC);
    const N = innerWidth < 700 ? 2200 : 4200, pts = [];
    const golden = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < N; i++) {
      const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), th = golden * i;
      pts.push([Math.cos(th) * r, y, Math.sin(th) * r]);
    }
    // warm iridescence: gold to orange to rose to deep magenta
    const stops = [[255, 214, 120], [255, 122, 69], [255, 61, 110], [176, 38, 140], [90, 40, 160]];
    const col = (k) => { k = clamp(k) * (stops.length - 1); const i = Math.min(stops.length - 2, Math.floor(k)), f = k - i, a = stops[i], b = stops[i + 1];
      return `rgb(${a[0] + (b[0] - a[0]) * f | 0},${a[1] + (b[1] - a[1]) * f | 0},${a[2] + (b[2] - a[2]) * f | 0})`; };
    let lx = 0, ly = 0;
    const draw = (t) => {
      const { ctx, w, h } = S; ctx.clearRect(0, 0, w, h);
      const narrow = innerWidth <= 960;
      const cx = narrow ? w / 2 : w * 0.5, cy = narrow ? h * 0.55 : h * 0.54, R = Math.min(w, h) * (narrow ? 0.32 : 0.34);
      const r = orbC.getBoundingClientRect();
      const tx = clamp((ptr.x - r.left - cx) / (w * 0.5), -1, 1), ty = clamp((ptr.y - r.top - cy) / (h * 0.5), -1, 1);
      lx += (tx - lx) * 0.05; ly += (ty - ly) * 0.05;
      const ay = t * 0.18 + lx * 0.6, ax = 0.35 + ly * 0.4;
      const ca = Math.cos(ay), sa = Math.sin(ay), cb = Math.cos(ax), sb = Math.sin(ax);
      // soft light behind it
      const g = ctx.createRadialGradient(cx, cy, R * 0.2, cx, cy, R * 2.1);
      g.addColorStop(0, 'rgba(255,90,80,.35)'); g.addColorStop(.5, 'rgba(160,40,120,.12)'); g.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
      for (const [x0, y0, z0] of pts) {
        // a slow lumpy surface: three travelling waves
        const n = Math.sin(x0 * 3.1 + t * 0.9) * 0.08 + Math.sin(y0 * 4.3 - t * 0.7) * 0.07 + Math.sin(z0 * 3.7 + t * 1.1 + x0 * 2) * 0.06;
        // the surface bulges where the pointer points
        const bulge = Math.max(0, x0 * lx + -y0 * ly) * 0.12;
        const k = 1 + n + bulge;
        let x = x0 * k, y = y0 * k, z = z0 * k;
        const x1 = x * ca - z * sa, z1 = x * sa + z * ca;
        const y1 = y * cb - z1 * sb, z2 = y * sb + z1 * cb;
        const persp = 2.6 / (2.6 + z2);
        const px = cx + x1 * R * persp, py = cy + y1 * R * persp;
        const front = (z2 + 1.2) / 2.4; // 0 back .. 1 front
        ctx.globalAlpha = 0.25 + front * 0.75;
        ctx.fillStyle = col(0.15 + (y1 + 1) * 0.32 + n * 1.5 + (1 - front) * 0.25);
        const s = (1.3 + front * 2.1) * persp;
        ctx.fillRect(px - s / 2, py - s / 2, s, s);
      }
      ctx.globalAlpha = 1;
    };
    if (reduced) draw(1.5);
    else { const loop = (ms) => { requestAnimationFrame(loop); if (vis.v) draw(ms / 1000); }; requestAnimationFrame(loop); }
  }

  /* ---------- the funnel: a grid wormhole that messages drift into ---------- */
  const fun = $('[data-scroll="funnel"]'), fc = $('[data-funnel]');
  if (fun && fc) {
    let S = fit(fc); new ResizeObserver(() => { S = fit(fc); }).observe(fc);
    const vis = seen(fc), chips = $$('.chip', fun), lcd = $('[data-lcd]');
    let speed = 1, lastY = scrollY;
    addEventListener('scroll', () => { speed = clamp(1 + Math.abs(scrollY - lastY) * 0.05, 1, 5); lastY = scrollY; }, { passive: true });
    const geo = (w, h) => ({ cx: w / 2, cy: h * 0.44, R: Math.min(w * 0.62, h * 0.95) });
    const core = $('.funnel__core', fun);
    // a point on the funnel at depth z (1 rim .. 0 throat) and angle a
    const at = (G, z, a) => {
      const r = G.R * (0.05 + 0.95 * Math.pow(z, 1.6));
      const drop = (1 - Math.pow(z, 0.45)) * G.R * 0.42;
      return [G.cx + Math.cos(a) * r, G.cy + Math.sin(a) * r * 0.4 + drop, r];
    };
    let phase = 0, prev = 0;
    const draw = (t) => {
      const { ctx, w, h } = S; ctx.clearRect(0, 0, w, h);
      const G = geo(w, h);
      const dt = Math.min(0.05, t - prev); prev = t; phase += dt * 0.05 * speed; speed += (1 - speed) * 0.04;
      // rings flowing inward
      for (let i = 0; i < 22; i++) {
        const z = ((i / 22) + (1 - (phase % (1 / 22)) * 22) / 22) % 1;
        const rr = G.R * (0.05 + 0.95 * Math.pow(z, 1.6));
        const [, y] = at(G, z, Math.PI / 2);
        ctx.beginPath();
        ctx.ellipse(G.cx, y - rr * 0.4, rr, rr * 0.4, 0, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(255,255,255,${0.04 + Math.pow(z, 1.2) * 0.3 * (1 - z * 0.4)})`;
        ctx.lineWidth = 1; ctx.stroke();
      }
      // spokes
      for (let j = 0; j < 36; j++) {
        const a = (j / 36) * Math.PI * 2 + t * 0.03;
        ctx.beginPath();
        for (let k = 0; k <= 24; k++) { const z = k / 24, [x, y] = at(G, z, a); k ? ctx.lineTo(x, y) : ctx.moveTo(x, y); }
        const grad = ctx.createLinearGradient(G.cx, G.cy + G.R * 0.42, G.cx + Math.cos(a) * G.R, G.cy + Math.sin(a) * G.R * 0.4);
        grad.addColorStop(0, 'rgba(255,122,69,.35)'); grad.addColorStop(.35, 'rgba(255,255,255,.18)'); grad.addColorStop(1, 'rgba(255,255,255,0)');
        ctx.strokeStyle = grad; ctx.stroke();
      }
      // a glow in the throat
      const g = ctx.createRadialGradient(G.cx, G.cy + G.R * 0.4, 0, G.cx, G.cy + G.R * 0.4, G.R * 0.3);
      g.addColorStop(0, 'rgba(255,122,69,.45)'); g.addColorStop(.4, 'rgba(255,61,110,.12)'); g.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
      { const [, ty, tr] = at(G, 0.02, Math.PI / 2); core.style.left = G.cx + 'px'; core.style.top = (ty - tr * 0.4) + 'px'; }
      // chips spiral in
      chips.forEach((c) => {
        const a0 = parseFloat(c.style.getPropertyValue('--a')) * Math.PI * 2, d = parseFloat(c.style.getPropertyValue('--d'));
        const q = (phase * 1.6 + d) % 1, z = 1 - q * 0.95;
        const [x, y] = at(G, Math.max(0.05, z * 0.85), a0 + q * 2.2);
        const s = 0.35 + 0.75 * Math.pow(z, 0.8);
        c.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%) scale(${s.toFixed(3)})`;
        c.style.opacity = clamp(Math.min(q * 6, (z - 0.1) * 3.5)).toFixed(3);
        c.style.zIndex = String(Math.round(z * 10));
      });
    };
    const onScroll = () => {
      const r = fun.getBoundingClientRect();
      const p = clamp(-r.top / Math.max(1, r.height - innerHeight));
      const v = reduced ? 100 : 19.2 + (100 - 19.2) * clamp(p * 1.25);
      lcd.textContent = v.toFixed(1).padStart(5, '0');
      fun.classList.toggle('is-clear', v >= 99.9);
    };
    addEventListener('scroll', onScroll, { passive: true }); onScroll();
    if (reduced) draw(0);
    else { const loop = (ms) => { requestAnimationFrame(loop); if (vis.v) draw(ms / 1000); }; requestAnimationFrame(loop); }
  }

  /* ---------- odometer numbers roll into place ---------- */
  $$('[data-odo]').forEach((el) => {
    const digits = String(el.dataset.odo).split('');
    el.setAttribute('aria-label', el.dataset.odo);
    el.innerHTML = digits.map(() => `<span class="odo__col" aria-hidden="true"><span>${Array.from({ length: 20 }, (_, i) => `<i>${i % 10}</i>`).join('')}</span></span>`).join('');
    const cols = $$('.odo__col > span', el);
    const roll = () => cols.forEach((c, i) => {
      const d = +digits[i];
      c.style.transitionDelay = `${i * 120}ms`;
      c.style.transform = `translateY(-${(10 + d)}em)`; // spin past a full round, land on the digit
    });
    if (reduced) { cols.forEach((c, i) => { c.style.transition = 'none'; c.style.transform = `translateY(-${digits[i]}em)`; }); return; }
    new IntersectionObserver((es, io) => { if (es[0].isIntersecting) { roll(); io.disconnect(); } }, { threshold: 0.6 }).observe(el);
  });

  /* ---------- tabs that advance on their own ---------- */
  const modes = $('.modes');
  if (modes) {
    const tabs = $$('.mtab', modes), copies = $$('.mcopy', modes), pvs = $$('.pv', modes), pause = $('.modes__pause', modes);
    const MS = 7000; modes.style.setProperty('--tab-ms', MS + 'ms');
    let cur = 0, timer = 0, left = MS, startedAt = 0, paused = false, inView = false;
    const show = (i) => {
      cur = i;
      tabs.forEach((t, k) => { t.classList.toggle('is-on', k === i); t.setAttribute('aria-selected', String(k === i)); });
      copies.forEach((c) => c.classList.toggle('is-on', +c.dataset.mc === i));
      pvs.forEach((p) => p.classList.toggle('is-on', +p.dataset.pv === i));
      // restart the bar's fill
      const bar = $('.mtab__bar', tabs[i]); bar.style.display = 'none'; void bar.offsetWidth; bar.style.display = '';
      left = MS; schedule();
    };
    const schedule = () => {
      clearTimeout(timer);
      if (reduced || paused || !inView) return;
      startedAt = performance.now();
      timer = setTimeout(() => show((cur + 1) % tabs.length), left);
    };
    const hold = () => { clearTimeout(timer); left = Math.max(0, left - (performance.now() - startedAt)); };
    tabs.forEach((t, i) => t.addEventListener('click', () => show(i)));
    pause.addEventListener('click', () => {
      paused = !paused; modes.classList.toggle('is-paused', paused);
      pause.textContent = paused ? 'Play' : 'Pause'; pause.setAttribute('aria-pressed', String(paused));
      paused ? hold() : schedule();
    });
    if (reduced) { modes.classList.add('is-static'); pause.hidden = true; }
    new IntersectionObserver((es) => {
      const was = inView; inView = es[0].isIntersecting;
      if (inView && !was) { modes.classList.remove('is-paused'); if (!paused) schedule(); }
      if (!inView && was) { hold(); modes.classList.add('is-paused'); }
    }, { threshold: 0.3 }).observe(modes);
  }
})();
