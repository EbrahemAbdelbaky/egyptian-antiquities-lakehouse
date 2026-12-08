/* The shell: side navigation, the router, the session history and the printable report. */
"use strict";
const NAV = [
  { group: "Identify", items: [
    { id: "identify", label: "Identify", icon: "wedjat", vb: "0 0 130 100", tip: "Show it a photo" },
    { id: "compare", label: "Compare", icon: "cubit", vb: "0 0 108 30", tip: "Put two photos side by side" },
    { id: "ask", label: "Ask", icon: "ask", vb: "0 0 56 52", tip: "Ask a question about an object, with or without a photo" } ] },
  { group: "Explore the collection", items: [
    { id: "collection", label: "Collection", icon: "cartouche", vb: "0 0 40 56", tip: "Browse and filter every object" },
    { id: "atlas", label: "Atlas", icon: "scarab", vb: "0 0 64 56", tip: "Every object on one map" } ] },
  { group: "Verify", items: [
    { id: "challenge", label: "Live test", icon: "ankh", vb: "0 0 24 38", tip: "Hide a photo, let the viewer answer, check the record" },
    { id: "reliability", label: "Reliability", icon: "feather", vb: "0 0 20 52", tip: "The measured numbers" },
    { id: "how", label: "How it works", icon: "scroll", vb: "0 0 48 56", tip: "The method, step by step" } ] },
];
const Screens = {};                                              // id -> { build(root), show(root), hide(root) }
const Built = {};
const Lens = { slotA: null, slotB: null };                       // photos waiting in the Compare screen
function registerScreen(id, def) { Screens[id] = def; }

/* ---------- the rail */
(function buildRail() {
  const nav = $("nav");
  let n = 0;
  for (const g of NAV) {
    const box = el("div", { class: "group" }, el("h4", { text: g.group }));
    for (const it of g.items) {
      n++;
      const b = el("button", { type: "button", class: "nav-item", "data-id": it.id, title: it.tip + " (Alt+" + n + ")" },
        use(it.icon, "ni", it.vb), el("span", { class: "lbl", text: it.label }));
      b.addEventListener("click", () => goto(it.id));
      box.append(b);
    }
    nav.append(box);
  }
})();
const goto = (id) => { if (location.hash === "#/" + id) route(); else location.hash = "#/" + id; };
function route() {
  let id = (location.hash.match(/^#\/([a-z]+)/) || [])[1] || "identify";
  if (!document.getElementById("s-" + id)) id = "identify";
  const root = $("s-" + id);
  document.querySelectorAll(".screen").forEach((s) => { if (s !== root && !s.hidden) { s.hidden = true; const d = Screens[s.dataset.screen]; if (d && d.hide) d.hide(s); } });
  root.hidden = false;
  root.classList.remove("enter"); void root.offsetWidth; root.classList.add("enter");
  const d = Screens[id];
  if (d) {
    Ready.then(() => {
      if (!Built[id]) { Built[id] = true; d.build(root); }
      if (d.show) d.show(root);
    });
  }
  document.querySelectorAll(".nav-item[data-id]").forEach((b) => { if (b.dataset.id === id) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  const item = NAV.flatMap((g) => g.items).find((i) => i.id === id);
  $("crumb").textContent = item ? item.label : "";
  document.title = (item ? item.label + " · " : "") + "Provenance Lakehouse · Image lab";
  closeRail();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
function openRail() { $("rail").classList.add("open"); $("scrim").hidden = false; }
function closeRail() { $("rail").classList.remove("open"); if ($("history").hidden) $("scrim").hidden = true; }
$("menuBtn").addEventListener("click", openRail);
$("scrim").addEventListener("click", () => { closeRail(); closeHistory(); });
document.addEventListener("keydown", (e) => {
  if (e.altKey && /^[1-8]$/.test(e.key) && !e.ctrlKey) {
    const it = NAV.flatMap((g) => g.items)[Number(e.key) - 1]; if (it) { e.preventDefault(); goto(it.id); }
  }
  if (e.key === "Escape" && !$("history").hidden) closeHistory();
});

/* ---------- history: every photo analysed in this session (kept in memory only, gone when the tab closes) */
const Hist = {
  items: [],
  add(d, url, sample) {
    const v = d.verdict, nb = d.neighbours[0], gk = d.gate && d.gate.on && !d.gate.in_collection ? d.gate.kind : "";
    const it = { id: Date.now() + Math.random(), at: new Date(), url, d, sample, gk,
      title: v.kind === "exact" ? v.object.title : gk === "outside" ? "Not an Egyptian museum piece" : (nb ? nb.title : "No result"), kind: v.kind, sim: v.sim,
      period: d.guesses.era && d.guesses.era.value, n: S.queries ? S.queries.length : 1 };
    this.items = [it, ...this.items.filter((x) => x.url !== url)].slice(0, 14);
    KEEP.clear(); this.items.forEach((x) => { if (x.url.startsWith("blob:")) KEEP.add(x.url); });
    $("histN").textContent = this.items.length; this.render();
  },
  render() {
    const box = $("history"); box.innerHTML = "";
    box.append(el("div", { class: "hist-head" }, el("h2", { text: "This session" }),
      el("button", { class: "tb", type: "button", "aria-label": "Close", onclick: "closeHistory()" }, use("i-close", "", "0 0 24 24"))));
    box.append(el("p", { class: "hist-note", text: "Photos you analysed since this page opened. They stay in this tab only and are forgotten when it closes." }));
    if (!this.items.length) { box.append(el("p", { class: "hist-empty", text: "Nothing yet. Analyse a photo and it appears here." })); return; }
    const list = el("div", { class: "hist-list" });
    for (const it of this.items) {
      const b = el("button", { type: "button", class: "hist-item" }, el("img", { src: it.url.startsWith("blob:") ? it.url : it.url, alt: "" }),
        el("div", {}, el("strong", { text: it.title }), el("span", { text: (it.kind === "exact" ? "In the collection" : it.gk === "outside" ? "Egyptian check: no" : "Closeness " + it.sim.toFixed(2)) + (it.period && it.gk !== "outside" ? " · " + it.period : "") }),
          el("em", { text: it.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) + (it.n > 1 ? " · " + it.n + " photos" : "") })));
      b.addEventListener("click", () => { closeHistory(); goto("identify"); restoreEntry(it); });
      list.append(b);
    }
    box.append(list);
    if (this.items.length >= 2) {
      const cmp = el("button", { class: "btn ghost", type: "button", text: "Compare the two latest photos" });
      cmp.addEventListener("click", () => { closeHistory(); useInCompare(this.items[0].url, null, this.items[0].title); useInCompare(this.items[1].url, null, this.items[1].title); goto("compare"); });
      box.append(cmp);
    }
  },
};
function openHistory() { Hist.render(); $("history").hidden = false; $("scrim").hidden = false; requestAnimationFrame(() => $("history").classList.add("open")); }
function closeHistory() { $("history").classList.remove("open"); setTimeout(() => { $("history").hidden = true; if (!$("rail").classList.contains("open")) $("scrim").hidden = true; }, 220); }
$("histBtn").addEventListener("click", openHistory);
function restoreEntry(it) {
  ticket++; current = it.d; S.url = it.url; S.queries = [{ url: it.url, md5: it.d.photo.md5, row: it.sample ? it.sample.row : undefined }];
  setStage(it.url, false); render(it.d, it.sample);
}

/* ---------- a photo into the Compare screen from anywhere */
function useInCompare(url, row, label, md5, credit) {
  const item = { url, row, label, md5, credit: credit || null };
  if (!Lens.slotA) Lens.slotA = item; else if (!Lens.slotB) Lens.slotB = item; else { Lens.slotA = Lens.slotB; Lens.slotB = item; }
  if (Built.compare && Screens.compare.refresh) Screens.compare.refresh();
  toast("Added to Compare" + (label ? ": " + label : ""));
}

/* ---------- printable report */
function printReport() {
  if (!current) { toast("Analyse a photo first.", true); return; }
  const d = current, v = d.verdict, area = el("div", { id: "printArea" }), g = d.gate && d.gate.on && !d.gate.in_collection ? d.gate : null;
  area.append(el("h1", { text: "Image analysis report" }), el("p", { class: "pr-sub", text: "Provenance Lakehouse · Image lab · " + new Date().toLocaleString() }));
  const top = el("div", { class: "pr-top" });
  if (S.url) top.append(el("img", { src: S.url, alt: "The analysed photo" }));
  const heads = { exact: "This photo is in the collection", strong: "A very close match", good: "A close match", similar: "Similar objects found", unusual: "This photo is unlike the collection" };
  top.append(el("div", {}, el("h2", { text: g && g.kind === "outside" ? (g.note === "quality" ? "This photo cannot be checked" : "This is not an Egyptian museum piece") : heads[v.kind] }),
    g && g.kind === "outside" ? null : el("p", { text: v.kind === "exact" ? "The file is identical to a photo held for “" + v.object.title + "”." : "Closeness to the nearest object: " + v.sim.toFixed(2) + (v.same_object_rate !== undefined ? ". In our tests a closest photo this close showed the same object " + Math.round(v.same_object_rate * 100) + "% of the time." : ".") })));
  const gateList = () => { const ul = el("ul"); for (const r of g.reasons) ul.append(el("li", { text: r.name + ": " + r.text })); return ul; };
  if (g && g.kind === "outside") {                              // no guesses for a photo that is not an Egyptian museum piece
    area.append(top, el("h2", { text: "Why the viewer says this" }), gateList(),
      el("p", { text: "Put together: " + Math.round(g.p * 100) + "% Egyptian. From " + Math.round(g.t * 100) + "% the viewer says yes, below that it says no." }),
      el("p", { text: g.note === "quality" ? "The photo is too poor to be checked. This is not a claim that the piece is not Egyptian." : "No period, material, findspot or similar objects are given for a piece that is not Egyptian." }));
    return finishPrint(area);
  }
  area.append(top);
  if (g) area.append(el("h2", { text: "Is it an Egyptian museum piece?" }), gateList(), el("p", { text: "Put together: " + Math.round(g.p * 100) + "% Egyptian (yes from " + Math.round(g.t * 100) + "%)." + (g.kind === "forced" ? " The check said no; the answers above were asked for anyway, so read them as guesses." : "") }));
  area.append(el("h2", { text: "Best guess" }));
  const t = el("table", { class: "pr-table" }, el("tr", {}, ...["", "Guess", "Neighbours that agree", "Right in our tests", "Confidence"].map((h) => el("th", { text: h }))));
  for (const [f, label] of FIELDS) { const g = d.guesses[f]; if (!g) continue;
    t.append(el("tr", {}, el("td", { text: label }), el("td", { text: g.value || "no clear answer" }), el("td", { text: g.agree + " of " + g.of }), el("td", { text: g.measured_accuracy === null || g.measured_accuracy === undefined ? "\u2013" : Math.round(g.measured_accuracy * 100) + "%" }), el("td", { text: LEVEL[g.confidence] || g.confidence }))); }
  area.append(t, el("h2", { text: "The five closest objects" }));
  const grid = el("div", { class: "pr-nb" });
  for (const n of d.neighbours) grid.append(el("div", {}, n.photo_row !== null && n.photo_row !== undefined ? el("img", { src: photoUrl(n.photo_row, 360), alt: "" }) : null,
    el("strong", { text: n.title }), el("span", { text: n.museum + " · " + n.object_number }), n.louvre ? el("span", { text: (n.credit || "\u00a9 Mus\u00e9e du Louvre") + (n.permalink ? " \u2013 " + n.permalink : "") }) : null, el("span", { text: [n.period, n.type, n.findspot].filter(Boolean).join(" · ") }), el("span", { text: "Closeness " + n.similarity.toFixed(2) })));
  area.append(grid, el("h2", { text: "Why this suggestion" }));
  const ul = el("ul"); for (const w of d.why) ul.append(el("li", { text: w })); area.append(ul);
  area.append(el("h2", { text: "What this cannot tell you" })); const ul2 = el("ul"); for (const w of d.limits) ul2.append(el("li", { text: w })); area.append(ul2);
  finishPrint(area);
}
function finishPrint(area) {
  document.body.append(area); document.body.classList.add("printing");
  const done = () => { document.body.classList.remove("printing"); area.remove(); window.removeEventListener("afterprint", done); };
  window.addEventListener("afterprint", done);
  setTimeout(() => window.print(), 350);                          // let the photos load first
}

/* a photo dropped or pasted anywhere: Compare takes it into the next free slot, every other screen sends it to Identify */
const currentScreen = () => { const s = document.querySelector(".screen:not([hidden])"); return s ? s.dataset.screen : "identify"; };
function routeFile(f) {
  if (currentScreen() === "compare" && Built.compare) { Screens.compare.take(f); return; }
  if (currentScreen() !== "identify") goto("identify");
  run({ file: f });
}

window.addEventListener("load", route);                         // after every screen file has registered itself
