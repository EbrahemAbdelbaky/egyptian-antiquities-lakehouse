/* Compare and Collection screens. */
"use strict";

/* ---------- a split view of two photos (drag the handle, or use the arrow keys) */
function splitView(urlA, labA, urlB, labB) {
  const imgB = el("img", { src: urlB, alt: labB, draggable: "false" }), imgA = el("img", { src: urlA, alt: labA, draggable: "false" });
  const cmp = el("div", { class: "cmpbox inline", tabindex: "0", "aria-label": "Split view. Drag, or use the left and right arrow keys." },
    imgB, imgA, el("span", { class: "lab l", text: labA }), el("span", { class: "lab r", text: labB }), el("div", { class: "handle" }));
  const setCut = (p) => { p = clamp(p, 2, 98); cmp.style.setProperty("--cut", (100 - p) + "%"); cmp.dataset.p = p; };
  setCut(50);
  const drag = (e) => { const b = cmp.getBoundingClientRect(); setCut((e.clientX - b.left) / b.width * 100); };
  cmp.addEventListener("pointerdown", (e) => { cmp.setPointerCapture(e.pointerId); drag(e); cmp.dragging = true; });
  cmp.addEventListener("pointermove", (e) => { if (cmp.dragging) drag(e); });
  cmp.addEventListener("pointerup", () => { cmp.dragging = false; });
  cmp.addEventListener("keydown", (e) => { if (e.key === "ArrowLeft") { setCut(Number(cmp.dataset.p) - 4); e.preventDefault(); } if (e.key === "ArrowRight") { setCut(Number(cmp.dataset.p) + 4); e.preventDefault(); } });
  if (!reduced()) { let t0 = null; const sweep = (t) => { if (t0 === null) t0 = t; const k = Math.min(1, (t - t0) / 1400); setCut(50 + 28 * Math.sin(k * Math.PI * 2) * (1 - k)); if (k < 1 && !cmp.dragging) requestAnimationFrame(sweep); }; requestAnimationFrame(sweep); }
  return cmp;
}

let RelCache = null;
const loadRel = async () => RelCache || (RelCache = await (await fetch("/api/reliability")).json());

/* =====================================================================================================
   Compare: two photos, how close, and what that closeness has meant in our tests
   ===================================================================================================== */
registerScreen("compare", (() => {
  let root, out, slots = {}, ticketC = 0;
  const bodyOf = async (it) => it.file ? it.file : null;

  async function prepare(it) {                                   // make sure the server knows this photo
    if (it.row !== null && it.row !== undefined || it.md5) return;
    const r = await fetch("/api/embed", { method: "POST", headers: { "Content-Type": it.file.type || "application/octet-stream" }, body: it.file });
    const j = await r.json(); if (!r.ok || j.error) throw new Error(j.error || "The photo could not be read.");
    it.md5 = j.md5; if (j.in_collection) { it.label = it.label || j.in_collection.title; }
  }
  const ref = (it) => (it.row !== null && it.row !== undefined) ? { row: it.row } : { md5: it.md5 };

  function slotBox(which) {
    const box = el("div", { class: "cslot", "data-slot": which });
    const render = () => {
      const it = Lens["slot" + which]; box.innerHTML = ""; box.classList.toggle("has", !!it);
      box.append(el("div", { class: "cslot-tag", text: which }));
      if (!it) {
        const pick = el("button", { class: "btn", type: "button", text: "Choose a file" });
        pick.addEventListener("click", () => { const i = el("input", { type: "file", accept: "image/*" }); i.addEventListener("change", () => i.files[0] && take(i.files[0], which)); i.click(); });
        const latest = el("button", { class: "btn ghost", type: "button", text: "Use the photo from Identify" });
        latest.disabled = !S.url; latest.title = S.url ? "" : "Analyse a photo in Identify first";
        latest.addEventListener("click", () => {
          const p = current && current.photo; if (!p) return;
          Lens["slot" + which] = { url: S.url, row: p.own_row !== null && p.own_row !== undefined ? p.own_row : (p.exact_row !== null && p.exact_row !== undefined ? p.exact_row : null), md5: p.md5, label: "Photo from Identify" };
          refresh();
        });
        const coll = el("button", { class: "btn ghost", type: "button", text: "Pick from the collection" });
        coll.addEventListener("click", () => { Lens.pickFor = which; goto("collection"); toast("Press Compare on an object to put it in slot " + which); });
        box.append(el("div", { class: "cslot-empty" }, use("wedjat", "eye", "0 0 130 100"), el("p", { class: "t", text: "Photo " + which }), el("p", { class: "s", text: "Drop one here or paste it" }), pick, latest, coll));
      } else {
        const img = el("img", { src: it.url, alt: "Photo " + which, draggable: "false" });
        const stage = el("div", { class: "stage", tabindex: "0" }, img); const pn = new Pan(stage, img); img.addEventListener("load", () => pn.reset(false, true));
        const rm = el("button", { class: "tb wide", type: "button" }, use("i-close", "", "0 0 24 24"), "Remove");
        rm.addEventListener("click", () => { Lens["slot" + which] = null; refresh(); });
        const rp = el("button", { class: "tb wide", type: "button" }, use("i-swap", "", "0 0 24 24"), "Replace");
        rp.addEventListener("click", () => { const i = el("input", { type: "file", accept: "image/*" }); i.addEventListener("change", () => i.files[0] && take(i.files[0], which)); i.click(); });
        box.append(stage, el("div", { class: "ptools ptop" }, rp, rm), el("p", { class: "cslot-label", text: it.label || "Your photo" }), it.credit ? creditLine(it.credit, "credit sm") : null);
      }
    };
    box.render = render; render(); return box;
  }

  async function take(file, which) {
    which = which || (!Lens.slotA ? "A" : !Lens.slotB ? "B" : "B");
    const it = { file, url: URL.createObjectURL(file), label: file.name && file.name !== "image.png" ? file.name : "Your photo" };
    Lens["slot" + which] = it; refresh();
  }

  async function refresh() {
    if (!slots.A) return;
    slots.A.render(); slots.B.render();
    const a = Lens.slotA, b = Lens.slotB, my = ++ticketC;
    out.innerHTML = "";
    if (!a || !b) { out.append(el("div", { class: "empty-state" }, use("cubit", "", "0 0 108 30"), el("p", { text: "Put a photo in each box to measure how close they are." }))); return; }
    out.append(el("div", { class: "empty-state" }, use("scarab", "spin", "0 0 64 56"), el("p", { text: "Measuring…" })));
    try {
      await Promise.all([prepare(a), prepare(b)]);
      const r = await fetch("/api/compare", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ a: ref(a), b: ref(b) }) });
      const d = await r.json(); if (my !== ticketC) return;
      if (!r.ok || d.error) throw new Error(d.error || "The comparison failed.");
      const rel = await loadRel(); if (my !== ticketC) return;
      draw(d, a, b, rel);
    } catch (e) { if (my === ticketC) { out.innerHTML = ""; out.append(el("p", { class: "note warn", text: e.message || String(e) })); } }
  }

  function verdictOf(d) {
    const s = d.sim, pct = (x) => Math.round(x * 100) + "%";
    if (d.exact) return ["The same photo", "Both boxes hold the very same picture."];
    const rate = "In our tests, when a search's closest photo was this close (" + (d.band_from >= 0.95 ? "0.95 or closer" : d.band_from <= 0 ? "below 0.80" : d.band_from.toFixed(2) + " to " + (d.band_from + 0.05).toFixed(2)) + "), it showed the same object " + pct(d.same_object_rate) + " of the time.";
    const same = d.same_object ? " The collection records both as the same object." : "";
    if (s >= 0.95) return ["Very close", rate + same];
    if (s >= 0.90) return ["Close", rate + same];
    if (s >= 0.80) return ["Related", "These look alike, but this is a range where different objects are often confused. " + rate + same];
    if (s >= 0.60) return ["Different, with a shared look", "They share some of their look (material, shape or setting), but not enough to suggest the same object." + same];
    return ["Unlike each other", "Nothing in these two photos points to the same object." + same];
  }

  function spread(d, rel) {                                       // where this pair falls among same-object pairs and different-object pairs
    const W = 640, H = 138, L = 150, R = 14, x = (v) => L + clamp(v, 0, 1) * (W - L - R);
    const s = svg("svg", { viewBox: "0 0 " + W + " " + H, class: "spread", role: "img", "aria-label": "Where this pair falls among photo pairs of the same object and of different objects" });
    const rows = [["Same object", rel.pairs.same_q, "#2CC2B2", 40], ["Different objects", rel.pairs.diff_q, "#E5705A", 92]];
    for (const t of [0, 0.2, 0.4, 0.6, 0.8, 1]) { s.append(svg("line", { x1: x(t), x2: x(t), y1: 14, y2: H - 22, stroke: "rgba(195, 205, 221,.25)" }), svg("text", { x: x(t), y: H - 6, "text-anchor": "middle", "font-size": 13, fill: "#C3CDDD", text: t.toFixed(1) })); }
    for (const [name, q, col, y] of rows) {
      s.append(svg("text", { x: L - 12, y: y + 5, "text-anchor": "end", "font-size": 15, fill: "#F5EEDB", "font-weight": 700, text: name }),
        svg("line", { x1: x(q[0]), x2: x(q[4]), y1: y, y2: y, stroke: col, "stroke-width": 3 }),
        svg("rect", { x: x(q[1]), y: y - 11, width: x(q[3]) - x(q[1]), height: 22, rx: 3, fill: col, opacity: .85 }),
        svg("line", { x1: x(q[2]), x2: x(q[2]), y1: y - 14, y2: y + 14, stroke: "#0C131D", "stroke-width": 3 }));
    }
    const mx = x(d.sim);
    s.append(svg("line", { x1: mx, x2: mx, y1: 8, y2: H - 22, stroke: "#F6DC85", "stroke-width": 3 }), svg("polygon", { points: (mx - 7) + ",6 " + (mx + 7) + ",6 " + mx + ",18", fill: "#F6DC85" }));
    return s;
  }

  function draw(d, a, b, rel) {
    out.innerHTML = "";
    const [head, why] = verdictOf(d), sameShare = 1 - d.at_or_below_same, diffShare = 1 - d.at_or_below_diff;
    const gauge = el("div", { class: "cmp-gauge" });
    const num = el("span", { class: "cartouche", text: d.sim.toFixed(2) });
    const bar = scaleBar(d.sim, 40, false); const needle = use("feather", "needle", "0 0 20 52"); needle.style.left = "0%"; bar.append(needle);
    gauge.append(el("div", { class: "gauge-head" }, el("span", { text: "Closeness of the two photos" }), num), bar);
    const ticks = el("div", { class: "ticks" }); for (const t of [0.5, 0.6, 0.7, 0.8, 0.9, 1.0]) ticks.append(el("span", { style: "left:" + (pos(t) * 100) + "%", text: t.toFixed(1) })); gauge.append(ticks);
    requestAnimationFrame(() => requestAnimationFrame(() => { needle.style.left = (pos(d.sim) * 100).toFixed(1) + "%"; }));
    countTo(num, d.sim, 900);
    const pct = (x) => (x * 100 < 1 ? "under 1" : x >= 0.995 ? "nearly all" : Math.round(x * 100)) + (x >= 0.995 ? "" : "%");
    const stats = el("div", { class: "cmp-stats" },
      el("div", { class: "stat good" }, el("b", { text: pct(sameShare) }), el("span", { text: "of photo pairs showing the same object are this close or closer" })),
      el("div", { class: "stat bad" }, el("b", { text: pct(diffShare) }), el("span", { text: "of photo pairs showing different objects are this close or closer" })));
    const chips = el("div", {});
    for (const [c, w] of [[d.a, "A"], [d.b, "B"]]) if (c) { const bt = el("button", { class: "linkbtn", type: "button", text: w + ": " + c.title + " (" + c.museum + " " + c.object_number + ")" }); bt.addEventListener("click", () => openRecord(c.artifact_key, c.row)); chips.append(bt); }
    out.append(el("div", { class: "cmp-result" },
      el("div", { class: "cmp-view" }, splitView(a.url, "Photo A", b.url, "Photo B")),
      el("div", { class: "cmp-side" }, el("h2", { text: head }), el("p", { class: "lead", text: why }), gauge, stats, chips)),
      el("div", { class: "panel spread-panel" }, el("h3", { text: "Where this pair falls" }),
        el("p", { class: "sub", text: "Bars show the middle half (box) and the 10th to 90th percentile (line) of closeness, measured on " + fmt(20000) + " photo pairs of the same object and " + fmt(Math.round(30000 * 0.99)) + " of different objects. The gold line is this pair." }), spread(d, rel)));
  }

  return {
    take, refresh,
    build(r) {
      root = r;
      slots.A = slotBox("A"); slots.B = slotBox("B");
      const swap = el("button", { class: "swap", type: "button", title: "Swap the two photos", "aria-label": "Swap" }, use("i-swap", "", "0 0 24 24"));
      swap.addEventListener("click", () => { [Lens.slotA, Lens.slotB] = [Lens.slotB, Lens.slotA]; refresh(); });
      out = el("div", { class: "cmp-out", "aria-live": "polite" });
      root.append(el("div", { class: "page" },
        el("div", { class: "page-head" }, el("h1", { text: "Compare two photos" }), el("p", { text: "Are these two pictures of the same object? The viewer measures how close their fingerprints are, then shows what that closeness has meant in our own tests." })),
        el("div", { class: "cmp-slots" }, slots.A, swap, slots.B), out));
      for (const w of ["A", "B"]) {
        const box = slots[w];
        box.addEventListener("dragover", (e) => { if (hasFiles(e)) { e.preventDefault(); box.classList.add("over"); } });
        box.addEventListener("dragleave", () => box.classList.remove("over"));
        box.addEventListener("drop", (e) => { e.preventDefault(); e.stopPropagation(); box.classList.remove("over"); $("veil").hidden = true; dragDepth = 0; const f = Array.from(e.dataTransfer.files).find((x) => x.type.startsWith("image/")); if (f) take(f, w); });
      }
      refresh();
    },
    show() { if (Built.compare) refresh(); },
  };
})());

/* =====================================================================================================
   Collection: every object, with search and filters
   ===================================================================================================== */
registerScreen("collection", (() => {
  const CF = { q: "", look: "", museum: "", era: "", type: "", medium: "", site: "", sort: "oldest" };
  let byLook = false;                                          // the search box searches the records' words, or what the photos look like (CLIP; only when the viewer has it)
  let root, grid, count, chipsBox, facetBox, pagerTop, pagerBot, page = 0, pages = 1, total = 0, size = 48, loading = false, ticketF = 0;
  const LABELS = { museum: "Museum", era: "Period", type: "Object type", medium: "Material", site: "Findspot" };

  const qs = (pg) => { const p = new URLSearchParams({ ...CF, page: pg, size: 48 }); for (const [k, v] of [...p]) if (v === "") p.delete(k); return p.toString(); };

  /* the numbered pages: Previous, 1 2 3 ... N, Next, and a box to jump to any page */
  function pageList(p, n) {
    if (n <= 9) return Array.from({ length: n }, (_, i) => i);
    const set = new Set([0, 1, n - 2, n - 1, p - 1, p, p + 1]);
    if (p <= 3) [2, 3, 4].forEach((x) => set.add(x));
    if (p >= n - 4) [n - 3, n - 4, n - 5].forEach((x) => set.add(x));
    const out = [...set].filter((x) => x >= 0 && x < n).sort((x, y) => x - y), res = [];
    out.forEach((x, i) => { if (i && x - out[i - 1] > 1) res.push(-1); res.push(x); });
    return res;
  }
  function drawPager(box) {
    box.innerHTML = ""; box.hidden = pages <= 1;
    if (pages <= 1) return;
    const go = (pg) => { if (pg !== page && pg >= 0 && pg < pages) load(pg, true); };
    const nav = (txt, pg, label) => { const b = el("button", { type: "button", class: "pg-btn nav", "aria-label": label, text: txt }); b.disabled = pg < 0 || pg >= pages; b.addEventListener("click", () => go(pg)); return b; };
    const row = el("div", { class: "pg-row" }, nav("‹ Previous", page - 1, "Previous page"));
    for (const x of pageList(page, pages)) {
      if (x < 0) { row.append(el("span", { class: "pg-gap", text: "…" })); continue; }
      const b = el("button", { type: "button", class: "pg-btn" + (x === page ? " on" : ""), text: String(x + 1), "aria-label": "Page " + (x + 1), "aria-current": x === page ? "page" : null });
      b.addEventListener("click", () => go(x)); row.append(b);
    }
    row.append(nav("Next ›", page + 1, "Next page"));
    const jump = el("form", { class: "pg-jump" }, el("label", { text: "Go to page " }),
      el("input", { class: "field", type: "number", min: "1", max: String(pages), value: String(page + 1), "aria-label": "Page number" }), el("span", { text: " of " + fmt(pages) }), el("button", { type: "submit", class: "pg-btn nav", text: "Go" }));
    jump.addEventListener("submit", (e) => { e.preventDefault(); const v = parseInt(jump.querySelector("input").value, 10); if (v >= 1 && v <= pages) go(v - 1); });
    box.append(row, jump);
  }

  async function load(pg, scroll) {
    const my = ++ticketF; loading = true;
    grid.classList.add("loading");
    try {
      const d = await (await fetch("/api/collection?" + qs(pg || 0))).json();
      if (my !== ticketF) return;
      if (d.error) throw new Error(d.error);
      page = d.page; pages = d.pages; total = d.total; size = d.size;
      grid.innerHTML = "";
      d.items.forEach((o, i) => grid.append(card(o, i)));
      facets(d.facets); chips();
      const a = page * size + 1, z = page * size + d.items.length;
      count.textContent = total ? (CF.look ? "the " : "") + fmt(total) + (CF.look ? " closest" : "") + (total === 1 ? " object" : " objects") + (pages > 1 ? " · showing " + fmt(a) + "–" + fmt(z) : "") : "No objects";
      drawPager(pagerTop); drawPager(pagerBot);
      if (!total) { pagerTop.hidden = pagerBot.hidden = true; grid.append(el("div", { class: "empty-state wide" }, use("wedjat", "", "0 0 130 100"), el("p", { text: "Nothing matches these filters." }), (() => { const b = el("button", { class: "btn ghost", type: "button", text: "Clear the filters" }); b.addEventListener("click", clearAll); return b; })())); }
      if (scroll) root.querySelector(".ctools").scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
    } catch (e) { toast(e.message || String(e), true); }
    finally { if (my === ticketF) { loading = false; grid.classList.remove("loading"); } }
  }

  function card(o, i) {
    const a = el("article", { class: "ocard", tabindex: "0", style: "--i:" + Math.min(i, 24), "aria-label": o.title });
    const img = gone(el("img", { src: photoUrl(o.row, 360), alt: "", loading: "lazy" }));
    const ph = el("div", { class: "ph" }, img);
    if (o.n_photos > 1) ph.append(el("span", { class: "badge", title: "Open it and move the mouse across the photo to turn them", text: o.n_photos + " photos · 3D" }));
    const act = el("div", { class: "acts" });
    const sim = el("button", { type: "button", class: "tb wide", title: "Find the objects that look like this one" }, use("i-search", "", "0 0 24 24"), "Similar");
    sim.addEventListener("click", (e) => { e.stopPropagation(); goto("identify"); run({ sample: { photo_row: o.row, row: o.row, title: o.title, period: o.period } }); });
    const cmp = el("button", { type: "button", class: "tb wide", title: "Put this photo in the Compare screen" }, use("i-compare", "", "0 0 24 24"), "Compare");
    cmp.addEventListener("click", (e) => { e.stopPropagation(); useInCompare(photoUrl(o.row, 1100), o.row, o.title, undefined, o.louvre ? o : null); if (Lens.pickFor) { Lens.pickFor = null; goto("compare"); } });
    act.append(sim, cmp); ph.append(act);
    a.append(ph, el("div", { class: "meta" }, el("h3", { class: "bih" }, biText(o.title || "Untitled", o.title_fr)),
      el("p", {}, o.louvre ? biText(o.period, o.period_fr) : [o.period, o.type].filter(Boolean).join(" \u00b7 ")),
      o.louvre && o.type && o.type !== o.title ? el("p", {}, biText(o.type, o.type_fr)) : null,       // a Louvre type that is the same words as the title is not repeated
      el("p", { class: "mus", text: o.museum + " · " + o.object_number }), o.louvre ? creditLine(o, "credit sm") : null));
    a.dataset.era = o.period;
    const open = () => openRecord(o.key, o.row);
    a.addEventListener("click", open); a.addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
    return a;
  }

  function facets(f) {
    facetBox.innerHTML = "";
    for (const key of ["museum", "era", "type", "medium", "site"]) {
      const list = f[key] || [], max = Math.max(1, ...list.map((p) => p[1]));
      const det = el("details", { class: "facet", open: (key === "museum" || key === "era" || CF[key]) ? true : null }, el("summary", {}, el("span", { text: LABELS[key] }), CF[key] ? el("em", { text: "1" }) : null));
      const box = el("div", { class: "facet-list" });
      for (const [val, n] of list) {
        const on = CF[key] === val;
        const b = el("button", { type: "button", class: "frow" + (key === "era" ? " era" : ""), "aria-pressed": on ? "true" : "false" }, el("span", { class: "fl", text: val }), el("span", { class: "fc", text: fmt(n) }));
        if (key === "era") b.append(el("i", { class: "fbar", style: "width:" + (n / max * 100).toFixed(1) + "%" }));
        b.addEventListener("click", () => { CF[key] = on ? "" : val; load(0); });
        box.append(b);
      }
      if (!list.length) box.append(el("p", { class: "none", text: "None in this selection" }));
      det.append(box); facetBox.append(det);
    }
  }
  function chips() {
    chipsBox.innerHTML = "";
    for (const k of ["museum", "era", "type", "medium", "site"]) if (CF[k]) {
      const b = el("button", { type: "button", class: "fchip" }, LABELS[k] + ": " + CF[k] + " ", use("i-close", "", "0 0 24 24")); b.addEventListener("click", () => { CF[k] = ""; load(0); }); chipsBox.append(b);
    }
    if (CF.q) { const b = el("button", { type: "button", class: "fchip" }, "Search: " + CF.q + " ", use("i-close", "", "0 0 24 24")); b.addEventListener("click", () => { CF.q = ""; root.querySelector(".csearch").value = ""; load(0); }); chipsBox.append(b); }
    if (CF.look) { const b = el("button", { type: "button", class: "fchip" }, "Looks like: " + CF.look + " ", use("i-close", "", "0 0 24 24")); b.addEventListener("click", () => { CF.look = ""; root.querySelector(".csearch").value = ""; load(0); }); chipsBox.append(b); }
    chipsBox.hidden = !chipsBox.children.length;
    setLangSwitch(/louvre/i.test(CF.museum));                  // EN / EN + FR / FR only while the Louvre is the chosen museum
  }
  function clearAll() { Object.assign(CF, { q: "", look: "", museum: "", era: "", type: "", medium: "", site: "" }); root.querySelector(".csearch").value = ""; load(0); }

  return {
    build(r) {
      root = r;
      const search = el("input", { class: "field csearch", type: "search", placeholder: "Search titles, types, materials, findspots…", "aria-label": "Search the collection" });
      let t; search.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => { CF[byLook ? "look" : "q"] = search.value.trim(); load(0); }, byLook ? 600 : 260); });
      let mode = null;
      if (status && status.text_search) {                                  // only when the CLIP fingerprints are loaded
        const bWords = el("button", { type: "button", "aria-pressed": "true", text: "Words in the records" });
        const bLook = el("button", { type: "button", "aria-pressed": "false", text: "What it looks like", title: "Describe the picture in a few words, for example: a seated cat, a blue bead, a gold collar" });
        const setMode = (look) => {
          if (look === byLook) return;
          byLook = look; bWords.setAttribute("aria-pressed", String(!look)); bLook.setAttribute("aria-pressed", String(look));
          CF.q = ""; CF.look = ""; search.value = "";
          search.placeholder = look ? "Describe it: a seated cat, a blue faience bead, a gold collar…" : "Search titles, types, materials, findspots…";
          search.setAttribute("aria-label", look ? "Describe what the object looks like" : "Search the collection"); sort.disabled = look; load(0);
        };
        bWords.addEventListener("click", () => setMode(false)); bLook.addEventListener("click", () => setMode(true));
        mode = el("div", { class: "seg", role: "group", "aria-label": "What the search looks at" }, bWords, bLook);
      }
      const sort = el("select", { class: "field", "aria-label": "Sort" }, el("option", { value: "oldest", text: "Oldest period first" }), el("option", { value: "title", text: "Title A to Z" }), el("option", { value: "photos", text: "Most photos first" }));
      sort.addEventListener("change", () => { CF.sort = sort.value; load(0); });
      count = el("span", { class: "ccount", text: "…" }); chipsBox = el("div", { class: "fchips", hidden: true });
      facetBox = el("div", { class: "facets" }); grid = el("div", { class: "ogrid" });
      pagerTop = el("nav", { class: "pager top", "aria-label": "Pages of the collection", hidden: true }); pagerBot = el("nav", { class: "pager", "aria-label": "Pages of the collection", hidden: true });
      const side = el("aside", { class: "cside" }, el("div", { class: "cside-in" }, el("div", { class: "cside-head" }, el("h2", { text: "Filters" }), (() => { const b = el("button", { class: "linkbtn", type: "button", text: "Clear all" }); b.addEventListener("click", clearAll); return b; })()), facetBox));
      root.append(el("div", { class: "page" },
        el("div", { class: "page-head" }, el("h1", { text: "The collection" }), el("p", { text: fmt(status.objects) + " objects with photos from " + museumWords(status) + ". Search, filter, open one, or ask the viewer for the objects that look like it." })),
        el("div", { class: "ctools" }, mode, search, sort, count), chipsBox,
        el("div", { class: "coll" }, side, el("div", { class: "cmain" }, pagerTop, grid, pagerBot))));
      load(0);
    },
    show() { setLangSwitch(/louvre/i.test(CF.museum)); },
    hide() { setLangSwitch(false); },
  };
})());
