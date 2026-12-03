(() => {
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---------- vessel: balloon treatment loop (home) or the treated vessel (calm, other pages) ---------- */
  const canvas = document.querySelector('canvas.vessel');
  if (canvas) {
    const calm = canvas.dataset.mode === 'calm';
    const ctx = canvas.getContext('2d');
    const LUMEN = '#071530';
    const N = 480;
    const LESION = calm ? 0.64 : 0.62;
    let W = 0, H = 0, R = 0, dpr = 1, pts = [];

    function resize() {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      const r = canvas.getBoundingClientRect();
      W = r.width; H = r.height;
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const mobile = W < 760;
      let cy, A;
      if (calm) {
        R = mobile ? 16 : 24;
        cy = H - (mobile ? 62 : 92); A = mobile ? 9 : 18;
      } else {
        R = Math.max(26, Math.min(H * (mobile ? 0.04 : 0.085), 64));
        cy = mobile ? H - 150 : H * 0.76; A = H * (mobile ? 0.03 : 0.085);
      }
      pts = [];
      for (let i = 0; i <= N; i++) {
        const s = i / N;
        const x = -0.06 * W + s * 1.12 * W;
        const y = cy + A * Math.sin(s * Math.PI * 2 * 0.85 + 0.9) + A * 0.35 * Math.sin(s * Math.PI * 5.2);
        pts.push({ x, y });
      }
      for (let i = 0; i <= N; i++) {
        const a = pts[Math.max(0, i - 1)], b = pts[Math.min(N, i + 1)];
        const dx = b.x - a.x, dy = b.y - a.y, l = Math.hypot(dx, dy) || 1;
        pts[i].tx = dx / l; pts[i].ty = dy / l; pts[i].nx = -dy / l; pts[i].ny = dx / l;
      }
    }

    const at = (s) => pts[Math.max(0, Math.min(N, Math.round(s * N)))];
    const bump = (s) => { const d = (s - LESION) / 0.045; return Math.exp(-d * d); };

    function strokeRange(s0, s1, width, style) {
      const i0 = Math.max(0, Math.round(s0 * N)), i1 = Math.min(N, Math.round(s1 * N));
      if (i1 <= i0) return;
      ctx.beginPath(); ctx.moveTo(pts[i0].x, pts[i0].y);
      for (let i = i0 + 1; i <= i1; i++) ctx.lineTo(pts[i].x, pts[i].y);
      ctx.lineWidth = width; ctx.strokeStyle = style; ctx.stroke();
    }

    // flowing cells
    const cells = Array.from({ length: calm ? 34 : 46 }, () => ({ s: Math.random(), o: Math.random() * 1.6 - 0.8, v: 0.03 + Math.random() * 0.03, r: (calm ? 1.4 : 2) + Math.random() * (calm ? 1.6 : 2.5) }));
    // drug particles in flight and on the wall
    let flying = [], stuck = [];
    const deposit = (spread) => ({ s: LESION + (Math.random() - 0.5) * spread, side: Math.random() < 0.5 ? -1 : 1, life: 1, ph: Math.random() * Math.PI * 2 });
    if (calm) for (let k = 0; k < 110; k++) stuck.push(deposit(0.14));
    else if (reduce) for (let k = 0; k < 160; k++) stuck.push(deposit(0.07));

    // cycle: travel 3.4s, inflate 1.1s, hold 1.6s, deflate 0.9s, withdraw 2.6s, rest 1s
    const T = { travel: 3.4, inflate: 1.1, hold: 1.6, deflate: 0.9, withdraw: 2.6, rest: 1.0 };
    const CYCLE = Object.values(T).reduce((a, b) => a + b, 0);
    const ease = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
    let treated = calm ? 1 : 0, last = performance.now(), clock = 0;

    function state(t) {
      let u = t % CYCLE;
      const B0 = 0.04, B1 = LESION;
      if (u < T.travel) return { s: B0 + (B1 - B0) * ease(u / T.travel), inf: 0, phase: 'travel' };
      if ((u -= T.travel) < T.inflate) return { s: B1, inf: ease(u / T.inflate), phase: 'inflate' };
      if ((u -= T.inflate) < T.hold) return { s: B1, inf: 1, phase: 'hold' };
      if ((u -= T.hold) < T.deflate) return { s: B1, inf: 1 - ease(u / T.deflate), phase: 'deflate' };
      if ((u -= T.deflate) < T.withdraw) return { s: B1 - (B1 - B0 + 0.1) * ease(u / T.withdraw), inf: 0, phase: 'withdraw' };
      return { s: -0.1, inf: 0, phase: 'rest' };
    }

    function frame(now) {
      const dt = Math.min(0.05, (now - last) / 1000); last = now; clock += dt;
      let st = null;
      if (!calm) {
        st = reduce ? { s: LESION, inf: 1, phase: 'hold' } : state(clock);
        if (reduce) treated = 1;
        else if (st.phase === 'inflate' || st.phase === 'hold') treated = Math.min(1, treated + dt * 0.55);
        else if (st.phase === 'rest') treated = Math.max(0, treated - dt * 1.2);
      }

      ctx.clearRect(0, 0, W, H);

      // vessel glow + wall
      ctx.save();
      ctx.shadowColor = 'rgba(23,173,222,0.45)'; ctx.shadowBlur = calm ? 26 : 40;
      const g = ctx.createLinearGradient(0, 0, W, 0);
      g.addColorStop(0, 'rgba(174,0,129,0.55)'); g.addColorStop(0.45, 'rgba(23,173,222,0.6)'); g.addColorStop(1, 'rgba(3,73,143,0.6)');
      strokeRange(0, 1, 2 * R + (calm ? 10 : 16), g);
      ctx.restore();
      strokeRange(0, 1, 2 * R + 4, 'rgba(255,255,255,0.10)');
      strokeRange(0, 1, 2 * R, LUMEN);

      // plaque narrowing at the lesion, opened as treatment proceeds
      const depth = R * 0.62 * (1 - 0.7 * treated);
      ctx.fillStyle = 'rgba(122,96,150,0.85)';
      for (let i = Math.round((LESION - 0.09) * N); i <= Math.round((LESION + 0.09) * N); i++) {
        const p = pts[i], d = depth * bump(i / N);
        if (d < 0.6) continue;
        for (const side of [1, -1]) {
          ctx.beginPath();
          ctx.arc(p.x + p.nx * side * (R - d / 2), p.y + p.ny * side * (R - d / 2), d / 2, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // blood cells
      for (const c of cells) {
        if (!reduce) c.s += c.v * dt * (1 - 0.6 * bump(c.s) * (1 - treated));
        if (c.s > 1) { c.s = 0; c.o = Math.random() * 1.6 - 0.8; }
        const p = at(c.s), lim = (R - depth * bump(c.s) - 4) / R;
        const o = Math.max(-lim, Math.min(lim, c.o));
        ctx.beginPath();
        ctx.ellipse(p.x + p.nx * o * R * 0.85, p.y + p.ny * o * R * 0.85, c.r * 1.6, c.r, Math.atan2(p.ty, p.tx), 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(214,80,140,0.35)'; ctx.fill();
      }

      // drug that has reached the wall; on calm pages it stays and pulses
      ctx.save(); ctx.globalCompositeOperation = 'lighter';
      if (!calm) stuck = stuck.filter((d) => (d.life -= dt * 0.12) > 0);
      const glow = calm ? 5 : 7;
      for (const d of stuck) {
        const p = at(d.s), off = R - 3 - depth * bump(d.s) * 0.2;
        const x = p.x + p.nx * d.side * off, y = p.y + p.ny * d.side * off;
        const a = calm ? 0.32 + 0.24 * Math.sin(clock * 1.3 + d.ph) : 0.9 * d.life;
        const rg = ctx.createRadialGradient(x, y, 0, x, y, glow);
        rg.addColorStop(0, `rgba(255,120,220,${a})`); rg.addColorStop(1, 'rgba(255,120,220,0)');
        ctx.fillStyle = rg; ctx.beginPath(); ctx.arc(x, y, glow, 0, Math.PI * 2); ctx.fill();
      }
      ctx.restore();

      // guidewire, shaft, balloon (home only)
      if (st) {
        const L = 0.075, tip = st.s + L / 2;
        strokeRange(0, Math.min(1, tip + 0.07), 1.6, 'rgba(200,214,232,0.75)');
        if (st.s > -0.05) {
          strokeRange(0, Math.max(0, st.s - L / 2), 6, '#7a5bb5');
          const wMin = 7, wMax = 2 * (R - 2);
          const w = wMin + (wMax - wMin) * st.inf;
          ctx.save(); ctx.lineCap = 'round';
          ctx.shadowColor = 'rgba(174,0,129,0.6)'; ctx.shadowBlur = 18 * st.inf;
          strokeRange(st.s - L / 2, st.s + L / 2, w, 'rgba(225,236,250,0.92)');
          ctx.restore();
          ctx.save(); ctx.lineCap = 'round';
          const bg = ctx.createLinearGradient(at(st.s - L / 2).x, 0, at(st.s + L / 2).x, 0);
          bg.addColorStop(0, 'rgba(174,0,129,0.35)'); bg.addColorStop(1, 'rgba(23,173,222,0.35)');
          strokeRange(st.s - L / 2, st.s + L / 2, w * 0.55, bg);
          ctx.restore();
          strokeRange(st.s + L / 2, st.s + L / 2 + 0.012, 3.5, '#ae0081');

          // release drug while inflated
          if (!reduce && st.phase === 'hold' && flying.length < 260) {
            for (let k = 0; k < 5; k++) {
              flying.push({ s: st.s + (Math.random() - 0.5) * L * 0.9, side: Math.random() < 0.5 ? -1 : 1, r: w / 2, v: 18 + Math.random() * 26 });
            }
          }
        }
      }

      // drug in flight
      ctx.save(); ctx.globalCompositeOperation = 'lighter';
      flying = flying.filter((d) => {
        d.r += d.v * dt;
        const p = at(d.s), x = p.x + p.nx * d.side * d.r, y = p.y + p.ny * d.side * d.r;
        ctx.fillStyle = 'rgba(255,140,230,0.9)'; ctx.beginPath(); ctx.arc(x, y, 1.8, 0, Math.PI * 2); ctx.fill();
        if (d.r >= R - 3) { if (stuck.length < 420) stuck.push({ s: d.s, side: d.side, life: 1, ph: 0 }); return false; }
        return true;
      });
      ctx.restore();
    }

    // run only while the canvas is on screen
    let running = false, visible = true;
    const loop = (now) => { frame(now); if (visible && !reduce) requestAnimationFrame(loop); else running = false; };
    const start = () => { if (running) return; running = true; last = performance.now(); requestAnimationFrame(loop); };
    resize();
    window.addEventListener('resize', () => { resize(); if (reduce) requestAnimationFrame(frame); });
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) start(); }).observe(canvas);
    }
    start();
  }

  /* ---------- home hero: rendered balloon treatment loop ---------- */
  const video = document.querySelector('video.hero-video');
  if (video) {
    if (reduce) {
      video.poster = video.dataset.still;
    } else {
      const play = () => { const p = video.play(); if (p) p.catch(() => {}); };
      if ('IntersectionObserver' in window) {
        new IntersectionObserver(([e]) => { if (e.isIntersecting) play(); else video.pause(); }).observe(video);
      } else {
        play();
      }
    }
  }

  /* ---------- mobile menu ---------- */
  const toggle = document.querySelector('.menu-toggle');
  if (toggle) {
    const setOpen = (open) => {
      document.body.classList.toggle('nav-open', open);
      toggle.setAttribute('aria-expanded', String(open));
    };
    toggle.addEventListener('click', () => setOpen(toggle.getAttribute('aria-expanded') !== 'true'));
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') setOpen(false); });
    document.querySelectorAll('.site-nav a').forEach((a) => a.addEventListener('click', () => setOpen(false)));
    window.matchMedia('(min-width: 981px)').addEventListener('change', (e) => { if (e.matches) setOpen(false); });
  }

  /* ---------- reveal on scroll ---------- */
  document.querySelectorAll('.band .wrap > *, .card, .need, .statement, .cols-2 > article, .cols-3 > article, .highlights li, .need-list li, .news-item').forEach((e) => e.classList.add('reveal'));
  const els = document.querySelectorAll('.reveal');
  if (reduce || !('IntersectionObserver' in window)) {
    els.forEach((e) => e.classList.add('in'));
  } else {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
    }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
    els.forEach((e) => io.observe(e));
  }

  /* ---------- counters ---------- */
  document.querySelectorAll('[data-count]').forEach((el) => {
    const target = +el.dataset.count;
    if (reduce || !('IntersectionObserver' in window)) { el.textContent = target; return; }
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      const t0 = performance.now();
      const step = (t) => {
        const k = Math.min(1, (t - t0) / 1200);
        el.textContent = Math.round(target * (1 - Math.pow(1 - k, 3)));
        if (k < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
    io.observe(el);
  });

  /* ---------- card glow follows pointer ---------- */
  document.querySelectorAll('.card, .glass').forEach((c) => {
    c.addEventListener('pointermove', (e) => {
      const r = c.getBoundingClientRect();
      c.style.setProperty('--mx', `${e.clientX - r.left}px`);
      c.style.setProperty('--my', `${e.clientY - r.top}px`);
    });
  });

  /* ---------- header state ---------- */
  const header = document.querySelector('.site-header');
  const onScroll = () => header.classList.toggle('scrolled', window.scrollY > 40);
  onScroll(); window.addEventListener('scroll', onScroll, { passive: true });
})();
