/* Atlas and Live test screens. */
"use strict";

const PALETTE = ["#7FE0D2", "#2CC2B2", "#5C93E0", "#A5B9EA", "#E3B94C", "#F6DC85", "#E5705A", "#F29F7C", "#A98BD0", "#E39AA8", "#A9CF5E", "#4DBB7C", "#E8943A", "#CFC19C"];   // faience, lapis, gold, carnelian, amethyst, papyrus, malachite, ochre, limestone
const GREY = "#9A8C6E";

/* =====================================================================================================
   Atlas: every object as a point, placed near the objects that look like it
   ===================================================================================================== */
registerScreen("atlas", (() => {
  let root, cv, ctx, W = 0, H = 0, dpr = 1, D = null, base = 1, cx = 0, cy = 0, minx, maxx, miny, maxy;
  const view = { x: 0, y: 0, k: 1 };
  let colorBy = "era", sel = -1, hover = -1, hoverCat = -1, q = "", match = null, groups = [], cats = [], catOf = null, labels = [], cellIdx = null, CELL = 0.07;
  let t0 = 0, drawing = false, tip, ptrs = new Map(), moved = 0, last = null, fly = null, starAt = 0, legendBox, countBox, meBtn;

  const catList = () => colorBy === "era" ? D.eras.map((e) => e.name) : colorBy === "museum" ? D.museums : D.types;
  const catIdx = () => colorBy === "era" ? D.e : colorBy === "museum" ? D.m : D.ty;
  const colorOf = (i) => colorBy === "museum" ? (i === 0 ? "#2CC2B2" : "#E3B94C") : (colorBy === "type" && i === D.types.length - 1) || (colorBy === "era" && D.eras[i] && D.eras[i].name === "Not recorded") ? GREY : PALETTE[i % PALETTE.length];

  function regroup() {
    cats = catList(); catOf = catIdx();
    const lists = cats.map(() => []);
    for (let i = 0; i < D.n; i++) lists[catOf[i]].push(i);
    groups = lists.map((a) => Int32Array.from(a));
    legend();
  }
  const sx = (x) => W / 2 + (x - cx) * base * view.k + view.x, sy = (y) => H / 2 + (y - cy) * base * view.k + view.y;
  const wx = (px) => (px - W / 2 - view.x) / (base * view.k) + cx, wy = (py) => (py - H / 2 - view.y) / (base * view.k) + cy;

  function size() {
    const r = cv.getBoundingClientRect(); dpr = Math.min(2, window.devicePixelRatio || 1);
    W = r.width; H = r.height; cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    base = Math.min((W - 360) / (maxx - minx), (H - 120) / (maxy - miny)); base = Math.max(base, 40);
    redraw();
  }
  function dim(i) {
    if (sel >= 0 && catOf[i] !== sel) return true;
    if (hoverCat >= 0 && catOf[i] !== hoverCat) return true;
    if (match && !match[i]) return true;
    return false;
  }
  function redraw() { if (!drawing) { drawing = true; requestAnimationFrame(paint); } }

  function paint(ts) {
    drawing = false; if (!D || !W) return;
    const bloom = reduced() ? 1 : Math.min(1, (ts - t0) / 1500), e = 1 - Math.pow(1 - bloom, 3);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
    const r = clamp(1.0 + Math.log2(view.k + 1) * 0.55, 1.1, 5), focus = sel >= 0 || hoverCat >= 0 || match;
    ctx.globalCompositeOperation = "lighter";
    for (let c = 0; c < groups.length; c++) {
      const col = colorOf(c), g = groups[c];
      for (const pass of focus ? [0, 1] : [1]) {                        // dimmed points first, then the ones in focus
        ctx.fillStyle = col; ctx.globalAlpha = (pass === 0 ? 0.10 : focus ? 0.9 : 0.62) * (0.25 + 0.75 * e);
        for (let n = 0; n < g.length; n++) {
          const i = g[n]; if (focus && (dim(i) ? 0 : 1) !== pass) continue;
          const x = W / 2 + ((D.x[i] - cx) * e) * base * view.k + view.x, y = H / 2 + ((D.y[i] - cy) * e) * base * view.k + view.y;
          if (x < -6 || y < -6 || x > W + 6 || y > H + 6) continue;
          if (r < 2.2) ctx.fillRect(x - r, y - r, r * 2, r * 2); else { ctx.beginPath(); ctx.arc(x, y, r, 0, 6.2832); ctx.fill(); }
        }
      }
    }
    ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
    if (e > 0.95 && view.k < 5) { ctx.font = "700 italic 17px Lora, serif"; ctx.textAlign = "center"; ctx.lineJoin = "round";
      for (const l of labels) { const x = sx(l.x), y = sy(l.y); if (x < 40 || y < 20 || x > W - 40 || y > H - 20) continue;
        ctx.globalAlpha = clamp((5 - view.k) / 2.5, 0, 0.9); ctx.lineWidth = 4; ctx.strokeStyle = "rgba(7, 12, 19,.85)"; ctx.strokeText(l.text, x, y); ctx.fillStyle = "#F5EEDB"; ctx.fillText(l.text, x, y); }
      ctx.globalAlpha = 1; }
    if (hover >= 0) { ctx.beginPath(); ctx.arc(sx(D.x[hover]), sy(D.y[hover]), r + 5, 0, 6.2832); ctx.strokeStyle = "#F6DC85"; ctx.lineWidth = 2.4; ctx.stroke(); }
    me(ts);
    if ((bloom < 1 || fly) && !reduced()) redraw();
    else if (current && current.atlas && !reduced()) setTimeout(redraw, 60);     // the star breathes
    if (fly) {                                                       // fly to my photo
      const k = Math.min(1, (ts - fly.t) / 900), ek = k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
      view.k = fly.k0 + (fly.k1 - fly.k0) * ek; view.x = fly.x0 + (fly.x1 - fly.x0) * ek; view.y = fly.y0 + (fly.y1 - fly.y0) * ek; if (k >= 1) fly = null;
    }
  }
  function me(ts) {                                                  // the user's photo: a star with lines to its nearest objects
    const a = current && current.atlas; if (!a) return;
    const x = sx(a.x), y = sy(a.y), pulse = reduced() ? 0 : (Math.sin(ts / 420) + 1) / 2;
    ctx.save(); ctx.lineWidth = 1.4; ctx.setLineDash([5, 5]); ctx.strokeStyle = "rgba(246,220,133,.8)";
    for (const n of a.near) { const nx = sx(n.x), ny = sy(n.y); ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(nx, ny); ctx.stroke(); ctx.beginPath(); ctx.arc(nx, ny, 7, 0, 6.2832); ctx.stroke(); }
    ctx.setLineDash([]);
    ctx.beginPath(); ctx.arc(x, y, 20 + pulse * 10, 0, 6.2832); ctx.strokeStyle = "rgba(246,220,133," + (0.55 - pulse * 0.4) + ")"; ctx.lineWidth = 2.4; ctx.stroke();
    ctx.beginPath(); for (let k = 0; k < 10; k++) { const ang = -Math.PI / 2 + k * Math.PI / 5, rr = k % 2 ? 6.5 : 15; ctx.lineTo(x + rr * Math.cos(ang), y + rr * Math.sin(ang)); } ctx.closePath();
    ctx.fillStyle = "#F6DC85"; ctx.strokeStyle = "#0C131D"; ctx.lineWidth = 2.5; ctx.stroke(); ctx.fill();
    ctx.font = "700 16px Carlito, sans-serif"; ctx.textAlign = "left"; ctx.lineWidth = 4; ctx.strokeStyle = "rgba(7, 12, 19,.92)"; ctx.strokeText("Your photo", x + 22, y - 12); ctx.fillStyle = "#F6DC85"; ctx.fillText("Your photo", x + 22, y - 12);
    ctx.restore();
  }

  /* hover: the nearest point inside a few pixels */
  function buildIndex() {
    cellIdx = new Map();
    for (let i = 0; i < D.n; i++) { const key = Math.floor(D.x[i] / CELL) * 100003 + Math.floor(D.y[i] / CELL); let l = cellIdx.get(key); if (!l) cellIdx.set(key, l = []); l.push(i); }
  }
  function nearest(px, py) {
    const rad = Math.max(8, 10) / (base * view.k), X = wx(px), Y = wy(py), n = Math.ceil(rad / CELL);
    let best = -1, bd = rad * rad;
    const ix = Math.floor(X / CELL), iy = Math.floor(Y / CELL);
    for (let a = -n; a <= n; a++) for (let b = -n; b <= n; b++) { const l = cellIdx.get((ix + a) * 100003 + (iy + b)); if (!l) continue;
      for (const i of l) { if (dim(i)) continue; const dx = D.x[i] - X, dy = D.y[i] - Y, d = dx * dx + dy * dy; if (d < bd) { bd = d; best = i; } } }
    return best;
  }
  function showTip(i, ev) {
    if (i < 0) { tip.hidden = true; return; }
    if (tip.dataset.i !== String(i)) {
      tip.dataset.i = i; tip.innerHTML = "";
      tip.append(gone(el("img", { src: photoUrl(D.r[i], 260), alt: "" })), el("strong", { text: D.t[i] || "Untitled" }), el("span", { text: D.eras[D.e[i]].name }), el("span", { text: D.museums[D.m[i]] + " · " + D.types[D.ty[i]] }));
    }
    tip.hidden = false;
    const bx = root.getBoundingClientRect(), tw = tip.offsetWidth, th = tip.offsetHeight;
    let x = ev.clientX + 18, y = ev.clientY + 14; if (x + tw > innerWidth - 8) x = ev.clientX - tw - 18; if (y + th > innerHeight - 8) y = innerHeight - th - 8;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }

  function zoomAt(px, py, k) {
    const k2 = clamp(view.k * k, 0.7, 60), f = k2 / view.k, X = px - W / 2, Y = py - H / 2;
    view.x = X - f * (X - view.x); view.y = Y - f * (Y - view.y); view.k = k2; redraw();
  }
  function goHome() { fly = { t: performance.now(), k0: view.k, k1: 1, x0: view.x, x1: 0, y0: view.y, y1: 0 }; redraw(); }
  function goMe() {
    const a = current && current.atlas; if (!a) return;
    const k1 = 7; fly = { t: performance.now(), k0: view.k, k1, x0: view.x, y0: view.y, x1: -(a.x - cx) * base * k1, y1: -(a.y - cy) * base * k1 }; redraw();
  }

  function legend() {
    if (!legendBox) return; legendBox.innerHTML = "";
    const counts = groups.map((g) => g.length);
    cats.forEach((name, c) => {
      if (!counts[c]) return;
      const b = el("button", { type: "button", class: "lg", "aria-pressed": sel === c ? "true" : "false" }, el("i", { style: "background:" + colorOf(c) }), el("span", { class: "n", text: name }), el("span", { class: "c", text: fmt(counts[c]) }));
      b.addEventListener("click", () => { sel = sel === c ? -1 : c; legend(); redraw(); });
      b.addEventListener("mouseenter", () => { hoverCat = c; redraw(); }); b.addEventListener("mouseleave", () => { hoverCat = -1; redraw(); });
      legendBox.append(b);
    });
  }
  function setSearch(v) {
    q = v.trim().toLowerCase();
    if (!q) { match = null; countBox.textContent = ""; redraw(); return; }
    match = new Uint8Array(D.n); let n = 0;
    for (let i = 0; i < D.n; i++) { if ((D.t[i] || "").toLowerCase().includes(q) || D.types[D.ty[i]].toLowerCase().includes(q)) { match[i] = 1; n++; } }
    countBox.textContent = fmt(n) + " match"; redraw();
  }
  function findLabels() {
    const cell = 0.55, map = new Map(); labels = [];
    for (let i = 0; i < D.n; i++) { const t = D.ty[i]; if (t === D.types.length - 1) continue; const key = Math.floor(D.x[i] / cell) + "," + Math.floor(D.y[i] / cell); let o = map.get(key); if (!o) map.set(key, o = { n: 0, by: {} }); o.n++; (o.by[t] || (o.by[t] = { n: 0, x: 0, y: 0 })); o.by[t].n++; o.by[t].x += D.x[i]; o.by[t].y += D.y[i]; }
    for (const o of map.values()) for (const [t, v] of Object.entries(o.by)) if (v.n >= 45 && v.n / o.n >= 0.5) labels.push({ text: D.types[t], x: v.x / v.n, y: v.y / v.n, n: v.n });
    labels.sort((a, b) => b.n - a.n);
    const kept = []; for (const l of labels) if (!kept.some((m) => m.text === l.text && Math.hypot(m.x - l.x, m.y - l.y) < 0.9) && !kept.some((m) => Math.hypot(m.x - l.x, m.y - l.y) < 0.3)) kept.push(l);
    labels = kept;
  }

  return {
    async build(r) {
      root = r; root.classList.add("atlas-root");
      root.append(el("div", { class: "empty-state" }, use("scarab", "spin", "0 0 64 56"), el("p", { text: "Placing " + fmt(status.objects) + " objects on the map…" })));
      try { D = await (await fetch("/api/atlas")).json(); } catch (e) { root.innerHTML = ""; root.append(el("p", { class: "note warn", text: "The atlas could not be loaded." })); return; }
      root.innerHTML = "";
      minx = Math.min(...D.x); maxx = Math.max(...D.x); miny = Math.min(...D.y); maxy = Math.max(...D.y); cx = (minx + maxx) / 2; cy = (miny + maxy) / 2;
      cv = el("canvas", { class: "atlas-cv", "aria-label": "Map of all objects. Drag to move, scroll to zoom, click an object to open it." });
      ctx = cv.getContext("2d");
      tip = el("div", { class: "tip", hidden: true }); document.body.append(tip);
      const seg = el("div", { class: "seg", role: "group", "aria-label": "Colour by" });
      for (const [k, l] of [["era", "Period"], ["museum", "Museum"], ["type", "Object type"]]) {
        const b = el("button", { type: "button", text: l, "aria-pressed": k === colorBy ? "true" : "false" });
        b.addEventListener("click", () => { colorBy = k; sel = -1; seg.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", x === b ? "true" : "false")); regroup(); t0 = performance.now() - 1500; redraw(); });
        seg.append(b);
      }
      const search = el("input", { class: "field", type: "search", placeholder: "Light up objects: shabti, scarab, faience…", "aria-label": "Highlight objects on the map" });
      let tt; search.addEventListener("input", () => { clearTimeout(tt); tt = setTimeout(() => setSearch(search.value), 200); });
      countBox = el("span", { class: "acount" });
      legendBox = el("div", { class: "legend" });
      meBtn = el("button", { class: "btn", type: "button", text: "Fly to my photo" }); meBtn.addEventListener("click", goMe);
      const zb = (id, act, t) => { const b = el("button", { type: "button", class: "tb", title: t, "aria-label": t }, use(id, "", "0 0 24 24")); b.addEventListener("click", act); return b; };
      const zoom = el("div", { class: "ptools azoom" }, zb("i-plus", () => zoomAt(W / 2, H / 2, 1.6), "Zoom in"), zb("i-minus", () => zoomAt(W / 2, H / 2, 1 / 1.6), "Zoom out"), zb("i-fit", goHome, "Show the whole map"));
      root.append(el("div", { class: "atlas-page" }, cv,
        el("div", { class: "atlas-top" }, el("h1", { text: "Atlas" }), el("p", { text: "All " + fmt(D.n) + " objects, each placed near the ones it looks like. " + (D.source === "t-SNE" ? "" : "(A simpler map is shown: run tools/make_atlas.py for the full layout.)") }), seg, el("div", { class: "asearch" }, search, countBox)),
        el("div", { class: "atlas-legend panel" }, el("h3", { text: "Click to isolate" }), legendBox),
        el("div", { class: "atlas-me" }, meBtn, el("p", { class: "mehint", text: "Analyse a photo and it lands here, joined to its closest objects." })),
        el("div", { class: "atlas-hint", text: "Drag to move · Scroll to zoom · Click an object to open it" }), zoom));
      regroup(); buildIndex(); findLabels();
      new ResizeObserver(() => { if (!root.hidden) size(); }).observe(cv);
      cv.addEventListener("pointerdown", (e) => { cv.setPointerCapture(e.pointerId); ptrs.set(e.pointerId, [e.clientX, e.clientY]); moved = 0; last = ptrs.size === 2 ? Math.hypot(...[...ptrs.values()].reduce((a, b) => [a[0] - b[0], a[1] - b[1]])) : null; cv.classList.add("grab"); fly = null; });
      cv.addEventListener("pointermove", (e) => {
        const b = cv.getBoundingClientRect(), px = e.clientX - b.left, py = e.clientY - b.top;
        if (ptrs.has(e.pointerId)) {
          const p = ptrs.get(e.pointerId), dx = e.clientX - p[0], dy = e.clientY - p[1]; ptrs.set(e.pointerId, [e.clientX, e.clientY]); moved += Math.abs(dx) + Math.abs(dy);
          if (ptrs.size === 2) { const v = [...ptrs.values()], d = Math.hypot(v[0][0] - v[1][0], v[0][1] - v[1][1]); if (last) zoomAt((v[0][0] + v[1][0]) / 2 - b.left, (v[0][1] + v[1][1]) / 2 - b.top, d / last); last = d; }
          else { view.x += dx; view.y += dy; redraw(); tip.hidden = true; }
        } else { const i = nearest(px, py); if (i !== hover) { hover = i; redraw(); } showTip(i, e); cv.style.cursor = i >= 0 ? "pointer" : "grab"; }
      });
      const up = (e) => { if (ptrs.has(e.pointerId)) { const wasClick = moved < 5 && ptrs.size === 1; ptrs.delete(e.pointerId); cv.classList.remove("grab"); if (wasClick) { const b = cv.getBoundingClientRect(), i = nearest(e.clientX - b.left, e.clientY - b.top); if (i >= 0) { tip.hidden = true; openRecord(D.k[i], D.r[i]); } } } };
      cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up);
      cv.addEventListener("pointerleave", () => { hover = -1; tip.hidden = true; redraw(); });
      cv.addEventListener("wheel", (e) => { e.preventDefault(); const b = cv.getBoundingClientRect(); zoomAt(e.clientX - b.left, e.clientY - b.top, Math.exp(-e.deltaY * (e.ctrlKey ? 0.012 : 0.0019))); }, { passive: false });
      cv.addEventListener("dblclick", (e) => { const b = cv.getBoundingClientRect(); zoomAt(e.clientX - b.left, e.clientY - b.top, 2.2); });
      if (!root.hidden) this.show();                                   // the screen was opened while the map was still loading
    },
    show() { if (!D || !cv) return; size(); t0 = performance.now(); meBtn.disabled = !(current && current.atlas); root.querySelector(".mehint").hidden = !!(current && current.atlas);
      if (Lens.fly && current && current.atlas) { Lens.fly = false; setTimeout(goMe, 700); } redraw(); },
    hide() { if (tip) tip.hidden = true; },
  };
})());

/* =====================================================================================================
   Live test (the screen id stays "challenge"): a collection photo is hidden from the search, the viewer answers,
   and the answer is checked against the museum's record.  Optional: you guess the period first.
   ===================================================================================================== */
registerScreen("challenge", (() => {
  let root, list, meters = {}, mtBox, running = false, stop = false, tally, rel, guessFirst = false;
  const FIELDS5 = [["object", "The right object is among the five closest"], ["era", "Period"], ["type", "Object type"], ["medium", "Material"], ["site", "Findspot"]];
  const fresh = () => ({ ...Object.fromEntries(FIELDS5.map(([k]) => [k, { hit: 0, n: 0 }])), you: { hit: 0, n: 0 } });

  function refOf(k) {
    if (!rel) return null;
    if (k === "object") { const c = rel.retrieval.find((r) => r.chosen); return c ? c.r5 : null; }
    return rel.calib.fields[k] ? rel.calib.fields[k].overall : null;
  }
  function meter(k, label, ref) {
    const box = el("div", { class: "meter" });
    box.append(el("div", { class: "m-top" }, el("span", { class: "m-label", text: label }), el("b", { class: "m-num", text: "–" })),
      el("div", { class: "m-bar" }, el("i", { class: "m-fill" }), ref !== null && ref !== undefined ? el("u", { class: "m-ref", style: "left:" + (ref * 100) + "%", title: "Measured on later acquisitions: " + Math.round(ref * 100) + "%" }) : null),
      el("div", { class: "m-sub", text: "0 of 0" }));
    meters[k] = { box, num: box.querySelector(".m-num"), fill: box.querySelector(".m-fill"), sub: box.querySelector(".m-sub") };
    return box;
  }
  function updateMeters() {
    for (const k of Object.keys(meters)) { const t = tally[k], m = meters[k]; if (!t.n) continue; const p = t.hit / t.n; m.num.textContent = Math.round(p * 100) + "%"; m.fill.style.width = (p * 100) + "%"; m.sub.textContent = t.hit + " of " + t.n; }
  }
  const mark = (v) => v === null ? el("span", { class: "mk na", title: "The museum has no record to check against", text: "–" }) : v ? el("span", { class: "mk ok", title: "Right" }, use("ankh", "", "0 0 24 38")) : el("span", { class: "mk no", title: "Wrong" }, use("i-close", "", "0 0 24 24"));

  /* the five closest objects as small plates; the true one is ringed */
  function plates(d) {
    const nb = d.analysis.neighbours, key = d.truth.artifact_key;
    return el("div", { class: "rc-nb", "aria-label": "The five closest objects" }, nb.map((n, i) => {
      const hit = n.artifact_key === key;
      const b = el("button", { type: "button", class: "rc-plate" + (hit ? " hit" : ""), title: (hit ? "The true object: " : "Closest #" + (i + 1) + ": ") + n.title },
        n.photo_row !== null && n.photo_row !== undefined ? gone(el("img", { src: photoUrl(n.photo_row, 160), alt: "" })) : el("span", { class: "miss", text: "no photo" }), el("i", { text: String(i + 1) }));
      b.addEventListener("click", () => openRecord(n.artifact_key, n.photo_row));
      return b;
    }));
  }

  function roundCard(d, you) {
    const t = d.truth, g = d.analysis.guesses, h = d.hit;
    const rows = [["era", "Period"], ["type", "Object"], ["medium", "Material"], ["site", "Findspot"]];
    const tv = { era: t.period, type: t.type, medium: t.medium, site: t.findspot };
    const tbl = el("div", { class: "rc-tbl" }, el("span", { class: "h" }), el("span", { class: "h", text: "Museum record" }), el("span", { class: "h", text: "Viewer's answer" }), el("span", { class: "h" }));
    rows.forEach(([f, l], i) => { const gv = g[f] && g[f].value; tbl.append(el("span", { class: "k", text: l }), el("span", { text: tv[f] || "not recorded" }), el("span", { class: gv ? "" : "dim", text: gv || "no clear answer" }), el("span", { class: "mkc", style: "--d:" + (i * 140 + 250) + "ms" }, mark(h[f]))); });
    const rank = h.object_rank;
    const foot = el("p", { class: "rc-foot " + (rank ? "ok" : "no") }, rank ? "The true object was number " + rank + " of the five closest." : "The true object was not among the five closest.");
    const photo = el("button", { type: "button", class: "rc-ph" + (rank ? " ok" : ""), title: "Open the record" }, gone(el("img", { src: photoUrl(d.photo_row, 300), alt: "" })));
    photo.addEventListener("click", () => openRecord(t.artifact_key, d.photo_row));
    const main = el("div", { class: "rc-main" }, el("h3", { class: "bih" }, biText(t.title, t.title_fr)), el("p", { class: "rc-sub", text: t.museum + " · " + t.object_number }), t.louvre ? creditLine(t, "credit sm") : null, tbl);
    if (you) main.append(el("p", { class: "rc-you " + (you.right ? "ok" : "no") }, "You guessed the period: " + you.pick + " ", mark(you.right)));
    main.append(foot, plates(d));
    return el("article", { class: "round" }, el("div", { class: "rc-left" }, photo, el("p", { class: "rc-cap", text: "The hidden photo" })), main);
  }

  /* the same card before the answer: the photo, and (if "guess first" is on) four periods to choose from */
  function askCard(d) {
    return new Promise((resolve) => {
      const photo = el("div", { class: "rc-ph ask" }, gone(el("img", { src: photoUrl(d.photo_row, 300), alt: "" })));
      const opts = el("div", { class: "rc-opts" }, d.era_choices.map((c) => { const b = el("button", { type: "button", class: "btn ghost", text: c }); b.addEventListener("click", () => resolve({ card, pick: c, right: c === d.truth.period })); return b; }));
      const skip = el("button", { type: "button", class: "linkbtn", text: "Skip my guess and show the answer" }); skip.addEventListener("click", () => resolve({ card, pick: null }));
      const card = el("article", { class: "round asking" }, el("div", { class: "rc-left" }, photo, el("p", { class: "rc-cap", text: "The hidden photo" })),
        el("div", { class: "rc-main" }, el("h3", { text: "Which period do you think this object is from?" }), el("p", { class: "rc-sub", text: "The viewer has already looked at the same photo. Choose one, then see both answers." }), opts, skip));
      list.prepend(card);
    });
  }

  async function one() {
    const d = await (await fetch("/api/challenge")).json(); if (d.error) throw new Error(d.error);
    let you = null, old = null;
    if (guessFirst && d.era_choices && d.era_choices.length > 1) {
      const a = await askCard(d); old = a.card;
      if (a.pick) { you = { pick: a.pick, right: a.right }; tally.you.n++; if (a.right) tally.you.hit++; if (!meters.you) { mtBox.append(meter("you", "You: period", null)); } }
    }
    tally.object.n++; if (d.hit.object_rank) tally.object.hit++;
    for (const f of ["era", "type", "medium", "site"]) if (d.hit[f] !== null) { tally[f].n++; if (d.hit[f]) tally[f].hit++; }
    const card = roundCard(d, you);
    if (old) old.replaceWith(card); else list.prepend(card);
    updateMeters(); $("chN").textContent = tally.object.n + (tally.object.n === 1 ? " photo tested" : " photos tested");
  }
  function ui(runningNow) {
    $("chRun").hidden = runningNow || guessFirst; $("chRun1").hidden = runningNow; $("chStop").hidden = !runningNow || guessFirst;
  }
  async function go(n) {
    if (running) return; running = true; stop = false; ui(true);
    try { for (let i = 0; i < n && !stop; i++) { await one(); if (n > 1) await new Promise((r) => setTimeout(r, reduced() ? 50 : 900)); } } catch (e) { toast(e.message || String(e), true); }
    running = false; ui(false);
  }

  return {
    async build(r) {
      root = r; tally = fresh(); rel = await loadRel();
      mtBox = el("div", { class: "meters" }); for (const [k, l] of FIELDS5) mtBox.append(meter(k, l, refOf(k)));
      const run1 = el("button", { class: "btn", id: "chRun1", type: "button" }, use("i-play", "bi", "0 0 24 24"), "Test a photo");
      const run10 = el("button", { class: "btn ghost", id: "chRun", type: "button", text: "Test 10 photos" });
      const stp = el("button", { class: "btn ghost", id: "chStop", type: "button", hidden: true }, use("i-stop", "bi", "0 0 24 24"), "Stop");
      run10.addEventListener("click", () => go(10)); run1.addEventListener("click", () => go(1)); stp.addEventListener("click", () => { stop = true; });
      const gf = el("input", { type: "checkbox", id: "chGuess" });
      gf.addEventListener("change", () => { guessFirst = gf.checked; ui(running); });
      const step = (n, h, p) => el("li", {}, el("b", { class: "st-n", text: String(n) }), el("div", {}, el("h3", { text: h }), el("p", { text: p })));
      list = el("div", { class: "rounds" });
      root.append(el("div", { class: "page" },
        el("div", { class: "page-head" }, el("h1", { text: "Live test" }),
          el("p", { text: "Does the viewer really recognise a photo it has never seen? Each test takes one photo from the collection, hides it, and lets the viewer answer from the other photos alone." })),
        el("ol", { class: "steps3" },
          step(1, "A photo is hidden", "One collection photo, of an object that has other photos too, is left out of the search."),
          step(2, "The viewer answers", "It names the closest objects and suggests a period, an object type, a material and a findspot."),
          step(3, "We check the record", "Each answer is marked right or wrong against what the museum says about that object.")),
        el("div", { class: "ctl" }, run1, run10, stp, el("label", { class: "chk", for: "chGuess" }, gf, " Guess the period first"), el("span", { class: "rn", id: "chN", text: "No photos tested yet" })),
        el("h2", { class: "sec", text: "Scoreboard" }), mtBox,
        el("p", { class: "note" }, "The gold tick on each bar is the figure we measured earlier. For period, object type, material and findspot it comes from the time-forward test (objects acquired after the ones searched). For the right object it comes from the full retrieval test on " + fmt(rel.n_queries) + " photos."),
        el("p", { class: "note warn" }, "This page is easier than the real test: the hidden photo belongs to an object that still has other photos in the collection, so the live bars usually run higher than their ticks. Use the ticks for claims, and this page to watch the viewer work."),
        list));
    },
  };
})());
