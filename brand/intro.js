/* Opening screen for the Ground Station and Vision: a turning galaxy, press the MARS logo to go in.
   Only a cover: the app loads and runs under it, and nothing of this is left once it closes.
   <script src="/intro.js" data-color="#9D2EF7" data-logo="/logo.png" data-name="Vision"></script> */
(() => {
  window.closeIntro = () => {};
  const { color = "#9D2EF7", logo = "/logo.png", name = "the app" } = document.currentScript.dataset;
  try { if (sessionStorage.getItem("intro")) return; sessionStorage.setItem("intro", "1"); } catch { /* no storage: it shows on every load */ }

  const LEAVE = 900, TAU = Math.PI * 2, still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const root = document.createElement("div"), $ = s => root.querySelector(s);
  let raf = 0, wait = 0, timer = 0, last = 0, angle = 0, leftAt = 0, closed = false, tilt = "", twinkles = [], stars = [];

  // ---- closing ----
  function finish() {
    if (closed) return;
    closed = true;
    cancelAnimationFrame(raf); clearTimeout(wait); clearTimeout(timer);
    removeEventListener("resize", layout);
    if (!held) dropKeys();
    root.remove();   // the focus goes back to the document with it
    document.body.inert = false;
  }
  function leave() {
    if (leftAt || closed) return;
    leftAt = performance.now();
    root.classList.add("go");
    if (!still) { clearTimeout(wait); cancelAnimationFrame(raf); raf = requestAnimationFrame(frame); }
    timer = setTimeout(finish, still ? 200 : LEAVE);   // a timer, so it also ends in a hidden tab
  }
  window.closeIntro = instant => instant ? finish() : leave();

  // The key that closes this must not also mark a target in the app: swallow it until it is let go.
  let held = "";
  const dropKeys = () => { removeEventListener("keydown", onKey, true); removeEventListener("keyup", onKey, true); };
  function onKey(e) {
    if (closed && e.type === "keydown" && !e.repeat) return dropKeys();   // its keyup got lost, this is a new press
    if (e.type === "keyup" ? e.code !== held : e.ctrlKey || e.metaKey || e.altKey) return;
    e.stopImmediatePropagation();
    if (!/^F\d/.test(e.key)) e.preventDefault();   // F5 and F11 keep working
    if (e.type === "keyup") { held = ""; if (closed) dropKeys(); } else { held = e.code; leave(); }
  }

  // ---- drawing, all of it once ----
  const rnd = (a, b) => a + Math.random() * (b - a), bell = () => (Math.random() + Math.random() + Math.random() - 1.5) / 1.5;
  const hue = () => { const r = Math.random(); return r < .5 ? color : r < .8 ? "#fff" : r < .9 ? "#ffe2bd" : "#c3d3ff"; };
  function puff(c) {   // soft round blob
    const p = document.createElement("canvas"), g = p.getContext("2d"); p.width = p.height = 64;
    const f = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    for (let i = 0; i <= 8; i++) f.addColorStop(i / 8, `rgba(0,0,0,${(1 - i / 8) ** 2})`);
    g.fillStyle = f; g.fillRect(0, 0, 64, 64);
    g.globalCompositeOperation = "source-in"; g.fillStyle = c; g.fillRect(0, 0, 64, 64);
    return p;
  }
  let tint, white, warm;
  const blob = (g, p, x, y, r, a) => { g.globalAlpha = a; g.drawImage(p, x - r, y - r, r * 2, r * 2); };
  const star = (g, x, y, r, a, c) => { g.globalAlpha = a; g.fillStyle = c; g.beginPath(); g.arc(x, y, r, 0, TAU); g.fill(); };

  // Shown as a bitmap: a 2d canvas on the page costs the browser a copy on every frame, even when nothing was drawn.
  function show(sel, w, h, draw) {
    const off = new OffscreenCanvas(w, h), cv = $(sel);
    draw(off.getContext("2d"));
    cv.width = w; cv.height = h;
    cv.getContext("bitmaprenderer").transferFromImageBitmap(off.transferToImageBitmap());
  }
  function drawGalaxy(g, size) {
    const R = size / 2;
    g.translate(R, R); g.globalCompositeOperation = "lighter";
    const arm = (r, k, spread) => {   // a point on spiral arm k, r from 0 (core) to 1 (rim); every third pair is a fainter arm between
      const t = Math.log(r / .08) * 2.8 + (k % 2) * TAU / 2 + (k % 6 > 3 ? 1.5 : 0) + bell() * spread;
      return [Math.cos(t) * r * R, Math.sin(t) * r * R];
    };
    blob(g, tint, 0, 0, R * .98, .22);
    for (let i = 0; i < 900; i++) { const r = rnd(.1, .88); blob(g, tint, ...arm(r, i, .75), R * rnd(.03, .13), .1 * (1.05 - r)); }
    for (let i = 0; i < 420; i++) { const r = rnd(.1, .75); blob(g, i % 5 ? white : warm, ...arm(r, i, .42), R * rnd(.012, .05), .13 * (1 - r)); }
    g.globalCompositeOperation = "destination-out";   // dust lanes along the inner edge of the arms
    for (let i = 0; i < 420; i++) { const r = rnd(.16, .85), [x, y] = arm(r, i, .45), c = Math.cos(.32), z = Math.sin(.32); blob(g, white, x * c - y * z, x * z + y * c, R * rnd(.01, .035), .3); }
    g.globalCompositeOperation = "lighter";
    for (let i = 0; i < 7000; i++) {
      const r = .08 + .9 * Math.random() ** 1.25;
      star(g, ...arm(r, i, i % 4 ? .8 : 3.2), size / 1300 * (.45 + 1.1 * Math.random() ** 3), rnd(.3, 1) * (1.15 - r), hue());
    }
    for (let i = 0; i < 60; i++) { const p = arm(rnd(.2, .92), i, .8), s = size / 1300; blob(g, i % 2 ? tint : white, ...p, s * 7, .6); star(g, ...p, s * 1.4, 1, "#fff"); }
    blob(g, tint, 0, 0, R * .5, .75); blob(g, warm, 0, 0, R * .36, .9);
  }

  function layout() {
    try {
      const w = innerWidth, h = innerHeight;
      sky(0);
      const size = Math.max(w, h) * 1.02, s = $(".mi-galaxy").style;
      s.width = s.height = size + "px"; s.margin = -size / 2 + "px";
      tilt = h > w ? "rotate(-62deg) scaleY(.56)" : "rotate(-20deg) scaleY(.56)";
      turn(1);
    } catch { finish(); }
  }
  const turn = zoom => { $(".mi-galaxy").style.transform = `scale(${zoom}) ${tilt} rotate(${angle}rad)`; };

  // The still background stars; on the way in (t 0..1) the same stars fly out past the logo.
  const dpr = () => Math.min(devicePixelRatio || 1, 1.5);
  const sky = t => show(".mi-sky", innerWidth * dpr() | 0, innerHeight * dpr() | 0, g => {
    const far = Math.hypot(innerWidth, innerHeight) / 2, at = t => far * Math.exp(4 * Math.max(0, t) ** 2);
    g.scale(dpr(), dpr()); g.translate(innerWidth / 2, innerHeight / 2); g.lineCap = "round";
    for (const s of stars) {
      const a = s.r * at(t) + .5, b = s.r * at(t - .07);
      if (b > far) continue;
      g.globalAlpha = s.a; g.strokeStyle = s.c; g.lineWidth = s.w * (1 + 1.5 * t);
      g.beginPath(); g.moveTo(s.x * b, s.y * b); g.lineTo(s.x * a, s.y * a); g.stroke();
    }
  });
  function frame(now) {
    // About 20 pictures a second are plenty while it waits: the laptop is also decoding video. A hidden tab gets none.
    if (leftAt) raf = requestAnimationFrame(frame); else wait = setTimeout(() => { raf = requestAnimationFrame(frame); }, 38);
    try {
      const t = leftAt ? Math.min(1, Math.max(0, now - leftAt) / LEAVE) : 0;
      angle -= Math.min(100, now - last) * (.00003 + .0009 * t); last = now;
      turn(Math.exp(1.9 * t * t));
      if (leftAt) sky(t); else twinkles.forEach((s, i) => { s.style.opacity = .5 + .5 * Math.sin(now / (500 + i * 60) + i * 2); });
    } catch { finish(); }
  }

  try {
    tint = puff(color); white = puff("#fff"); warm = puff("#ffe9d2");
    root.id = "mars-intro";
    root.innerHTML = `<style>
      html:has(#mars-intro:not(.go)) { overflow: hidden; }
      #mars-intro { position: fixed; inset: 0; z-index: 2147483647; overflow: hidden; background: #050409; color: #FFFAFA; font: 16px/1.4 system-ui, sans-serif; text-align: center; user-select: none; touch-action: none; }
      #mars-intro::before { content: ""; position: absolute; inset: 0; opacity: .13; background: radial-gradient(farthest-side, ${color}, transparent); }
      #mars-intro canvas { position: absolute; display: block; } #mars-intro .mi-sky { inset: 0; width: 100%; height: 100%; }
      #mars-intro .mi-galaxy { left: 50%; top: 50%; will-change: transform; }
      #mars-intro i { position: absolute; width: 3px; height: 3px; border-radius: 50%; background: #fff; box-shadow: 0 0 6px 1px ${color}; will-change: opacity; }
      #mars-intro button { all: unset; position: absolute; left: 50%; top: 50%; width: var(--d); height: var(--d); margin: calc(var(--d) / -2); border-radius: 50%; display: grid; place-items: center; cursor: pointer;
        background: #000; font-size: 32px; font-weight: 800; letter-spacing: .08em; box-shadow: 0 0 calc(var(--d) * .1) ${color}, 0 0 calc(var(--d) * .45) ${color}; transition: transform .25s ease-out; }
      #mars-intro { --d: clamp(140px, 25vmin, 230px); }
      #mars-intro button:hover { transform: scale(1.05); } #mars-intro button:active { transform: scale(.97); }
      #mars-intro button:focus-visible { outline: 3px solid #FFFAFA; outline-offset: 7px; }
      #mars-intro button.mi-bare { border: 4px solid ${color}; box-sizing: border-box; }
      #mars-intro img { width: 100%; height: 100%; border-radius: 50%; display: block; pointer-events: none; }
      #mars-intro p { position: absolute; left: 16px; right: 16px; top: calc(50% + var(--d) / 2 + 30px); margin: 0; text-shadow: 0 0 4px #000, 0 0 12px #000, 0 0 24px #000; }
      #mars-intro b { display: block; font-size: 26px; font-weight: 700; margin-bottom: 2px; }
      #mars-intro.go { opacity: 0; transition: opacity .5s ease-in .38s; } #mars-intro.go p, #mars-intro.go i { opacity: 0 !important; transition: opacity .2s; }
      #mars-intro.go .mi-galaxy { opacity: 0; transition: opacity .5s ease-in .2s; }
      #mars-intro.go button { transform: scale(3.4); opacity: 0; outline: 0; transition: transform .7s cubic-bezier(.6, 0, .9, .5), opacity .5s ease-in .1s; }
      @media (prefers-reduced-motion: reduce) { #mars-intro.go { transition: opacity .18s; } #mars-intro.go .mi-galaxy { opacity: 1; } #mars-intro button, #mars-intro.go button { transform: none; opacity: 1; transition: none; } }
      </style><canvas class="mi-sky"></canvas><canvas class="mi-galaxy"></canvas><button type="button"><img alt=""></button><p><b></b>Press the logo to start</p>`;
    const btn = $("button"), img = $("img");
    btn.setAttribute("aria-label", "Open " + name); $("b").textContent = name;
    img.onerror = () => { img.remove(); btn.textContent = "MARS"; btn.classList.add("mi-bare"); };
    img.src = logo;
    btn.onclick = leave;
    if (!still) for (let i = 0; i < 14; i++) {
      const s = document.createElement("i"); s.style.left = rnd(3, 97) + "%"; s.style.top = rnd(3, 97) + "%";
      btn.before(s); twinkles.push(s);
    }
    for (let i = 0; i < 480; i++) { const a = rnd(0, TAU); stars.push({ x: Math.cos(a), y: Math.sin(a), r: Math.sqrt(Math.random()), a: rnd(.2, .9), w: rnd(.7, 1.9), c: hue() }); }
    // Beside <body>, not in it: one inert on the body then covers the app, also the parts not parsed yet.
    document.documentElement.append(root); document.body.inert = true;
    const size = Math.round(Math.min(1500, Math.max(innerWidth, innerHeight, 900) * dpr()));
    show(".mi-galaxy", size, size, g => drawGalaxy(g, size));
    layout();
    addEventListener("resize", layout); addEventListener("keydown", onKey, true); addEventListener("keyup", onKey, true);
    btn.focus({ preventScroll: true, focusVisible: false });
    if (!still) raf = requestAnimationFrame(frame);
  } catch (e) { console.warn("intro skipped", e); finish(); }
})();
