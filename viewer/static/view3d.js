/* view3d.js - the "3D" view of photos (vanilla JS, no libraries).
   - 3 or more photos of one object: a ring you turn by dragging (CSS 3D).
   - 2 photos: one card that flips like a coin (the same code with a ring of two).
   - 1 photo: the photo is bent a little by a depth map (WebGL), so it can be tilted about 25 degrees.
     Nothing is invented: the sides that were never photographed stay unseen.
   Uses the helpers of app.js (el, gone, clamp, reduced).  Loaded after app.js. */
const View3D = (() => {
  const rad = (d) => d * Math.PI / 180;
  const mod = (a, n) => ((a % n) + n) % n;
  const shortest = (d) => ((d + 540) % 360) - 180;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  /* ---------- the 2D | 3D switch */
  function makeSwitch(onChange) {
    const b2 = el("button", { type: "button", text: "2D", "aria-pressed": "true", title: "Flat photo: move, zoom, rotate, search a part" });
    const b3 = el("button", { type: "button", text: "3D", "aria-pressed": "false", title: "Turn the photos in 3D" });
    const box = el("div", { class: "seg v3sw", role: "group", "aria-label": "Flat or 3D view" }, b2, b3);
    const set = (on) => { b2.setAttribute("aria-pressed", String(!on)); b3.setAttribute("aria-pressed", String(on)); };
    b2.addEventListener("click", () => { set(false); onChange(false); });
    b3.addEventListener("click", () => { set(true); onChange(true); });
    box.set = set;
    return box;
  }

  /* ---------- depth layers of one photo from the server (it may first have to get the model ready) */
  async function depthFor(item, onWait, alive) {
    let blob = item.blob || null;
    for (let tries = 0; tries < 160 && alive(); tries++) {
      let r;
      if (item.row !== undefined && item.row !== null) r = await fetch("/api/depth/" + item.row + "?w=800");
      else {
        if (!blob) blob = await (await fetch(item.src)).blob();
        r = await fetch("/api/depth", { method: "POST", headers: { "Content-Type": blob.type || "application/octet-stream" }, body: blob });
      }
      if (r.status === 202) { onWait(); await wait(1400); continue; }
      const d = await r.json();
      if (!r.ok || d.error) throw new Error(d.error || "The depth could not be made.");
      return d;
    }
    return null;
  }

  /* ---------- several photos: a ring (two photos: a coin) */
  function ring(host, items, active, onTurn) {
    const N = items.length, step = 360 / N, coin = N === 2;
    const scene = el("div", { class: "v3-scene" }), rg = el("div", { class: "v3-ring" });
    scene.append(rg);
    const cards = items.map((it, i) => {
      const img = gone(el("img", { src: it.src, alt: "Photo " + (i + 1), draggable: "false" }));
      return el("div", { class: "v3-card" + (coin ? " coin" : ""), "data-i": i }, img, el("span", { class: "v3-tag", text: coin ? "View " + (i + 1) : String(i + 1) }));
    });
    cards.forEach((c) => rg.append(c));
    const chips = el("div", { class: "v3-chips" }, items.map((_, i) => el("button", { type: "button", class: "v3-chip", "aria-label": "Photo " + (i + 1), text: coin ? "View " + (i + 1) : String(i + 1) })));
    const hint = el("p", { class: "v3-hint", text: coin ? "Drag to flip, or use the arrow keys" : "Drag to turn, or click a photo" });
    host.append(scene, N <= 14 ? chips : null, hint);
    setTimeout(() => hint.classList.add("gone"), 6000);

    let ang = active * step, target = ang, R = 0, cw = 120, idx = active, raf = 0, drag = null;
    function layout() {
      const W = host.clientWidth || 400, H = host.clientHeight || 400;
      const ch = Math.round(H * (coin ? 0.74 : 0.62)); cw = Math.round(Math.min(W * (coin ? 0.72 : 0.38), ch * 0.8));
      R = coin ? 0 : Math.round(Math.max(cw * 1.25, cw / (2 * Math.tan(Math.PI / N)) * 1.6));
      scene.style.perspective = Math.round(Math.max(900, (R + cw) * 2.6)) + "px";
      cards.forEach((c, i) => {
        c.style.width = cw + "px"; c.style.height = ch + "px"; c.style.margin = (-ch / 2 - (coin ? 0 : 14)) + "px 0 0 " + (-cw / 2) + "px";
        c.style.transform = "rotateY(" + (i * step) + "deg) translateZ(" + R + "px)";
      });
      apply();
    }
    function apply() {
      rg.style.transform = "translateZ(" + (-R) + "px) rotateY(" + (-ang) + "deg)";
      if (!coin) cards.forEach((c, i) => { const f = (Math.cos(rad(shortest(i * step - ang))) + 1) / 2; c.style.opacity = (0.3 + 0.7 * f).toFixed(2); c.style.filter = "brightness(" + (0.5 + 0.5 * f).toFixed(2) + ")"; });
    }
    function settle(i) {
      const j = mod(Math.round(i), N);
      if (j !== idx) { idx = j; chips.childNodes.forEach((c, k) => c.classList.toggle("on", k === j)); onTurn && onTurn(j); }
    }
    function tick() {
      raf = 0;
      const d = target - ang;
      if (Math.abs(d) < 0.04 || reduced()) ang = target; else { ang += d * 0.16; raf = requestAnimationFrame(tick); }
      apply(); settle(target / step);
    }
    const run = () => { if (!raf) raf = requestAnimationFrame(tick); };
    function go(i, snap) { target = ang + shortest(i * step - ang); if (snap) ang = target; run(); settle(i); }
    chips.childNodes.forEach((c, k) => c.addEventListener("click", () => go(k)));
    chips.childNodes.forEach((c, k) => c.classList.toggle("on", k === active));

    const dpp = coin ? 0.55 : 0.32;                                   // degrees of turn per pixel dragged
    scene.addEventListener("pointerdown", (e) => {
      try { scene.setPointerCapture(e.pointerId); } catch (_) { /* synthetic */ }
      drag = { x: e.clientX, a0: ang, lastX: e.clientX, lastT: performance.now(), v: 0, moved: false, tgt: e.target.closest(".v3-card") };
      cancelAnimationFrame(raf); raf = 0; hint.classList.add("gone");
    });
    scene.addEventListener("pointermove", (e) => {
      if (!drag) return;
      if (Math.abs(e.clientX - drag.x) > 4) drag.moved = true;
      ang = drag.a0 - (e.clientX - drag.x) * dpp; target = ang;
      const t = performance.now(), dt = Math.max(1, t - drag.lastT); drag.v = 0.8 * drag.v + 0.2 * (-(e.clientX - drag.lastX) * dpp / dt); drag.lastX = e.clientX; drag.lastT = t;
      apply();
    });
    const end = (e) => {
      if (!drag) return;
      const d = drag; drag = null;
      if (!d.moved) { if (d.tgt) go(Number(d.tgt.dataset.i)); else go(idx); return; }
      const lim = step * 1.4, kick = clamp(d.v * 160, -lim, lim);
      target = Math.round((ang + kick) / step) * step; run();
    };
    scene.addEventListener("pointerup", end); scene.addEventListener("pointercancel", end);
    host.tabIndex = 0;
    host.addEventListener("keydown", (e) => { if (e.key === "ArrowLeft") { e.preventDefault(); go(idx - 1); } else if (e.key === "ArrowRight") { e.preventDefault(); go(idx + 1); } });
    const ro = new ResizeObserver(layout); ro.observe(host);
    layout();
    return { go: (i) => go(i), step: (d) => go(idx + d), index: () => idx, destroy() { cancelAnimationFrame(raf); ro.disconnect(); } };
  }

  /* ---------- one photo: bent by its depth map and tilted (WebGL; a flat tilt if WebGL is not there) */
  const VS = "attribute vec2 p;uniform mat4 M;uniform vec2 sc;uniform float S,Z0,useD;uniform sampler2D D;varying vec2 uv;" +
    "void main(){uv=p*.5+.5;float d=useD>.5?texture2D(D,vec2(uv.x,1.-uv.y)).r:0.;gl_Position=M*vec4(p.x*sc.x,p.y*sc.y,(d-.35)*S+Z0,1.);}";
  const FS = "precision mediump float;varying vec2 uv;uniform sampler2D T;void main(){gl_FragColor=texture2D(T,vec2(uv.x,1.-uv.y));}";
  const mul = (A, B) => { const o = new Array(16).fill(0); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += A[k * 4 + r] * B[c * 4 + k]; return o; };
  const loadImg = (src) => new Promise((res, rej) => { const im = new Image(); im.onload = () => res(im); im.onerror = () => rej(new Error("The photo could not be opened.")); im.src = src; });

  function tilt(host, item, note) {
    const cv = el("canvas", { class: "v3-gl", "aria-label": "The photo, bent by its depth. Drag to tilt." });
    const hint = el("p", { class: "v3-hint", text: "Drag to tilt · double-click to reset" });
    const pill = el("p", { class: "v3-note", hidden: true });
    host.append(cv, hint, pill);
    setTimeout(() => hint.classList.add("gone"), 6000);
    let alive = true, raf = 0;
    const say = (t, long) => { pill.hidden = !t; pill.textContent = t || ""; pill.title = long || ""; };
    const gl = cv.getContext("webgl", { alpha: true, premultipliedAlpha: false, antialias: true });
    const st = { yaw: 0, pit: 0, sway: true, t0: performance.now(), asp: 0.75, layers: false, vtf: false };

    if (!gl) return flat(host, cv, item, hint, say, () => alive, (v) => { alive = v; });

    const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o)); return o; };
    const pr = gl.createProgram(); gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(pr); gl.useProgram(pr);
    st.vtf = gl.getParameter(gl.MAX_VERTEX_TEXTURE_IMAGE_UNITS) > 0;
    const G = 130, pos = [], idx = [];
    for (let j = 0; j <= G; j++) for (let i = 0; i <= G; i++) pos.push(i / G * 2 - 1, j / G * 2 - 1);
    for (let j = 0; j < G; j++) for (let i = 0; i < G; i++) { const a = j * (G + 1) + i; idx.push(a, a + 1, a + G + 1, a + 1, a + G + 2, a + G + 1); }
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(pos), gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(idx), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(pr, "p"); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const U = (n) => gl.getUniformLocation(pr, n);
    const tex = [gl.createTexture(), gl.createTexture(), gl.createTexture()];
    const upload = (unit, im) => {
      gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, tex[unit]);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, im);
      for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    };
    gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

    function draw() {
      raf = 0;
      if (!alive || !host.isConnected) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2), W = Math.max(2, Math.round(host.clientWidth * dpr)), H = Math.max(2, Math.round(host.clientHeight * dpr));
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
      const A = W / H, dist = 3.2, f = 1 / Math.tan(0.30), hh = Math.min(0.78 * dist / f, 0.78 * dist * A / (f * st.asp));
      let yaw = st.yaw, pit = st.pit;
      if (st.sway) { const t = performance.now() - st.t0; yaw = reduced() ? 12 : 15 * Math.sin(t / 4500 * 2 * Math.PI); pit = reduced() ? 0 : 2.5 * Math.sin(t / 3100 * 2 * Math.PI); }
      const y = rad(yaw), p = rad(pit), cy = Math.cos(y), sy = Math.sin(y), cp = Math.cos(p), sp = Math.sin(p);
      const Rm = [cy, sp * sy, -cp * sy, 0, 0, cp, sp, 0, sy, -sp * cy, cp * cy, 0, 0, 0, 0, 1];
      const n = 0.1, fa = 20, Pm = [f / A, 0, 0, 0, 0, f, 0, 0, 0, 0, (fa + n) / (n - fa), -1, 0, 0, 2 * fa * n / (n - fa), 0];
      const M = mul(Pm, mul([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, -dist, 1], Rm));
      gl.viewport(0, 0, W, H); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniformMatrix4fv(U("M"), false, new Float32Array(M)); gl.uniform1i(U("D"), 2);
      if (st.layers) {                                                // the backdrop behind the object, a little larger so its edge never shows
        gl.uniform2f(U("sc"), hh * st.asp * 1.2, hh * 1.2); gl.uniform1f(U("S"), 0); gl.uniform1f(U("Z0"), -0.24 * hh); gl.uniform1f(U("useD"), 0); gl.uniform1i(U("T"), 0);
        gl.drawElements(gl.TRIANGLES, idx.length, gl.UNSIGNED_SHORT, 0);
      }
      gl.uniform2f(U("sc"), hh * st.asp, hh); gl.uniform1f(U("S"), 0.6 * hh); gl.uniform1f(U("Z0"), 0); gl.uniform1f(U("useD"), st.layers && st.vtf ? 1 : 0); gl.uniform1i(U("T"), 1);
      gl.drawElements(gl.TRIANGLES, idx.length, gl.UNSIGNED_SHORT, 0);
      if (st.sway && !reduced()) raf = requestAnimationFrame(draw);
    }
    const redraw = () => { if (!raf) raf = requestAnimationFrame(draw); };
    const ro = new ResizeObserver(redraw); ro.observe(host);

    // 1) show the flat photo at once; 2) swap in the layers when the server has them
    loadImg(item.src).then((im) => { if (!alive) return; st.asp = im.naturalWidth / im.naturalHeight; upload(1, im); upload(0, im); st.layers = false; redraw(); }).catch((e) => say(e.message));
    depthFor(item, () => say("Getting the depth model ready…", "The first time only: about 100 MB are downloaded once, then the depth is made in about a second."), () => alive).then(async (L) => {
      if (!L || !alive) return;
      const [bg, fg, dp] = await Promise.all([loadImg(L.bg), loadImg(L.fg), loadImg(L.depth)]);
      if (!alive) return;
      st.asp = L.width / L.height; upload(0, bg); upload(1, fg); upload(2, dp); st.layers = true; redraw();
      say(L.source === "depth-anything-v2-small" ? "Depth: Depth Anything V2 Small" : "Depth: rough, from the outline", L.source === "depth-anything-v2-small" ? "The depth map comes from Depth Anything V2 Small (Apache-2.0), run on this computer." : "The depth model is not available, so the depth is a rough estimate from the outline of the object. Details of the surface are not shown.");
    }).catch((e) => say("3D depth: " + (e.message || e)));

    let dr = null;
    cv.addEventListener("pointerdown", (e) => { try { cv.setPointerCapture(e.pointerId); } catch (_) { /* synthetic */ } const t = performance.now(); const cur = st.sway ? { yaw: 15 * Math.sin((t - st.t0) / 4500 * 2 * Math.PI), pit: 2.5 * Math.sin((t - st.t0) / 3100 * 2 * Math.PI) } : st; st.yaw = cur.yaw; st.pit = cur.pit; st.sway = false; dr = { x: e.clientX, y: e.clientY, yaw: st.yaw, pit: st.pit }; hint.classList.add("gone"); redraw(); });
    cv.addEventListener("pointermove", (e) => { if (!dr) return; st.yaw = clamp(dr.yaw + (e.clientX - dr.x) * 0.26, -27, 27); st.pit = clamp(dr.pit - (e.clientY - dr.y) * 0.18, -16, 16); redraw(); });
    for (const t of ["pointerup", "pointercancel"]) cv.addEventListener(t, () => { dr = null; });
    cv.addEventListener("dblclick", () => { st.yaw = 0; st.pit = 0; st.sway = true; st.t0 = performance.now(); redraw(); });
    host.tabIndex = 0;
    host.addEventListener("keydown", (e) => { const k = e.key; if (!/^Arrow/.test(k)) return; e.preventDefault(); st.sway = false; if (k === "ArrowLeft") st.yaw = clamp(st.yaw - 6, -27, 27); if (k === "ArrowRight") st.yaw = clamp(st.yaw + 6, -27, 27); if (k === "ArrowUp") st.pit = clamp(st.pit + 4, -16, 16); if (k === "ArrowDown") st.pit = clamp(st.pit - 4, -16, 16); redraw(); });
    cv.addEventListener("webglcontextlost", (e) => { e.preventDefault(); say("The 3D view lost the graphics context. Switch to 2D and back to 3D."); });
    redraw();
    return { go() {}, step() {}, index: () => 0, destroy() { alive = false; cancelAnimationFrame(raf); ro.disconnect(); } };
  }

  /* no WebGL: the flat photo, tilted with CSS (no depth) */
  function flat(host, cv, item, hint, say, isAlive, setAlive) {
    cv.remove();
    const img = gone(el("img", { src: item.src, alt: "", draggable: "false", class: "v3-flatimg" })), box = el("div", { class: "v3-flat" }, img);
    host.append(box); say("Tilt only (no depth in this browser)", "This browser cannot draw the depth, so the photo is only tilted.");
    let dr = null, yaw = 0, pit = 0;
    const set = () => { img.style.transform = "rotateY(" + yaw + "deg) rotateX(" + pit + "deg)"; };
    box.addEventListener("pointerdown", (e) => { try { box.setPointerCapture(e.pointerId); } catch (_) { /* synthetic */ } dr = { x: e.clientX, y: e.clientY, yaw, pit }; hint.classList.add("gone"); });
    box.addEventListener("pointermove", (e) => { if (!dr) return; yaw = clamp(dr.yaw + (e.clientX - dr.x) * 0.26, -27, 27); pit = clamp(dr.pit - (e.clientY - dr.y) * 0.18, -16, 16); set(); });
    for (const t of ["pointerup", "pointercancel"]) box.addEventListener(t, () => { dr = null; });
    box.addEventListener("dblclick", () => { yaw = 0; pit = 0; set(); });
    return { go() {}, step() {}, index: () => 0, destroy() { setAlive(false); } };
  }

  /* ---------- the public part: show(host, {items, active, onTurn}) picks ring, coin or tilt from the number of photos */
  function show(host, o) {
    host.innerHTML = "";
    const items = o.items || [];
    if (!items.length) return null;
    return items.length >= 2 ? ring(host, items, clamp(o.active || 0, 0, items.length - 1), o.onTurn) : tilt(host, items[0]);
  }
  return { show, makeSwitch };
})();
