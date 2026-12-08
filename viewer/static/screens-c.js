/* Reliability and How it works screens. */
"use strict";

const pc = (x) => Math.round(x * 1000) / 10 + "%";
let tipEl = null;
function tipShow(ev, title, lines) {
  if (!tipEl) { tipEl = el("div", { class: "tip", hidden: true }); document.body.append(tipEl); }
  tipEl.innerHTML = ""; tipEl.append(el("strong", { text: title }), ...lines.map((l) => el("span", { text: l }))); tipEl.hidden = false;
  const tw = tipEl.offsetWidth, th = tipEl.offsetHeight; let x = ev.clientX + 16, y = ev.clientY + 14; if (x + tw > innerWidth - 8) x = ev.clientX - tw - 16; if (y + th > innerHeight - 8) y = ev.clientY - th - 12;
  tipEl.style.left = x + "px"; tipEl.style.top = y + "px";
}
const tipHide = () => { if (tipEl) tipEl.hidden = true; };

/* =====================================================================================================
   Reliability: the measured numbers, drawn
   ===================================================================================================== */
registerScreen("reliability", (() => {
  const FIELD_NAMES = { era: "Period", type: "Object type", medium: "Material", site: "Findspot" };
  const COL = { era: "#2CC2B2", type: "#E3B94C", medium: "#E5705A", site: "#7FB0FF" };

  function retrievalChart(rel) {
    const rows = rel.retrieval, W = 820, rowH = 34, T = 36, L = 190, R = 70, H = T + rows.length * rowH + 30, x = (v) => L + v / 0.8 * (W - L - R);
    const s = svg("svg", { viewBox: "0 0 " + W + " " + H, class: "chart", role: "img", "aria-label": "How often the right object is found, by fingerprint" });
    for (let t = 0; t <= 0.8001; t += 0.2) s.append(svg("line", { x1: x(t), x2: x(t), y1: T - 8, y2: H - 28, stroke: "rgba(195, 205, 221,.22)" }), svg("text", { x: x(t), y: H - 10, "text-anchor": "middle", "font-size": 13, fill: "#C3CDDD", text: Math.round(t * 100) + "%" }));
    rows.forEach((r, i) => {
      const y = T + i * rowH + 6, g = svg("g", { class: "rrow" + (r.chosen ? " chosen" : "") });
      g.append(svg("text", { x: L - 12, y: y + 17, "text-anchor": "end", "font-size": 15, "font-weight": r.chosen ? 700 : 400, fill: r.chosen ? "#F6DC85" : "#F5EEDB", text: r.name.replace("dinov2", "DINOv2").replace("clip-b16:emb", "CLIP b16") + (r.chosen ? "  ★" : "") }));
      const seg = (a, b, col, op) => svg("rect", { x: x(a), y, width: Math.max(0, x(b) - x(a)), height: 24, fill: col, opacity: op });
      g.append(seg(0, r.r1, r.chosen ? "#E3B94C" : "#3A72D6", 1), seg(r.r1, r.r5, r.chosen ? "#E3B94C" : "#3A72D6", .72), seg(r.r5, r.r10, r.chosen ? "#E3B94C" : "#3A72D6", .42));
      g.append(svg("rect", { x: x(r.r1) - 1, y: y - 1, width: 2, height: 26, fill: "#0C131D" }));
      g.append(svg("text", { x: x(r.r10) + 8, y: y + 17, "font-size": 14, fill: "#F5EEDB", text: pc(r.r1) }));
      const hit = svg("rect", { x: 0, y: y - 6, width: W, height: rowH - 4, fill: "transparent" });
      hit.addEventListener("mousemove", (e) => tipShow(e, r.name, ["Right object first: " + pc(r.r1), "Within the first 5: " + pc(r.r5), "Within the first 10: " + pc(r.r10), "Mean reciprocal rank: " + r.mrr.toFixed(3)]));
      hit.addEventListener("mouseleave", tipHide); g.append(hit); s.append(g);
    });
    return s;
  }

  function binsChart(rel) {
    const B = rel.same_bins, W = 560, H = 270, L = 54, T = 20, Bt = 56, bw = (W - L - 20) / B.length, y = (v) => T + (1 - v) * (H - T - Bt);
    const s = svg("svg", { viewBox: "0 0 " + W + " " + H, class: "chart", role: "img", "aria-label": "How often the closest photo was the same object, by closeness" });
    for (let t = 0; t <= 1; t += 0.25) s.append(svg("line", { x1: L, x2: W - 14, y1: y(t), y2: y(t), stroke: "rgba(195, 205, 221,.22)" }), svg("text", { x: L - 8, y: y(t) + 5, "text-anchor": "end", "font-size": 13, fill: "#C3CDDD", text: Math.round(t * 100) + "%" }));
    B.forEach((b, i) => {
      const x0 = L + i * bw + 12, w = bw - 24, h = (H - T - Bt) * b.rate, g = svg("g", {});
      const lab = b.lo <= 0 ? "below 0.80" : b.lo >= 0.95 ? "0.95 +" : b.lo.toFixed(2) + "–" + b.hi.toFixed(2);
      g.append(svg("rect", { x: x0, y: y(b.rate), width: w, height: h, rx: 3, fill: i === B.length - 1 ? "#2CC2B2" : "#3A72D6" }), svg("text", { x: x0 + w / 2, y: y(b.rate) - 7, "text-anchor": "middle", "font-size": 15, "font-weight": 700, fill: "#F6DC85", text: Math.round(b.rate * 100) + "%" }),
        svg("text", { x: x0 + w / 2, y: H - 30, "text-anchor": "middle", "font-size": 14, fill: "#F5EEDB", text: lab }), svg("text", { x: x0 + w / 2, y: H - 12, "text-anchor": "middle", "font-size": 12.5, fill: "#C3CDDD", text: fmt(b.n) + " searches" }));
      const hit = svg("rect", { x: x0 - 6, y: T, width: w + 12, height: H - T - 34, fill: "transparent" });
      hit.addEventListener("mousemove", (e) => tipShow(e, "Closeness " + lab, ["The closest photo showed the same object " + pc(b.rate), fmt(b.n) + " searches in this band"])); hit.addEventListener("mouseleave", tipHide); g.append(hit); s.append(g);
    });
    return s;
  }

  function accuracyChart(rel) {
    const F = rel.calib.fields, W = 560, H = 340, L = 50, R = 108, T = 18, Bt = 58, x = (k) => L + (k - 1) / 4 * (W - L - R), y = (v) => T + (1 - v) * (H - T - Bt);
    const s = svg("svg", { viewBox: "0 0 " + W + " " + H, class: "chart", role: "img", "aria-label": "How often a guess is right, by how many of the five closest objects agree" });
    for (let t = 0; t <= 1; t += 0.25) s.append(svg("line", { x1: L, x2: W - R + 10, y1: y(t), y2: y(t), stroke: "rgba(195, 205, 221,.22)" }), svg("text", { x: L - 8, y: y(t) + 5, "text-anchor": "end", "font-size": 13, fill: "#C3CDDD", text: Math.round(t * 100) + "%" }));
    for (let k = 1; k <= 5; k++) s.append(svg("text", { x: x(k), y: H - 30, "text-anchor": "middle", "font-size": 14, fill: "#F5EEDB", text: k + " of 5" }));
    s.append(svg("text", { x: (L + W - R) / 2, y: H - 8, "text-anchor": "middle", "font-size": 14, fill: "#C3CDDD", text: "neighbours that agree on the answer" }));
    const shapes = { era: "c", type: "s", medium: "t", site: "d" };
    const mk = (kind, px, py, col, hollow) => { const a = { fill: hollow ? "#0C131D" : col, stroke: col, "stroke-width": 2.4 };
      return kind === "c" ? svg("circle", { cx: px, cy: py, r: 6, ...a }) : kind === "s" ? svg("rect", { x: px - 5.5, y: py - 5.5, width: 11, height: 11, ...a }) : kind === "t" ? svg("polygon", { points: [px, py - 7, px + 7, py + 5, px - 7, py + 5].join(" "), ...a }) : svg("polygon", { points: [px, py - 7, px + 7, py, px, py + 7, px - 7, py].join(" "), ...a }); };
    const ends = [];
    for (const f of ["era", "type", "medium", "site"]) {
      const pts = []; for (let k = 1; k <= 5; k++) { const o = F[f].by_k[String(k)]; if (o) pts.push({ k, v: o.accuracy, n: o.n }); }
      s.append(svg("polyline", { points: pts.map((p) => x(p.k) + "," + y(p.v)).join(" "), fill: "none", stroke: COL[f], "stroke-width": 2.6, "stroke-linejoin": "round" }));
      for (const p of pts) { const m = mk(shapes[f], x(p.k), y(p.v), COL[f], p.n < 100); m.addEventListener("mousemove", (e) => tipShow(e, FIELD_NAMES[f] + ", " + p.k + " of 5 agree", ["Right " + pc(p.v) + " of the time", fmt(p.n) + " later acquisitions" + (p.n < 100 ? " (few, so uncertain)" : "")])); m.addEventListener("mouseleave", tipHide); s.append(m); }
      const lp = pts[pts.length - 1]; if (lp) ends.push({ f, y: y(lp.v) });
    }
    ends.sort((a, b) => a.y - b.y);                                  // end-of-line names, pushed apart so they never overlap
    for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 19) ends[i].y = ends[i - 1].y + 19;
    for (const e of ends) s.append(svg("text", { x: x(5) + 14, y: e.y + 5, "font-size": 15, "font-weight": 700, fill: COL[e.f], text: FIELD_NAMES[e.f] }));
    return s;
  }

  function pairsChart(rel) {
    const P = rel.pairs, W = 560, H = 150, L = 150, R = 16, x = (v) => L + clamp(v, 0, 1) * (W - L - R);
    const s = svg("svg", { viewBox: "0 0 " + W + " " + H, class: "chart", role: "img", "aria-label": "Closeness of photo pairs of the same object and of different objects" });
    for (const t of [0, 0.2, 0.4, 0.6, 0.8, 1]) s.append(svg("line", { x1: x(t), x2: x(t), y1: 12, y2: H - 28, stroke: "rgba(195, 205, 221,.22)" }), svg("text", { x: x(t), y: H - 8, "text-anchor": "middle", "font-size": 13, fill: "#C3CDDD", text: t.toFixed(1) }));
    for (const [name, q, col, y] of [["Same object", P.same_q, "#2CC2B2", 44], ["Different objects", P.diff_q, "#E5705A", 100]]) {
      s.append(svg("text", { x: L - 12, y: y + 5, "text-anchor": "end", "font-size": 15, fill: "#F5EEDB", "font-weight": 700, text: name }), svg("line", { x1: x(q[0]), x2: x(q[4]), y1: y, y2: y, stroke: col, "stroke-width": 3 }),
        svg("rect", { x: x(q[1]), y: y - 12, width: x(q[3]) - x(q[1]), height: 24, rx: 3, fill: col, opacity: .88 }), svg("line", { x1: x(q[2]), x2: x(q[2]), y1: y - 15, y2: y + 15, stroke: "#0C131D", "stroke-width": 3 }));
      const hit = svg("rect", { x: x(q[0]), y: y - 18, width: x(q[4]) - x(q[0]), height: 36, fill: "transparent" });
      hit.addEventListener("mousemove", (e) => tipShow(e, name, ["Middle half: " + q[1].toFixed(2) + " to " + q[3].toFixed(2), "Median: " + q[2].toFixed(2), "10th to 90th percentile: " + q[0].toFixed(2) + " to " + q[4].toFixed(2)])); hit.addEventListener("mouseleave", tipHide); s.append(hit);
    }
    return s;
  }

  /* the Egyptian check: how it did on groups it never saw while it was tested */
  const GROUP_NAMES = { met_greek_roman: "Greek and Roman (Met)", met_near_east: "Near Eastern (Met)", met_islamic: "Islamic (Met)", met_asian: "Asian (Met)", met_medieval: "Medieval (Met)", met_arms: "Arms and armor (Met)",
    met_euro_decor: "European decorative arts (Met)", met_africa_oceania_americas: "Africa, Oceania, Americas (Met)", met_music: "Musical instruments (Met)", met_american: "American art (Met)", met_costume: "Costume (Met)",
    met_paintings: "European paintings (Met)", met_photos: "Photographs (Met)", met_prints: "Drawings and prints (Met)", cleveland_other: "Other Cleveland departments", commons_random: "Random Wikimedia Commons photos",
    met: "Egyptian, Met", cleveland: "Egyptian, Cleveland", louvre: "Egyptian, Louvre" };
  const groupName = (g) => { const held = / \(museum held out\)$/.test(g), b = g.replace(/ \(museum held out\)$/, ""); return (GROUP_NAMES[b] || b.replace(/_/g, " ")) + (held ? ": never seen" : ""); };
  function gatePanel(G) {
    const p = el("section", { class: "panel wide" }, el("h3", { text: "Is it an Egyptian museum piece?" }));
    if (!G || !G.on) { p.append(el("p", { class: "sub", text: "The Egyptian check is switched off or has not been trained yet. Run Train-EgyptGate.py, then start the viewer again." })); return p; }
    p.append(el("p", { class: "sub", text: "Before guessing anything, the viewer asks whether the photo looks like an Egyptian museum piece. Each bar is one group of photos the check had not seen when it was tested: green is the right answer, red is a mistake. The check always answers yes or no. The number is the share answered right." + (G.t !== undefined ? " It says yes from " + Math.round(G.t * 100) + "%." : "") }));
    if (!G.groups || !G.groups.length) { p.append(el("p", { class: "foot", text: "The result tables (egypt_gate_groups.csv) were not found next to the model file." })); return p; }
    const section = (title, rows) => {
      if (!rows.length) return;
      p.append(el("h4", { class: "gate-sub", text: title }));
      const box = el("div", { class: "gate-rows" });
      for (const r of rows) {
        const n = r.n || 1, w = (k) => (100 * k / n).toFixed(1) + "%";
        box.append(el("div", { class: "gate-row" }, el("span", { class: "gname", text: groupName(r.group), title: groupName(r.group) }),
          el("span", { class: "gbar", role: "img", "aria-label": groupName(r.group) + ": " + r.first + " right, " + r.last + " wrong, of " + r.n, title: fmt(r.n) + " photos: " + r.first + " right, " + r.last + " wrong" },
            el("i", { class: "good", style: "width:" + w(r.first) }), el("i", { class: "bad", style: "width:" + w(r.last) })),
          el("span", { class: "gnum", text: Math.round(100 * r.first / n) + "% of " + fmt(r.n) })));
      }
      p.append(box);
    };
    const held = (r) => /museum held out/.test(r.group);
    section("Things that are not Egyptian: the right answer is \u201cno\u201d", G.groups.filter((r) => r.truth === "not_egyptian"));
    section("Egyptian museum pieces: the right answer is \u201cyes\u201d", G.groups.filter((r) => r.truth === "egyptian" && !held(r)));
    section("A whole Egyptian museum the check never saw", G.groups.filter(held));
    if (G.ablation && G.ablation.length) {
      p.append(el("h4", { class: "gate-sub", text: "What each kind of evidence adds" }),
        el("p", { class: "sub", text: "How well each evidence tells an Egyptian piece from a group of other photos, averaged over the groups (1.00 is perfect, 0.50 is a coin flip). The worst group shows where it is weakest." }));
      const t = el("table", { class: "gate-abl" }, el("tr", {}, ...["Evidence used", "Average", "Worst group", ""].map((h) => el("th", { text: h }))));
      G.ablation.forEach((r, i) => t.append(el("tr", { class: i === G.ablation.length - 1 ? "last" : "" }, el("td", { text: r.name }), el("td", { text: r.mean.toFixed(3) }), el("td", { text: r.worst.toFixed(3) }), el("td", { text: groupName(r.worst_group) }))));
      p.append(t);
    }
    return p;
  }

  return {
    async build(root) {
      const rel = await loadRel(), C = rel.calib, chosen = rel.retrieval.find((r) => r.chosen) || rel.retrieval[rel.retrieval.length - 1];
      const big = (n, l) => el("div", { class: "bigstat" }, el("b", { text: n }), el("span", { text: l }));
      const leg = (items) => el("div", { class: "legend-row" }, ...items.map(([c, t, o]) => el("span", {}, el("i", { style: "background:" + c + ";opacity:" + (o || 1) }), t)));
      root.append(el("div", { class: "page" },
        el("div", { class: "page-head" }, el("h1", { text: "How far can you trust it?" }),
          el("p", { text: "Every number on this page was measured, not assumed. Hover a bar or a point for the detail." })),
        el("div", { class: "bigstats" }, big(fmt(rel.objects), "objects searched"), big(fmt(rel.photos), "usable photos"), big(pc(chosen.r1), "right object found first"), big(pc(chosen.r5), "right object in the first five"), big(pc(C.fields.era.overall), "period right (time-forward)")),
        el("div", { class: "rel-grid" },
          el("section", { class: "panel wide" }, el("h3", { text: "Finding the right object" }), el("p", { class: "sub", text: "Each photo of " + fmt(rel.n_queries) + " was hidden and searched for. The bar shows how often its own object came back first (solid), within five (medium) and within ten (light). The star marks the fingerprint the viewer uses; larger models did not help." }),
            leg([["#3A72D6", "First place"], ["#3A72D6", "Within 5", .72], ["#3A72D6", "Within 10", .42]]), retrievalChart(rel)),
          gatePanel(rel.gate),
          el("section", { class: "panel" }, el("h3", { text: "How close must a match be?" }), el("p", { class: "sub", text: "When the closest photo is closer, it more often shows the same object. This is what the closeness gauge on the Identify screen is read against." }), binsChart(rel),
            el("p", { class: "foot", text: "Below " + rel.unusual_below.toFixed(2) + " the viewer says the photo is unlike the collection: only 1 object in 100 has a nearest neighbour that far." })),
          el("section", { class: "panel" }, el("h3", { text: "How good is each guess?" }), el("p", { class: "sub", text: "Measured on " + fmt(C.fields.era.queries) + " objects acquired after the ones searched. The more of the five closest objects agree, the more often the answer is right. Hollow points rest on fewer than 100 objects." }), accuracyChart(rel)),
          el("section", { class: "panel" }, el("h3", { text: "Same object or different?" }), el("p", { class: "sub", text: "Closeness of two photos of the same object compared with two photos of different objects. The overlap in the middle is why twins and look-alikes get mixed up." }), leg([["#2CC2B2", "Same object"], ["#E5705A", "Different objects"]]), pairsChart(rel)),
          el("section", { class: "panel" }, el("h3", { text: "What these numbers do not say" }),
            el("ul", { class: "plain" },
              el("li", { text: "They are for museum photographs. A phone photo of a shelf, a street or a shop window has not been tested yet; expect lower closeness and lower confidence." }),
              el("li", { text: "A close match means the objects look alike, not that they are the same, nor that either is genuine." }),
              el("li", { text: "The Egyptian check looks for museum pieces. A pyramid, a temple or a holiday snapshot is Egyptian but not a museum piece, and may be answered \u201cno\u201d. Greek, Roman and Egyptian-style pieces are the hardest cases: see the groups above." }),
              el("li", { text: "In the older leave-one-out test the period looked 77% right. The time-forward test, which only searches objects acquired earlier, gives " + pc(C.fields.era.overall) + ". The viewer uses the lower, honest figure." }),
              el("li", { text: "For the findspot, a model that only reads the museum's table reached 54% where the images alone reach 38%. The images are best used to find similar objects, not to name the findspot." })))),
      ));
    },
    hide() { tipHide(); },
  };
})());

/* =====================================================================================================
   How it works: the five steps, animated
   ===================================================================================================== */
registerScreen("how", (() => {
  let root, stepNo = 0, timer = null, panel, rail, auto = true, rel = null, atlasD = null;
  const STEPS = [
    ["It looks", "The photo is shrunk to 224 × 224 pixels and cut into a grid of 256 small patches. A vision model, DINOv2, reads every patch."],
    ["It makes a fingerprint", "The model turns the whole picture into a list of 1,536 numbers, a fingerprint of its shape, material and surface. Two photos of the same thing give lists that look alike."],
    ["It searches the collection", "The fingerprint is measured against every object in the collection. Objects that look alike sit close together; the five nearest to your photo are the answer."],
    ["The neighbours vote", "Each of the five nearest objects votes for a period, an object type, a material and a findspot. One ankh for each that agrees."],
    ["It weighs its answer", "A vote is not a probability. The viewer looks up how often a vote like this was right in our own tests and shows that number, so a weak answer says it is weak."],
  ];

  function visual(i) {
    const box = el("div", { class: "hv hv" + i });
    const src = S.url || (status.samples[0] ? photoUrl(status.samples[0].photo_row, 600) : null);
    if (i === 0) {
      const s = svg("svg", { viewBox: "0 0 320 320", class: "hv-svg" });
      s.append(svg("image", { href: src || "", x: 20, y: 20, width: 280, height: 280, preserveAspectRatio: "xMidYMid slice" }));
      for (let k = 0; k <= 16; k++) { const p = 20 + k * 17.5; s.append(svg("line", { x1: p, x2: p, y1: 20, y2: 300, stroke: "#F6DC85", "stroke-width": .8, opacity: .8, class: "gl", style: "--d:" + k * 40 + "ms" }), svg("line", { y1: p, y2: p, x1: 20, x2: 300, stroke: "#F6DC85", "stroke-width": .8, opacity: .8, class: "gl", style: "--d:" + k * 40 + "ms" })); }
      for (let n = 0; n < 40; n++) s.append(svg("rect", { x: 20 + (n * 7 % 16) * 17.5, y: 20 + ((n * 11 + 3) % 16) * 17.5, width: 17.5, height: 17.5, fill: "#2CC2B2", class: "shim", style: "--d:" + (n * 130) + "ms" }));
      box.append(s, el("p", { class: "cap", text: "16 × 16 patches" }));
    } else if (i === 1) {
      const real = current && current.fp, vals = real || Array.from({ length: 96 }, (_, k) => Math.sin(k * 1.7) * Math.cos(k * 0.37) * 0.8);
      const s = svg("svg", { viewBox: "0 0 480 220", class: "hv-svg" }), mx = Math.max(...vals.map(Math.abs)) || 1;
      vals.forEach((v, k) => { const h = Math.abs(v) / mx * 90 + 4; s.append(svg("rect", { x: 10 + k * 4.9, y: v >= 0 ? 110 - h : 110, width: 3.4, height: h, fill: v >= 0 ? "#E3B94C" : "#2CC2B2", class: "bar", style: "--d:" + k * 18 + "ms" })); });
      s.append(svg("line", { x1: 8, x2: 472, y1: 110, y2: 110, stroke: "#C3CDDD", opacity: .4 }));
      box.append(s, el("p", { class: "cap", text: real ? "96 of the 1,536 numbers of the last photo you analysed" : "An illustration. Analyse a photo and its own numbers appear here." }));
    } else if (i === 2) {
      const s = svg("svg", { viewBox: "0 0 480 320", class: "hv-svg" });
      if (atlasD) {
        const nn = 520, step = Math.floor(atlasD.n / nn), xs = atlasD.x, ys = atlasD.y, minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
        const X = (v) => 24 + (v - minx) / (maxx - minx) * 432, Y = (v) => 20 + (v - miny) / (maxy - miny) * 280;
        for (let k = 0; k < atlasD.n; k += step) s.append(svg("circle", { cx: X(xs[k]), cy: Y(ys[k]), r: 2.4, fill: PALETTE[atlasD.e[k] % PALETTE.length], opacity: .7 }));
        const a = current && current.atlas ? current.atlas : { x: (minx + maxx) / 2, y: (miny + maxy) / 2, near: [] };
        const qx = X(a.x), qy = Y(a.y);
        s.append(svg("line", { x1: 0, x2: 480, y1: 0, y2: 0, stroke: "#F6DC85", "stroke-width": 2, class: "sweep" }));
        const ne = a.near.length ? a.near : [..."01234"].map((_, k) => ({ x: a.x + Math.cos(k * 1.26) * 0.25, y: a.y + Math.sin(k * 1.26) * 0.25 }));
        ne.forEach((n, k) => { s.append(svg("line", { x1: qx, y1: qy, x2: X(n.x), y2: Y(n.y), stroke: "#F6DC85", "stroke-width": 1.6, "stroke-dasharray": "5 4", class: "reach", style: "--d:" + (1100 + k * 160) + "ms" }), svg("circle", { cx: X(n.x), cy: Y(n.y), r: 8, fill: "none", stroke: "#F6DC85", "stroke-width": 2, class: "reach", style: "--d:" + (1100 + k * 160) + "ms" })); });
        s.append(svg("circle", { cx: qx, cy: qy, r: 7, fill: "#F6DC85", stroke: "#0C131D", "stroke-width": 2.5 }));
      } else s.append(svg("text", { x: 240, y: 160, "text-anchor": "middle", fill: "#C3CDDD", text: "Loading the map…" }));
      box.append(s, el("p", { class: "cap", text: (current && current.atlas ? "Your last photo among " : "A sample of ") + "the collection; each point is an object" }));
    } else if (i === 3) {
      const g = current && current.guesses && current.guesses.era, agree = g ? g.agree : 4, val = g ? g.value : "New Kingdom";
      const nbs = current && current.neighbour_periods ? current.neighbour_periods : [val, val, val, val, "Middle Kingdom"];
      const row = el("div", { class: "votes" });
      nbs.slice(0, 5).forEach((p, k) => row.append(el("div", { class: "vote" + (p === val ? " yes" : ""), style: "--d:" + k * 260 + "ms" }, use("ankh", "", "0 0 24 38"), el("span", { text: p }))));
      box.append(row, el("p", { class: "tally", text: agree + " of 5 say " + val }), el("p", { class: "cap", text: g ? "From your last photo" : "An example" }));
    } else {
      const F = rel.calib.fields.era, g = current && current.guesses && current.guesses.era, k = g ? g.agree : 4, acc = (F.by_k[String(k)] || { accuracy: 0.7 }).accuracy;
      const W = 480, H = 200, bars = [1, 2, 3, 4, 5].map((n) => (F.by_k[String(n)] || { accuracy: 0 }).accuracy), s = svg("svg", { viewBox: "0 0 " + W + " " + H, class: "hv-svg" });
      bars.forEach((v, n) => { const x = 50 + n * 80, h = v * 130; s.append(svg("rect", { x, y: 160 - h, width: 56, height: h, fill: n + 1 === k ? "#E3B94C" : "#3A72D6", class: "bar", style: "--d:" + n * 150 + "ms" }), svg("text", { x: x + 28, y: 152 - h, "text-anchor": "middle", fill: "#F5EEDB", "font-size": 15, "font-weight": 700, text: Math.round(v * 100) + "%" }), svg("text", { x: x + 28, y: 182, "text-anchor": "middle", fill: "#C3CDDD", "font-size": 14, text: (n + 1) + " of 5" })); });
      box.append(s, el("p", { class: "tally", text: "When " + k + " of 5 agree, the period was right " + Math.round(acc * 100) + "% of the time" }), el("p", { class: "cap", text: "Measured on later acquisitions, not guessed" }));
    }
    return box;
  }

  function showStep(i) {
    stepNo = i; rail.querySelectorAll("button").forEach((b, k) => b.classList.toggle("on", k === i));
    panel.innerHTML = ""; panel.append(el("h2", { text: STEPS[i][0] }), el("p", { class: "lead", text: STEPS[i][1] }), visual(i));
    panel.classList.remove("fresh"); void panel.offsetWidth; panel.classList.add("fresh");
  }
  function play() { clearInterval(timer); if (auto && !reduced()) timer = setInterval(() => showStep((stepNo + 1) % STEPS.length), 7000); }

  return {
    async build(r) {
      root = r; rel = await loadRel(); fetch("/api/atlas").then((x) => x.json()).then((d) => { atlasD = d; if (!root.hidden && stepNo === 2) showStep(2); });
      rail = el("div", { class: "how-rail" }); panel = el("div", { class: "how-panel" });
      STEPS.forEach((s, i) => { const b = el("button", { type: "button", class: "how-step" }, el("span", { class: "no", text: String(i + 1) }), el("span", { text: s[0] })); b.addEventListener("click", () => { auto = false; clearInterval(timer); showStep(i); }); rail.append(b); });
      const ap = el("button", { class: "btn ghost", type: "button", text: "Pause the tour" }); ap.addEventListener("click", () => { auto = !auto; ap.textContent = auto ? "Pause the tour" : "Play the tour"; play(); });
      root.append(el("div", { class: "page" }, el("div", { class: "page-head" }, el("h1", { text: "How it works" }), el("p", { text: "Five steps from a photo to an answer that says how much to trust it." })), el("div", { class: "how" }, el("div", {}, rail, ap), panel)));
      showStep(0); if (!root.hidden) play();
    },
    show() { if (rail) { showStep(stepNo); play(); } },
    hide() { clearInterval(timer); },
  };
})());
