/* Provenance Lakehouse · Image detector — front end (no libraries, no network calls except to this local server) */
"use strict";
const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const fmt = (n) => Number(n).toLocaleString("en-US");
const FIELDS = [["era", "Period"], ["type", "Object type"], ["medium", "Material"], ["site", "Findspot"]];
const LEVEL = { high: "High", fair: "Fair", low: "Low", "very low": "Very low" };
const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
let status = null, current = null, ticket = 0, lastText = "";
const S = { url: null, key: null, rows: [], active: null, baseRow: null, dirty: false, queries: [] };   // queries: the photos used in this search   // what the top box is showing

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v; else if (k === "text") e.textContent = v; else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k !== null && k !== undefined) e.append(k.nodeType ? k : document.createTextNode(k));
  return e;
}
function svg(tag, attrs, ...kids) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) { if (k === "text") e.textContent = v; else e.setAttribute(k, v); }
  for (const k of kids) if (k) e.append(k);
  return e;
}
const use = (id, cls, vb) => { const s = svg("svg", { class: cls, viewBox: vb, "aria-hidden": "true" }); s.append(svg("use", { href: "#" + id })); return s; };
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const pos = (s) => clamp((s - 0.5) / 0.5, 0, 1);              // closeness 0.5 .. 1.0 along the scale
const KEEP = new Set();                                          // blob addresses still used by the history
const dropBlob = (u) => { if (u && u.startsWith("blob:") && !KEEP.has(u)) URL.revokeObjectURL(u); };
const gone = (img) => { img.addEventListener("error", () => { const b = img.parentElement; if (b && b.tagName === "BUTTON") b.classList.add("broken"); else img.replaceWith(el("div", { class: "miss", text: "Photo file not found" })); }); return img; };   // a missing file never leaves a broken-image icon
const photoUrl = (row, w) => "/photo/" + row + "?w=" + w;

/* ---------- the Louvre: English first, the museum's own French beside it.
   The switch (EN / EN + FR / FR) sets html[data-lou]; the CSS shows or hides the two spans, so nothing has to be drawn again when the choice changes. */
const LANG = { mode: "both" };
try { const m = localStorage.getItem("lou_lang"); if (m === "en" || m === "fr" || m === "both") LANG.mode = m; } catch (e) { /* storage can be off: the choice then lasts until the page closes */ }
document.documentElement.dataset.lou = LANG.mode;
function setLang(m) {
  LANG.mode = m; document.documentElement.dataset.lou = m;
  try { localStorage.setItem("lou_lang", m); } catch (e) { /* ignore */ }
  document.querySelectorAll("#langSw button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.m === m ? "true" : "false"));
}
/* the switch is shown only while the Collection is filtered to the Louvre (the Collection screen calls this); the choice itself is kept and applies wherever Louvre titles appear */
function setLangSwitch(on) { const sw = $("langSw"); if (sw) sw.hidden = !on; }
/* the museums that are in the collection, in words ("the Metropolitan Museum of Art, the Cleveland Museum of Art and the Louvre") */
const MUSEUM_NAMES = { met: "the Metropolitan Museum of Art", cleveland: "the Cleveland Museum of Art", louvre: "the Louvre" };
function museumWords(status) {
  const ks = Object.keys((status && status.museums) || {}), order = ["met", "cleveland", "louvre"];
  const names = order.filter((k) => ks.some((x) => x.toLowerCase() === k)).map((k) => MUSEUM_NAMES[k]);
  return names.length ? names.join(", ").replace(/, ([^,]*)$/, " and $1") : "the museums";
}
/* a text that has a French original: an English span and a French span (lang="fr"); a plain string when there is no French */
const biText = (en, fr) => (en && fr && fr.trim().toLowerCase() !== en.trim().toLowerCase())
  ? el("span", { class: "bi" }, el("span", { class: "t-en", text: en }), " ", el("span", { class: "t-fr", lang: "fr", text: fr })) : (en || fr || "");
/* the credit the Louvre asks for next to its photos, with the link to the museum's own record */
function creditLine(o, cls) {
  if (!o || !o.louvre) return null;
  const p = el("p", { class: cls || "credit" }, el("span", { text: o.credit || "\u00a9 Mus\u00e9e du Louvre" }));
  if (o.permalink) { const a = el("a", { href: o.permalink, target: "_blank", rel: "noopener noreferrer", text: "Louvre record" }); a.addEventListener("click", (e) => e.stopPropagation()); p.append(" ", a); }
  return p;
}
function creditBlock(r) {                                       // every different credit among the photos of one object
  if (!r || !r.louvre) return null;
  const seen = new Map();
  for (const p of r.photos || []) if (p.credit) seen.set(p.credit + "|" + (p.permalink || ""), p);
  if (!seen.size) return creditLine({ louvre: true, credit: "", permalink: r.source_url || "" }, "credit");
  const box = el("div", { class: "credits" });
  for (const p of seen.values()) box.append(creditLine({ louvre: true, credit: p.credit, permalink: p.permalink }, "credit"));
  return box;
}
const norm180 = (deg) => ((deg % 360) + 540) % 360 - 180;

/* =====================================================================================================
   Pan: move, zoom and rotate one picture inside a box (mouse, wheel, touch pinch, keyboard buttons)
   ===================================================================================================== */
class Pan {
  constructor(stage, img, onChange) {
    Object.assign(this, { stage, img, onChange: onChange || (() => {}), s: 1, x: 0, y: 0, r: 0, ptrs: new Map(), mode: null });
    stage.addEventListener("pointerdown", (e) => this.down(e));
    stage.addEventListener("pointermove", (e) => this.move(e));
    for (const t of ["pointerup", "pointercancel", "lostpointercapture"]) stage.addEventListener(t, (e) => this.up(e));
    stage.addEventListener("wheel", (e) => this.wheel(e), { passive: false });
    stage.addEventListener("dblclick", (e) => this.dbl(e));
    stage.addEventListener("contextmenu", (e) => e.preventDefault());
  }
  rel(x, y) { const b = this.stage.getBoundingClientRect(); return [x - b.left - b.width / 2, y - b.top - b.height / 2]; }
  apply(anim) {
    this.img.classList.toggle("anim", !!anim && !reduced());
    this.img.style.transform = "translate(" + this.x + "px," + this.y + "px) rotate(" + this.r + "deg) scale(" + this.s + ")";
    this.onChange(this);
  }
  get rotated() { return Math.abs(norm180(this.r)) > 0.5; }
  get moved() { return this.rotated || Math.abs(this.s - 1) > 0.02 || Math.abs(this.x) > 1 || Math.abs(this.y) > 1; }
  fitScale(deg) {                                              // the scale that keeps the whole photo inside the box at this angle
    const b = this.stage.getBoundingClientRect(), W = b.width - 24, H = b.height - 24;
    const nw = this.img.naturalWidth || 1, nh = this.img.naturalHeight || 1, k = Math.min(W / nw, H / nh);
    const bw = nw * k, bh = nh * k, a = deg * Math.PI / 180, c = Math.abs(Math.cos(a)), sn = Math.abs(Math.sin(a));
    return Math.min(1, W / (bw * c + bh * sn), H / (bw * sn + bh * c));
  }
  reset(anim, hard) {
    this.s = 1; this.x = 0; this.y = 0; this.r = hard ? 0 : Math.round(this.r / 360) * 360;   // turn back the short way
    this.apply(anim);
  }
  zoomAt(px, py, k, anim) {
    const s2 = clamp(this.s * k, 0.4, 14), f = s2 / this.s;
    this.x = px - f * (px - this.x); this.y = py - f * (py - this.y); this.s = s2; this.apply(anim);
  }
  turn(dir) { this.r += dir * 90; this.s = this.fitScale(this.r); this.x = 0; this.y = 0; this.apply(true); }
  down(e) {
    if (e.button === 1) return;
    try { this.stage.setPointerCapture(e.pointerId); } catch (_) { /* a synthetic event */ }
    this.ptrs.set(e.pointerId, [e.clientX, e.clientY]);
    if (this.ptrs.size === 1) this.mode = (e.shiftKey || e.altKey || e.button === 2) ? "rot" : "pan";
    else if (this.ptrs.size === 2) {
      this.mode = "pinch"; const [a, b] = [...this.ptrs.values()];
      this.d0 = Math.hypot(a[0] - b[0], a[1] - b[1]); this.a0 = Math.atan2(b[1] - a[1], b[0] - a[0]); this.m0 = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    }
    this.stage.classList.add(this.mode === "rot" ? "rotating" : "grabbing");
    this.img.classList.remove("anim");
    this.touched && this.touched();
  }
  move(e) {
    if (!this.ptrs.has(e.pointerId)) return;
    const prev = this.ptrs.get(e.pointerId); this.ptrs.set(e.pointerId, [e.clientX, e.clientY]);
    if (this.mode === "pan") { this.x += e.clientX - prev[0]; this.y += e.clientY - prev[1]; this.apply(); }
    else if (this.mode === "rot") {
      const [px, py] = this.rel(prev[0], prev[1]), [cx, cy] = this.rel(e.clientX, e.clientY);
      let d = Math.atan2(cy, cx) - Math.atan2(py, px); if (d > Math.PI) d -= 2 * Math.PI; if (d < -Math.PI) d += 2 * Math.PI;
      this.r += d * 180 / Math.PI; this.apply();
    } else if (this.mode === "pinch" && this.ptrs.size === 2) {
      const [a, b] = [...this.ptrs.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]), ang = Math.atan2(b[1] - a[1], b[0] - a[0]), m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      let da = ang - this.a0; if (da > Math.PI) da -= 2 * Math.PI; if (da < -Math.PI) da += 2 * Math.PI;
      const [mx, my] = this.rel(m[0], m[1]);
      this.x += m[0] - this.m0[0]; this.y += m[1] - this.m0[1];
      this.r += da * 180 / Math.PI; this.zoomAt(mx, my, d / this.d0, false);
      this.d0 = d; this.a0 = ang; this.m0 = m;
    }
  }
  up(e) {
    this.ptrs.delete(e.pointerId);
    if (!this.ptrs.size) { this.mode = null; this.stage.classList.remove("grabbing", "rotating"); }
    else if (this.ptrs.size === 1) this.mode = "pan";
  }
  wheel(e) {
    e.preventDefault(); this.touched && this.touched();
    const [px, py] = this.rel(e.clientX, e.clientY);
    this.zoomAt(px, py, Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0016)), false);
  }
  dbl(e) {
    const [px, py] = this.rel(e.clientX, e.clientY);
    if (this.s > 1.1) this.reset(true); else this.zoomAt(px, py, 2.6, true);
  }
}

/* ---------- the cubit-rod scale: the recurring motif (closeness gauge, similarity of each object) */
function scaleBar(sim, segments, small) {
  const bar = el("div", { class: "scale" + (small ? " sm" : ""), role: "img", "aria-label": "closeness " + sim.toFixed(2) });
  for (let i = 0; i < segments; i++) bar.append(el("i"));
  bar.append(el("span", { class: "cover", style: "width:" + ((1 - pos(sim)) * 100).toFixed(1) + "%" }));
  return bar;
}

/* ---------- start-up */
async function boot() {
  try {
    status = await (await fetch("/api/status")).json();
  } catch (e) { $("status").textContent = "The viewer server is not answering."; return; }
  $("status").innerHTML = "";
  $("status").append(el("b", { text: status.model }), el("br"), fmt(status.objects) + " objects", el("br"), fmt(status.photos) + " photos", el("br"), status.device);
  $("introN").textContent = fmt(status.objects);
  $("introMus").textContent = museumWords(status);
  const sw = $("langSw");                                       // the language switch stays hidden until the Collection is filtered to the Louvre (setLangSwitch)
  sw.hidden = true;
  sw.querySelectorAll("button").forEach((b) => { b.setAttribute("aria-pressed", b.dataset.m === LANG.mode ? "true" : "false"); b.addEventListener("click", () => setLang(b.dataset.m)); });
  const row = $("sampleRow");
  for (const s of status.samples) {
    const b = el("button", { class: "sample", type: "button", title: s.title + " (" + s.period + ")", "aria-label": "Try the photo of " + s.title }, gone(el("img", { src: photoUrl(s.photo_row, 260), alt: "", loading: "lazy" })));
    b.addEventListener("click", () => run({ sample: s }));
    row.append(b);
  }
  $("samples").hidden = !status.samples.length;
}

/* =====================================================================================================
   The top box: the photo, its tools, replace / remove, other views of the object
   ===================================================================================================== */
const pan = new Pan($("stage"), $("photo"), () => { syncTools(); $("stage").classList.toggle("zoomed", pan.moved); });
pan.touched = () => { $("hint").hidden = true; };
function syncTools() { $("searchView").hidden = $("stage").hidden || !(crop.on || pan.rotated || S.dirty); $("searchView").lastChild.textContent = crop.on ? "Search this part" : "Search with this view"; }

function setStage(url, dirty) {
  S.dirty = !!dirty; S.shown = url;
  const img = $("photo");
  img.onload = () => { pan.reset(false, true); syncTools(); };
  img.onerror = () => toast("This photo file could not be opened.", true);
  img.src = url;
  $("stage").hidden = false; $("empty").hidden = true; $("ptoolsTop").hidden = false; $("ptools").hidden = false; $("frame").classList.add("has-photo"); $("plateBar").hidden = false;
  $("hint").hidden = false; clearTimeout(setStage.t); setStage.t = setTimeout(() => { $("hint").hidden = true; }, 5000);
  sync3D(true);
}
function clearStage() {
  $("stage").hidden = true; $("photo").removeAttribute("src"); $("empty").hidden = false;
  for (const id of ["ptoolsTop", "ptools", "searchView", "hint", "views", "viewsCap", "busy"]) $(id).hidden = true;
  $("frame").classList.remove("has-photo"); $("plateBar").hidden = true; sw3.hidden = true; stop3D(); frame3D(); $("frame").classList.remove("mt-on"); document.querySelectorAll(".mt-badge").forEach((n) => { n.hidden = true; });
}

/* =====================================================================================================
   The 3D view of the top box: the object's photos in a ring (two: a coin), or one photo tilted by its depth map
   ===================================================================================================== */
const TILT_SINGLE = false;                                    // true: a single photo can also be tilted with a depth map (needs the depth model); off: 3D only for objects with 2+ photos
const M3 = { on: true, v: null, sig: "" };                    // on = 3D (the default); 2D is the user's choice, kept while moving between photos
const sw3 = View3D.makeSwitch((on) => set3D(on));
sw3.hidden = true; $("plateBar").append(sw3);
const photoRowOf = (u) => { const m = /\/photo\/(\d+)/.exec(u || ""); return m ? Number(m[1]) : null; };
const avail3D = () => !$("stage").hidden && (S.rows.length >= 2 || S.queries.length >= 2 || TILT_SINGLE);
const RING = false;                                           // the 2D/3D switch now means "turn the photos by moving the mouse across the photo"; true would bring the old ring back
const eff3D = () => RING && M3.on && avail3D();               // the old ring is shown
const mtActive = () => M3.on && avail3D() && !crop.on;        // 3D is on: the mouse turns the photos (it waits while a part of the photo is being chosen)
function items3D() {
  if (S.rows.length >= 2) {                                   // all the photos of the object in the collection
    const a = S.rows.indexOf(S.active !== null ? S.active : S.baseRow);
    return { items: S.rows.map((r) => ({ src: photoUrl(r, 900), row: r })), active: Math.max(0, a) };
  }
  if (S.queries.length >= 2) return { items: S.queries.map((q) => ({ src: q.url, row: q.row !== undefined ? q.row : null, blob: q.file || null })), active: Math.max(0, S.queries.findIndex((q) => q.url === S.url)) };
  const row = photoRowOf(S.shown);                            // one photo (only when TILT_SINGLE is on)
  return { items: [{ src: row !== null ? photoUrl(row, 900) : S.shown, row }], active: 0 };
}
function frame3D() { const e = eff3D(); $("frame").classList.toggle("is3d", e); $("v3host").hidden = !e; }
function stop3D() { if (M3.v) { M3.v.destroy(); M3.v = null; } M3.sig = ""; $("v3host").innerHTML = ""; }
function refresh3D(force) {
  if (!eff3D()) return;
  const d = items3D(), sig = d.items.map((i) => i.src).join("|");
  if (!force && M3.v && sig === M3.sig) { M3.v.go(d.active); return; }
  stop3D(); M3.sig = sig;
  M3.v = View3D.show($("v3host"), { items: d.items, active: d.active, onTurn: (i) => { if (S.rows.length >= 2 && S.rows[i] !== undefined && S.rows[i] !== S.active) { S.active = S.rows[i]; renderViews(); } } });
}
/* called whenever the photo, its object's views or the photos of the search change: show the switch only when there is something to turn */
function sync3D(force) {
  syncMt();
  const a = avail3D(), shown = !sw3.hidden;
  sw3.hidden = !a; sw3.set(M3.on);
  if (a && !shown && M3.on) mtHint();                          // 3D comes on by itself: say so once
  const was = !$("v3host").hidden;
  frame3D();
  if (eff3D()) refresh3D(force);
  else if (was) stop3D();                                     // nothing to turn any more: back to the flat photo
}
function set3D(on) {
  M3.on = on; cropToggle(false);
  if (!on) mtLeave();                                          // 3D off: back to the photo that was shown before the mouse turned it
  sync3D(!!on);
  if (on) mtHint();
}

/* ---------- 3D = turn the photos by moving the mouse across the photo (the same way as the five plates).
   Quiet by design, the picture stays put while the mouse is only passing: not near the buttons (top and bottom strips), not in the first
   moments after the mouse arrives, not for small moves, and a photo only changes when the mouse is clearly inside the next zone. */
function sweepReset(st) { st.t0 = 0; st.x0 = 0; st.go = false; st.k = 0; st.a0 = 0; }
function sweepPick(ev, box, st, n, edge, base) {               // -> the photo to show, or -1 = leave the picture alone
  if (ev.buttons || n < 2) return -1;                          // (turning is circular: after the last photo comes the first, to the right as to the left)
  const b = box.getBoundingClientRect();
  if (ev.clientY < b.top + edge.top || ev.clientY > b.bottom - edge.bottom) return -1;
  if (!st.t0) { st.t0 = performance.now(); st.x0 = ev.clientX; }
  if (!st.go) {
    if (performance.now() - st.t0 < 150 || Math.abs(ev.clientX - st.x0) < 14) return -1;
    st.go = true; st.x0 = ev.clientX; st.a0 = base; st.k = 0; return -1;     // the turn starts here, from the photo that is shown
  }
  const rel = (ev.clientX - st.x0) / (b.width / n);            // one photo for each (box width / number of photos) the mouse moves
  if (Math.abs(rel - st.k) < 0.7) return -1;                   // wait until the mouse is clearly past the middle of the next step
  st.k = Math.round(rel);
  return (((st.a0 + st.k) % n) + n) % n;
}

/* ---------- the top box: 3D turns its photos by moving the mouse across it */
const MT = { entry: null, last: -1, t: 0, st: { t0: 0, x0: 0, go: false, k: 0, a0: 0 } };
const mtBadge = el("span", { class: "mt-badge", hidden: true, "aria-hidden": "true" }); $("frame").append(mtBadge);
function mtItems() {                                           // what can be turned: the object's photos in the collection, else your own photos
  if (S.rows.length >= 2) return S.rows.map((r) => ({ url: photoUrl(r, 1000), row: r }));
  if (S.queries.length >= 2) return S.queries.map((q) => ({ url: q.url, row: null }));
  return [];
}
function mtIndex() { return S.rows.length >= 2 ? S.rows.indexOf(S.active) : S.queries.findIndex((q) => q.url === S.url); }
function mtMark(k) {
  if (S.rows.length >= 2) {
    document.querySelectorAll("#views button").forEach((b, i) => b.classList.toggle("on", i === k));
    document.querySelectorAll("#record .rec-views button").forEach((b) => b.classList.toggle("on", Number(b.dataset.row) === S.active));
  } else document.querySelectorAll("#qstrip .qthumb").forEach((b, i) => b.classList.toggle("on", i === k));
}
function mtReset() { MT.entry = null; MT.last = -1; sweepReset(MT.st); clearTimeout(MT.t); mtBadge.hidden = true; }
function syncMt() { mtReset(); $("frame").classList.toggle("mt-on", mtActive()); }
function mtHint() {                                            // a short cue when 3D is switched on
  if (!mtActive() || mtItems().length < 2) return;
  mtBadge.textContent = "Move the mouse left or right to turn the photo"; mtBadge.hidden = false;
  clearTimeout(MT.t); MT.t = setTimeout(() => { if (!MT.entry) mtBadge.hidden = true; }, 4000);
}
function mtLeave() {                                           // the mouse left the photo: back to the photo that was shown before
  const en = MT.entry;
  if (en) { S.shown = en.shown; S.active = en.active; S.dirty = en.dirty; $("photo").src = en.shown; mtMark(en.index); }
  mtReset();
}
$("stage").addEventListener("mouseenter", () => { if (mtActive()) mtItems().forEach((i) => { new Image().src = i.url; }); });
$("stage").addEventListener("mousemove", (ev) => {
  if (!mtActive() || pan.moved || crop.on) return;                            // only with 3D on, and not while zoomed or cropping
  const items = mtItems(); if (items.length < 2) return;
  const k = sweepPick(ev, $("stage"), MT.st, items.length, { top: 14, bottom: 14 }, Math.max(0, mtIndex()));
  if (k < 0 || k === MT.last) return;
  if (!MT.entry) MT.entry = { shown: S.shown, active: S.active, dirty: S.dirty, index: mtIndex() };
  MT.last = k; const it = items[k];
  S.shown = it.url;
  if (S.rows.length >= 2) { S.active = it.row; S.dirty = it.row !== S.baseRow; } else S.dirty = false;
  $("photo").src = it.url; mtMark(k);
  mtBadge.textContent = (k + 1) + " / " + items.length; mtBadge.hidden = false;
});
$("stage").addEventListener("mouseleave", mtLeave);
$("stage").addEventListener("pointerdown", () => { MT.entry = null; });      // a click keeps the photo that is shown

$("choose").addEventListener("click", () => $("file").click());
$("replace").addEventListener("click", () => $("file").click());
$("remove").addEventListener("click", reset);
$("file").addEventListener("change", (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) run({ file: f }); });
$("fileCam").addEventListener("change", (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) run({ file: f }); });
$("fileMore").addEventListener("change", (e) => { const fs = Array.from(e.target.files); e.target.value = ""; if (fs.length) addPhotos(fs); });
$("addPhoto").addEventListener("click", () => $("fileMore").click());
if (matchMedia("(pointer: coarse)").matches) { $("camera").hidden = false; $("camera").addEventListener("click", () => $("fileCam").click()); }
$("again").addEventListener("click", reset);
$("holdAgain").addEventListener("click", reset);
$("atlasBtn").addEventListener("click", () => { Lens.fly = true; goto("atlas"); });
$("printBtn").addEventListener("click", () => printReport());
$("cmpBtn").addEventListener("click", () => { const p = current && current.photo; if (!p) return; useInCompare(S.url, p.own_row !== null && p.own_row !== undefined ? p.own_row : (p.exact_row !== null && p.exact_row !== undefined ? p.exact_row : null), "Your photo", p.md5); goto("compare"); });
$("searchView").addEventListener("click", () => (crop.on ? cropSearch() : searchView()));
$("ptools").addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]"); if (!b) return;
  ({ rotl: () => pan.turn(-1), rotr: () => pan.turn(1), out: () => pan.zoomAt(0, 0, 0.8, true), in: () => pan.zoomAt(0, 0, 1.25, true), fit: () => pan.reset(true), full: toggleFull, crop: () => cropToggle() }[b.dataset.act])();
});
function toggleFull() {
  if (document.fullscreenElement) document.exitFullscreen(); else if ($("deck").requestFullscreen) $("deck").requestFullscreen();      // the photo and its tools together
}
document.addEventListener("fullscreenchange", () => setTimeout(() => pan.reset(false, true), 60));

let dragDepth = 0;
const hasFiles = (e) => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
window.addEventListener("dragenter", (e) => { if (hasFiles(e)) { dragDepth++; $("veil").hidden = false; $("frame").classList.add("drag"); } });
window.addEventListener("dragleave", (e) => { if (hasFiles(e) && --dragDepth <= 0) { dragDepth = 0; $("veil").hidden = true; $("frame").classList.remove("drag"); } });
window.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
window.addEventListener("drop", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault(); dragDepth = 0; $("veil").hidden = true; $("frame").classList.remove("drag");
  const f = Array.from(e.dataTransfer.files).find((x) => x.type.startsWith("image/")) || e.dataTransfer.files[0];
  if (f) routeFile(f);
});
window.addEventListener("paste", (e) => {
  const item = Array.from(e.clipboardData ? e.clipboardData.items : []).find((i) => i.kind === "file" && i.type.startsWith("image/"));
  if (item) { e.preventDefault(); routeFile(item.getAsFile()); }
});
$("copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(lastText); }
  catch (e) { const t = el("textarea", { style: "position:fixed;opacity:0" }); t.value = lastText; document.body.append(t); t.select(); document.execCommand("copy"); t.remove(); }
  toast("Explanation copied");
});
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName) || $("dlg").open || $("stage").hidden || $("s-identify").hidden) return;
  const k = e.key;
  if (eff3D() && (e.target.closest && e.target.closest("#v3host"))) return;      // the 3D view handles its own arrow keys
  if (eff3D() && /^[-+=_0qQeEcC]$/.test(k)) return;                              // flat-photo tools do not apply in 3D
  if (k === "+" || k === "=") pan.zoomAt(0, 0, 1.25, true);
  else if (k === "-" || k === "_") pan.zoomAt(0, 0, 0.8, true);
  else if (k === "0") pan.reset(true);
  else if (k === "q" || k === "Q") pan.turn(-1);
  else if (k === "e" || k === "E") pan.turn(1);
  else if (k === "f" || k === "F") toggleFull();
  else if (k === "c" || k === "C") cropToggle();
  else if (k === "Escape" && crop.on) cropToggle(false);
  else if ((k === "ArrowLeft" || k === "ArrowRight") && S.rows.length > 1) { e.preventDefault(); stepView(k === "ArrowRight" ? 1 : -1); }
});

function toast(msg, err) {
  const t = $("toast"); t.textContent = msg; t.className = "toast" + (err ? " err" : ""); t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, err ? 7000 : 2200);
}

function reset() {
  ticket++; current = null; dropBlob(S.url); Object.assign(S, { url: null, key: null, rows: [], active: null, baseRow: null, dirty: false });
  S.queries = []; cropToggle(false); $("qstrip").hidden = true;
  clearStage();
  for (const id of ["gauge", "verdict", "results", "thisBlock"]) $(id).hidden = true;
  $("layout").classList.remove("has-result");
  $("intro").hidden = false;
  window.scrollTo({ top: 0, behavior: "smooth" });
}

/* the views of the object the photo belongs to (shown under the photo and in the record) */
function stepView(d) {
  if (S.rows.length < 2) return;
  const i = Math.max(0, S.rows.indexOf(S.active)), j = (i + d + S.rows.length) % S.rows.length;
  showView(S.rows[j]);
}
function showView(row) {
  cropToggle(false); S.active = row;
  if (eff3D() && M3.v && S.rows.length >= 2) M3.v.go(Math.max(0, S.rows.indexOf(row)));     // in 3D the ring turns to it
  else setStage(photoUrl(row, 1600), row !== S.baseRow);
  renderViews();
}
function renderViews() {
  const box = $("views"); box.innerHTML = "";
  if (S.rows.length < 2) { box.hidden = true; $("viewsCap").hidden = true; return; }
  box.hidden = false; $("viewsCap").hidden = false;
  $("viewsCap").textContent = "This object has " + S.rows.length + " photos, every view we have. Move the mouse across the photo to turn them, or click one. 2D keeps it still.";
  S.rows.forEach((row, i) => {
    const b = el("button", { type: "button", class: row === S.active ? "on" : "", title: "View " + (i + 1) + " of " + S.rows.length, "aria-label": "View " + (i + 1) }, gone(el("img", { src: photoUrl(row, 140), alt: "" })));
    b.addEventListener("click", () => showView(row)); box.append(b);
  });
  document.querySelectorAll("#record .rec-views button").forEach((b) => b.classList.toggle("on", Number(b.dataset.row) === S.active));
  syncMt();
}

/* ---------- ask the server */
async function run({ file, sample, force }) {
  const my = ++ticket, prevUrl = S.url, prevS = { ...S, rows: S.rows.slice() };
  const newUrl = file ? URL.createObjectURL(file) : photoUrl(sample.photo_row, 1600);
  $("busy").hidden = false;
  S.rows = []; S.active = null; S.key = null;                 // the previous object's views do not belong to the new photo
  setStage(newUrl, false);
  try {
    const r = await fetch("/api/analyze", file
      ? { method: "POST", headers: Object.assign({ "Content-Type": file.type || "application/octet-stream" }, force ? { "X-Analyse-Anyway": "1" } : {}), body: file }
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ sample_row: sample.row }) });
    const data = await r.json();
    if (my !== ticket) { dropBlob(newUrl); return; }
    if (!r.ok || data.error) throw new Error(data.error || "The viewer could not analyse this photo.");
    dropBlob(prevUrl); S.url = newUrl; current = data; S.queries = [{ file: file || null, url: newUrl, md5: data.photo.md5, row: sample ? sample.row : undefined }]; cropToggle(false); render(data, sample);
    if (typeof Hist !== "undefined") Hist.add(data, newUrl, sample);
  } catch (e) {
    if (my !== ticket) { dropBlob(newUrl); return; }
    toast(e.message || String(e), true);
    dropBlob(newUrl);
    if (current && prevUrl) { Object.assign(S, prevS); setStage(prevUrl, prevS.dirty); renderViews(); } else reset();   // keep the previous photo together with its own answer
  } finally { if (my === ticket) $("busy").hidden = true; }
}

/* "Search with this view": render the photo as it is shown now (rotated) and search with it */
function renderRotated(img, deg) {
  const nw = img.naturalWidth, nh = img.naturalHeight, a = deg * Math.PI / 180, c = Math.abs(Math.cos(a)), s = Math.abs(Math.sin(a));
  let w = nw * c + nh * s, h = nw * s + nh * c; const k = Math.min(1, 1600 / Math.max(w, h)); w *= k; h *= k;
  const cv = document.createElement("canvas"); cv.width = Math.round(w); cv.height = Math.round(h);
  const g = cv.getContext("2d"); g.fillStyle = "#8a8a8a"; g.fillRect(0, 0, cv.width, cv.height);
  g.translate(cv.width / 2, cv.height / 2); g.rotate(a); g.drawImage(img, -nw * k / 2, -nh * k / 2, nw * k, nh * k);
  return new Promise((res) => cv.toBlob(res, "image/jpeg", 0.92));
}
async function searchView() {
  const blob = await renderRotated($("photo"), norm180(pan.r));
  if (!blob) { toast("Could not prepare this view.", true); return; }
  run({ file: new File([blob], "view.jpg", { type: "image/jpeg" }) });
}

/* ---------- drawing the answer */
function render(d, sample) {
  lastText = d.text;
  { const oldHead = $("headBox"); if (oldHead) oldHead.remove(); }          // the trained-model block of the previous photo
  S.key = null; S.rows = []; S.active = null; S.baseRow = d.photo.exact_row; S.dirty = false;
  $("layout").classList.add("has-result");
  $("intro").hidden = true; $("results").hidden = false; $("thisBlock").hidden = true; guessHead(); $("views").hidden = true;
  gauge(d); verdict(d, sample);
  const g = gateOf(d), gated = !!(g && g.kind === "outside" && !g.in_collection), forced = !!(g && g.kind === "forced"), weak = !gated && (forced || d.verdict.kind === "unusual");
  $("caution").textContent = forced ? "The viewer\u2019s Egyptian check said this is not an Egyptian museum piece, and you asked for the analysis anyway. Read every line below as a guess about a photo the viewer was not built for." : g ? "The viewer says this is an Egyptian museum piece, but nothing in the collection looks much like it, so treat every line below as weak." : "This photo is unlike the collection, so treat every line below as weak.";
  $("caution").hidden = !weak; $("results").classList.toggle("weak", weak);
  $("results").classList.toggle("gated", gated); holdPanel(g);
  { const own = d.verdict.kind === "exact";                      // a photo from the collection: show its record only, no prediction, no look-alikes
    for (const id of ["guessBlock", "nbBlock", "whereBlock", "whyBlock"]) { const n = $(id); if (n) n.hidden = own; } if (own) $("gauge").hidden = true; }
  if (gated) {                                                 // not an Egyptian museum piece: no gauge, no guesses, no neighbours (the server sends none)
    $("gauge").hidden = true; renderQueries(); sync3D(true);
    for (const n of [$("results")]) { n.classList.remove("reveal"); void n.offsetWidth; n.classList.add("reveal"); }
    if (window.matchMedia("(max-width: 1000px)").matches) $("verdict").scrollIntoView({ behavior: "smooth", block: "start" });
    return;
  }
  guesses(d); headBlock(d); neighbours(d); map(d); timeline(d); why(d);
  renderQueries(); sync3D(true);
  for (const n of [$("results"), $("gauge")]) { n.classList.remove("reveal"); void n.offsetWidth; n.classList.add("reveal"); }
  if (d.verdict.kind === "exact") loadObject(d.verdict.object.artifact_key, d.photo.exact_row);
  if (window.matchMedia("(max-width: 1000px)").matches) $("verdict").scrollIntoView({ behavior: "smooth", block: "start" });
}

function countTo(node, to, ms) {
  if (reduced()) { node.textContent = to.toFixed(2); return; }
  const t0 = performance.now();
  (function step(t) {
    const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    node.textContent = (0.5 + (to - 0.5) * e).toFixed(2);
    if (k < 1) requestAnimationFrame(step);
  })(t0);
}

function gauge(d) {
  const v = d.verdict, g = $("gauge"); g.hidden = false; g.innerHTML = "";
  const exact = v.kind === "exact", num = el("span", { class: "cartouche sm", text: exact ? "1.00" : v.sim.toFixed(2) });
  g.append(el("div", { class: "gauge-head" }, el("span", { text: exact ? "The same photo" : "Closeness to the nearest object" }), num));
  const bar = scaleBar(v.sim, 40, false);
  const needle = use("feather", "needle", "0 0 20 52"); needle.style.left = "0%";
  bar.append(needle);
  if (!exact) bar.append(el("span", { class: "warn", style: "left:" + (pos(v.unusual_below) * 100).toFixed(1) + "%", title: "Below " + v.unusual_below.toFixed(2) + " is unusual for this collection" }));
  g.append(bar);
  requestAnimationFrame(() => requestAnimationFrame(() => { needle.style.left = (pos(v.sim) * 100).toFixed(1) + "%"; }));   // the feather swings into place
  if (!exact) countTo(num, v.sim, 900);
  const ticks = el("div", { class: "ticks" });
  for (const t of [0.5, 0.6, 0.7, 0.8, 0.9, 1.0]) ticks.append(el("span", { style: "left:" + (pos(t) * 100) + "%", text: t.toFixed(1) }));
  g.append(ticks);
  if (!exact) g.append(el("p", { class: "gauge-note", text: "The red line (" + v.unusual_below.toFixed(2) + ") marks where only 1 collection object in 100 has its nearest neighbour." }));
}

/* the Egyptian check: is this an Egyptian museum piece at all? (d.gate comes from the viewer; absent or off = the old behaviour) */
const gateOf = (d) => (d.gate && d.gate.on ? d.gate : null);
function gateEvidence(g) {
  const det = el("details", { class: "gate-ev" }, el("summary", { text: "Why the viewer says this" }));
  for (const r of g.reasons) {
    const row = el("div", { class: "ev-row tone-" + r.tone }, el("b", { text: r.name }));
    if (r.value !== null && r.value !== undefined) row.append(el("span", { class: "ev-bar", "aria-hidden": "true" }, el("i", { style: "width:" + Math.max(2, Math.round(r.value * 100)) + "%" })));
    row.append(el("p", { text: r.text }));
    det.append(row);
  }
  const pc1 = (x) => Math.round(x * 100) + "%";
  det.append(el("p", { class: "ev-foot", text: "Put together: " + pc1(g.p) + " Egyptian. From " + pc1(g.t) + " the viewer says it is an Egyptian museum piece, below that it says it is not. The measured results are on the Reliability screen." }));
  return det;
}
/* "Analyse it anyway": the Egyptian check is right about 85% of the time on real Egyptian photos, so the person can ask for the answers when they know better */
function holdForce(g) {
  let b = $("holdForce");
  const q = S.queries && S.queries.length === 1 ? S.queries[0] : null, ok = !!(q && q.file);
  if (!b) {
    const again = $("holdAgain"); if (!again || !again.parentNode) return;
    b = el("button", { class: "btn ghost", type: "button", id: "holdForce", text: "Analyse it anyway" });
    again.parentNode.insertBefore(b, again);
    b.addEventListener("click", () => { const x = S.queries && S.queries.length === 1 ? S.queries[0] : null; if (x && x.file) run({ file: x.file, force: true }); });
  }
  b.hidden = !ok;
  b.title = "The answers will be guesses: the check said this is not an Egyptian museum piece";
}
function holdPanel(g) {
  const box = $("hold"); box.hidden = !(g && g.kind === "outside");
  $("atlasBtn").hidden = !box.hidden;
  if (box.hidden) return;
  const q = g.note === "quality";
  $("holdHead").textContent = q ? "This photo cannot be checked" : "No information for this photo";
  $("holdSub").textContent = q ? "Try a clearer photo of the piece." : "The viewer only describes Egyptian museum pieces.";
  holdForce(g);
  $("holdText").textContent = q ? "The photo is too poor for the check to work, so the viewer says nothing about it. This is not a claim that the piece is not Egyptian."
    : "It gives no period, material, findspot or look-alike objects for a piece that is not Egyptian: they would not mean anything. The checks behind this answer are in the box on the left.";
}

function verdict(d, sample) {
  const v = d.verdict, g = gateOf(d), box = $("verdict"); box.hidden = false; box.className = "verdict " + v.kind + (g && !g.in_collection ? " gate-" + g.kind : ""); box.innerHTML = "";
  const pct = (x) => Math.round(x * 100) + "%";
  const band = (lo) => lo >= 0.95 ? "0.95 or closer" : lo <= 0 ? "below 0.80" : lo.toFixed(2) + " to " + (lo + 0.05).toFixed(2);
  const rate = v.same_object_rate !== undefined
    ? "In our tests, when the closest photo was this close (" + band(v.band_from) + "), it showed the same object " + pct(v.same_object_rate) + " of the time (" + fmt(v.n) + " photos checked). Twins and sets of similar pieces are the usual reason for the rest."
    : "";
  if (g && g.kind === "outside") {
    const q = g.note === "quality";
    box.append(el("h2", { text: q ? "This photo cannot be checked" : "This is not an Egyptian museum piece" }),
      el("p", { text: q ? g.quality[0].text + " Try a clearer photo." : "Taken together, the viewer's checks say this is not one of the Egyptian museum pieces it knows." }),
      el("p", { class: "rate", text: q ? "This is not a claim that the piece is not Egyptian." : "So it gives no period, material, findspot or similar objects for it." }), gateEvidence(g));
    return;
  }
  if (v.kind === "exact") {
    const o = v.object;
    box.append(el("h2", { text: "This photo is in the collection" }),
      el("p", { text: "The file is identical to a photo already held for the object below, so the object is known and nothing needs to be guessed." }),
      el("p", { class: "obj" }, el("a", { href: "#", class: "link" }, biText(o.title, o.title_fr))),
      el("div", {}, chip(o.museum + " · " + o.object_number), chip(o.period, o.period_fr), o.findspot ? chip(o.findspot) : null));
    box.querySelector(".link").addEventListener("click", (e) => { e.preventDefault(); openRecord(o.artifact_key); });
    box.append(el("p", { class: "demo", text: "Its record and all its views are shown here. Nothing is predicted for a piece that is already known; ask about it below." }));
  } else {
    const head = { strong: "A very close match", good: "A close match", similar: "Similar objects found", unusual: "This photo is unlike the collection" }[v.kind];
    const body = {
      strong: "The closest object looks very much like your photo. It may be the same piece, a twin or a close relative from the same workshop tradition.",
      good: "The closest objects look alike. They are good candidates, but the match is not tight enough to call it the same piece.",
      similar: "Nothing in the collection looks much like this photo, so these are the nearest types rather than matches.",
      unusual: "It is further from every object than 99% of the collection is from its own nearest neighbour. This is not an Egyptian antiquity of the kinds held here, or the picture is very different from a museum photo. Read the suggestions as weak."
    }[v.kind];
    const gBody = g && v.kind === "unusual" ? "The viewer says this is an Egyptian museum piece, but it is further from every object than 99% of the collection is from its own nearest neighbour. Read the suggestions as weak." : null;
    box.append(el("h2", { text: head }), el("p", { text: gBody || body }));
    const n0 = d.neighbours && d.neighbours[0];                    // name the closest object (not a claim that it is the same piece: twins and sets look alike)
    if (n0 && v.kind !== "unusual") {
      const a = el("a", { href: "#", class: "link" }, biText(n0.title, n0.title_fr));
      a.addEventListener("click", (e) => { e.preventDefault(); openRecord(n0.artifact_key, n0.photo_row); });
      box.append(el("p", { class: "obj" }, "Closest object: ", a, " \u00b7 " + n0.museum + " " + n0.object_number + " \u00b7 similarity " + n0.similarity.toFixed(2)));
    }
    if (rate && v.kind !== "unusual") box.append(el("p", { class: "rate", text: rate }));
  }
  if (g) {
    if (g.in_collection) box.append(el("p", { class: "gate-line ok", text: "Egyptian check: this photo comes from our Egyptian collection." }));
    else {
      if (g.kind === "egyptian") box.append(el("p", { class: "gate-line ok", text: "Egyptian check: looks like an Egyptian museum piece (" + Math.round(g.p * 100) + "%)." }));
      if (g.kind === "forced") box.append(el("p", { class: "gate-line", text: "Egyptian check: said this is not an Egyptian museum piece (" + Math.round(g.p * 100) + "%). The answers are shown because you asked for them." }));
      box.append(gateEvidence(g));
    }
  }
  if (v.demo) {
    const s = sample || (status.samples.find((x) => x.photo_row === d.photo.own_row) || null);
    box.append(el("p", { class: "demo", text: "Demo photo" + (s ? " of " + s.title + " (the record says: " + s.period + ")" : "") + ". The photo itself was left out of the search, so this answer comes from the object's other pictures and its look-alikes." }));
  }
}
const chip = (t, fr) => el("span", { class: "chip" }, biText(t, fr));

/* when the photo is already in the collection: the object, its record and all its views */
async function loadObject(key, activeRow) {
  let r;
  try { r = await (await fetch("/api/object/" + encodeURIComponent(key))).json(); } catch (e) { return; }
  if (!r || r.error || !current || current.verdict.kind !== "exact") return;
  S.key = key; S.rows = r.photos.map((p) => p.row); S.active = S.rows.includes(activeRow) ? activeRow : null;
  const dl = el("dl");
  const add = (k, v, fr) => { if (v) dl.append(el("dt", { text: k }), el("dd", {}, biText(v, fr))); };
  add("Museum", r.museum + " · " + r.object_number); add("Period", r.period, r.period_fr); add("Type", r.louvre && r.type === r.title ? "" : r.type, r.type_fr); add("Material", r.medium); add("Findspot", r.findspot);
  const rec = $("record"); rec.innerHTML = "";
  rec.append(el("div", { class: "rec-info" }, el("h3", { class: "bih" }, biText(r.title, r.title_fr)), dl, creditBlock(r),
    r.source_url ? el("a", { href: r.source_url, target: "_blank", rel: "noopener noreferrer", text: "Open the museum's own page" }) : null));
  $("thisBlock").hidden = false; guessHead();
  renderViews(); sync3D(false);
}

const ONE = { on: false };                                      // true while the answers on screen come from the trained model (one answer per line)
const ONE_SUB = "One answer for each line, from a model trained on the photos of the Met, Cleveland and the Louvre. The percentage is how often answers this sure were right on lots it had never seen. The five closest objects below are the evidence.";
function guessHead() {                                         // the record above is the museum's data; the guesses below are the model's answer or the neighbours' vote
  const how = "The keys and the percentage are the same on every line: how often answers like this one were right on lots it had never seen (five keys: 90% or more, four: 80%, three: 60%, two: 40%, one: less).";
  if (ONE.on) { $("guessTitle").textContent = "Best guess"; $("guessSub").textContent = "One answer for each line, from a model trained on the photos of the Met, Cleveland and the Louvre. " + how + " The five closest objects below are the evidence."; return; }
  const rec = !$("thisBlock").hidden;
  $("guessTitle").textContent = rec ? "What the five closest objects say" : "Best guess";
  $("guessSub").textContent = (rec ? "Not the record: the record above is the museum's own data. This is the vote of the five closest objects, so you can compare. " : "Each line is the vote of the five closest objects. ") + how;
}

/* ONE rating for every line, whatever it measures: keys filled by how often answers like this were right in our tests, then a word and the percentage */
function rate(acc) {
  if (acc === null || acc === undefined) return { lvl: "low", keys: 0 };
  return { lvl: acc >= 0.8 ? "high" : acc >= 0.6 ? "fair" : "low", keys: acc >= 0.9 ? 5 : acc >= 0.8 ? 4 : acc >= 0.6 ? 3 : acc >= 0.4 ? 2 : 1 };
}
function meter(acc, idx, what) {
  const r = rate(acc), pips = el("div", { class: "pips", role: "img", "aria-label": r.keys + " of 5 keys" });
  for (let i = 0; i < 5; i++) {
    const a = use("ankh", "ankh" + (i < r.keys ? " on " + r.lvl : ""), "0 0 24 38");
    a.style.setProperty("--d", (350 + idx * 110 + i * 120) + "ms"); pips.append(a);
  }
  const pct = acc === null || acc === undefined ? null : Math.round(acc * 100);
  return { lvl: r.lvl, node: el("div", { class: "g-meter" }, pips,
    el("div", { class: "lvl " + r.lvl }, el("b", { text: LEVEL[r.lvl] }), pct === null ? " · no test figure for this one" : " · right " + pct + "% in our tests" + (what ? " (" + what + ")" : ""))) };
}
/* the closest objects as evidence, one short phrase */
const agreeText = (g) => g.source === "model" && g.with_value === undefined ? "" : g.with_value ? g.agree + " of " + g.with_value + " closest object" + (g.with_value === 1 ? "" : "s") + " with a record agree" : "no closest object has a record";

/* one line of the answer, the same layout for every line: label, value (and what else it considered), rating */
function lineRow(label, value, small, acc, idx, isEra) {
  const m = meter(acc, idx);
  const row = el("div", { class: "guess lv-" + m.lvl, style: "--i:" + idx }, el("div", { class: "g-label", text: label }));
  row.append(el("div", { class: "g-value" }, isEra ? el("span", { class: "cartouche", text: value }) : value, small ? el("small", { text: small }) : null));
  row.append(m.node);
  return row;
}
function modelRow(label, g, idx, isEra) {
  const more = g.top.slice(1).map((x) => x.value + " " + Math.round(x.p * 100) + "%").join(", ");
  return lineRow(label, g.value, Math.round(g.p * 100) + "% sure" + (more ? " · then " + more : "") + (agreeText(g) ? " · " + agreeText(g) : ""), g.measured_accuracy, idx, isEra);
}

function guesses(d) {
  const box = $("guesses"); box.innerHTML = "";
  ONE.on = FIELDS.some(([k]) => d.guesses[k] && d.guesses[k].source === "model");
  guessHead();
  FIELDS.forEach(([k, label0], idx) => {
    const g = d.guesses[k], label = k === "site" ? "Closest findspot" : label0;        // the same words with the model's answer and with the neighbours' vote
    if (g && g.source === "model") { box.append(modelRow(label, g, idx, k === "era")); return; }
    if (!g || !g.value) {
      const row = el("div", { class: "guess is-none", style: "--i:" + idx }, el("div", { class: "g-label", text: label }));
      row.append(el("div", { class: "g-none", text: "No clear suggestion" }), el("div", { class: "g-why", text: "None of the 5 closest objects has a " + label.toLowerCase() + " on record." }));
      box.append(row); return;
    }
    box.append(lineRow(label, g.value, g.agree + " of " + g.of + " closest objects agree" + (g.with_value < g.of ? " · " + g.with_value + " of " + g.of + " have a record" : ""), g.measured_accuracy, idx, k === "era"));
  });
}

/* what the trained model (Train-ImageHead.py) says from the photo. Only drawn when the answers above are NOT already the model's (the one-answer step failed): a second block, same rating */
function headBlock(d) {
  const h = d.head;
  if (!h || !$("guesses") || ONE.on) return;                    // with one answer per line the model's answers are already inside the Best guess block
  const box = el("div", { id: "headBox", class: "headbox" });
  box.append(el("div", { class: "block-head" }, el("h2", { text: "What the trained model says" }),
    el("p", { text: "A model trained on the photos of the Met, Cleveland and the Louvre: a second opinion next to the five neighbours." })));
  Object.keys(h).forEach((k, idx) => {
    const g = h[k], t = g.top[0];
    box.append(lineRow(k === "site" ? "Closest findspot" : g.label, t.value, Math.round(t.p * 100) + "% sure" + (g.top.length > 1 ? " · then " + g.top.slice(1).map((x) => x.value + " " + Math.round(x.p * 100) + "%").join(", ") : ""), g.measured, idx, k === "era"));
  });
  box.append(el("p", { class: "g-why", text: "The material is learned from the Met and Cleveland records only. The findspot is the weakest line: on lots the model had never seen it was right about half of the time inside these three museums, and for a museum that is not among them it is close to chance. Read it as “closest to”, not as a finding." }));
  $("guesses").after(box);
}

/* the five plates: sweep the mouse across a plate to turn through that object's photos */
function neighbours(d) {
  const box = $("neighbours"); box.innerHTML = "";
  d.neighbours.forEach((n, i) => {
    const rows = n.photos && n.photos.length ? n.photos : (n.photo_row !== null ? [n.photo_row] : []);
    const best = Math.max(0, rows.indexOf(n.photo_row));
    const img = rows.length ? gone(el("img", { src: photoUrl(rows[best], 420), alt: "", loading: "lazy" })) : null;
    const dots = el("div", { class: "pg", "aria-hidden": "true" }, rows.length > 1 ? rows.map(() => el("i")) : []);
    const ph = el("div", { class: "ph" }, el("span", { class: "rank", text: String(i + 1) }), img, dots);
    const card = el("button", { class: "nb", type: "button", style: "--i:" + i, "aria-label": "Open " + n.title + ", compare with your photo", "data-site": n.findspot || "", "data-era": n.period || "" },
      ph,
      el("div", { class: "body" },
        el("div", { class: "sim" }, scaleBar(n.similarity, 14, true), el("b", { text: n.similarity.toFixed(2) })),
        el("h3", { class: "bih" }, biText(n.title, n.title_fr)),
        el("div", { class: "meta", text: n.museum + " · " + n.object_number + (rows.length > 1 ? " · " + rows.length + " photos" : "") }),
        n.louvre && n.credit ? el("div", { class: "credit sm", text: n.credit }) : null,
        el("div", { class: "tags" }, [[n.period, n.period_fr], n.louvre && n.type === n.title ? [] : [n.type, n.type_fr], [n.medium]].filter((x) => x[0]).map((x) => el("span", {}, biText(x[0], x[1]))))));
    const mark = (k) => dots.childNodes.forEach((c, j) => c.classList.toggle("on", j === k));
    mark(best);
    if (rows.length > 1 && img) {
      let shown = best, warmed = false;
      ph.addEventListener("mouseenter", () => { if (!warmed) { warmed = true; rows.forEach((r) => { new Image().src = photoUrl(r, 420); }); } });
      ph.addEventListener("mousemove", (ev) => {
        const b = ph.getBoundingClientRect(), k = clamp(Math.floor((ev.clientX - b.left) / b.width * rows.length), 0, rows.length - 1);
        if (k !== shown && img.isConnected) { shown = k; img.src = photoUrl(rows[k], 420); mark(k); }
      });
      ph.addEventListener("mouseleave", () => { if (shown !== best && img.isConnected) { shown = best; img.src = photoUrl(rows[best], 420); mark(best); } });
    }
    card.addEventListener("click", () => openRecord(n.artifact_key, rows[best]));
    box.append(card);
  });
}

/* ---------- the dialog: one object's record, its photos (move, zoom, rotate) and a split view against your photo */
async function openRecord(key, startRow) {
  const dlg = $("dlg"); dlg.innerHTML = "";
  let r;
  try { r = await (await fetch("/api/object/" + encodeURIComponent(key))).json(); } catch (e) { toast("Could not load the record.", true); return; }
  if (r.error) { toast(r.error, true); return; }
  const img = el("img", { alt: r.title, draggable: "false" });
  const stage = el("div", { class: "stage", tabindex: "0" }, img);
  const dpan = new Pan(stage, img);
  img.addEventListener("load", () => { big.classList.remove("missing"); dpan.reset(false, true); });
  img.addEventListener("error", () => big.classList.add("missing"));   // keep the image element so the next photo can still be shown
  const imgB = el("img", { alt: r.title, draggable: "false" }), imgA = el("img", { alt: "Your photo", draggable: "false" });
  const cmp = el("div", { class: "cmpbox", hidden: true, tabindex: "0", "aria-label": "Split view. Drag, or use the left and right arrow keys." },
    imgB, imgA, el("span", { class: "lab l", text: "Your photo" }), el("span", { class: "lab r", text: "Collection" }), el("div", { class: "handle" }));
  const setCut = (p) => { p = clamp(p, 2, 98); cmp.style.setProperty("--cut", (100 - p) + "%"); cmp.dataset.p = p; };
  setCut(50);
  const dragCut = (e) => { const b = cmp.getBoundingClientRect(); setCut((e.clientX - b.left) / b.width * 100); };
  cmp.addEventListener("pointerdown", (e) => { cmp.setPointerCapture(e.pointerId); dragCut(e); cmp.dragging = true; });
  cmp.addEventListener("pointermove", (e) => { if (cmp.dragging) dragCut(e); });
  cmp.addEventListener("pointerup", () => { cmp.dragging = false; });
  cmp.addEventListener("keydown", (e) => { if (e.key === "ArrowLeft") { setCut(Number(cmp.dataset.p) - 4); e.preventDefault(); } if (e.key === "ArrowRight") { setCut(Number(cmp.dataset.p) + 4); e.preventDefault(); } });

  const rows = r.photos.map((p) => p.row);
  let cur = rows.includes(startRow) ? startRow : rows[0];
  const strip = el("div", { class: "strip" });
  let on3 = false;
  const credBox = el("div", { class: "credits" });            // Louvre: the credit and the museum's record link of the photo that is shown
  const showCredit = (row) => {
    credBox.innerHTML = "";
    if (!r.louvre) return;
    const p = r.photos.find((x) => x.row === row);
    credBox.append(creditLine({ louvre: true, credit: p && p.credit || "", permalink: p && p.permalink || r.source_url || "" }, "credit"));
  };
  const show = (row) => {
    cur = row; img.src = photoUrl(row, 1600); imgB.src = photoUrl(row, 1100); showCredit(row);
    strip.querySelectorAll("button").forEach((b) => b.classList.toggle("on", Number(b.dataset.row) === row));
  };
  rows.forEach((row, i) => { const b = el("button", { type: "button", "data-row": row, "aria-label": "Photo " + (i + 1) }, gone(el("img", { src: photoUrl(row, 140), alt: "" }))); b.addEventListener("click", () => show(row)); strip.append(b); });

  const tb = (id, act, title) => el("button", { type: "button", class: "tb", "data-act": act, title, "aria-label": title }, use(id, "", "0 0 24 24"));
  const tools = el("div", { class: "ptools bottom" }, tb("i-rotl", "rotl", "Rotate left"), tb("i-rotr", "rotr", "Rotate right"), tb("i-minus", "out", "Zoom out"), tb("i-plus", "in", "Zoom in"), tb("i-fit", "fit", "Fit to the box"));
  tools.addEventListener("click", (e) => { const b = e.target.closest("[data-act]"); if (b) ({ rotl: () => dpan.turn(-1), rotr: () => dpan.turn(1), out: () => dpan.zoomAt(0, 0, 0.8, true), in: () => dpan.zoomAt(0, 0, 1.25, true), fit: () => dpan.reset(true) }[b.dataset.act])(); });
  const big = el("div", { class: "big" }, stage, cmp, tools, el("p", { class: "hint dhint", text: "Drag to move · Scroll to zoom · Shift + drag to rotate" }));
  big.querySelector(".dhint").addEventListener("animationend", (e) => e.target.remove());

  let cmpBtn = null, sw = null;
  const st3 = { t0: 0, x0: 0, go: false, k: 0, a0: 0 }; let back3 = null, hint3 = 0;
  const badge3 = el("span", { class: "mt-badge", hidden: true, "aria-hidden": "true" }); big.append(badge3);
  const leave3 = () => { if (back3 !== null && back3 !== cur) show(back3); back3 = null; sweepReset(st3); clearTimeout(hint3); badge3.hidden = true; };
  stage.addEventListener("mouseenter", () => { if (on3) rows.forEach((x) => { new Image().src = photoUrl(x, 1600); }); });
  stage.addEventListener("mousemove", (ev) => {
    if (!on3 || dpan.moved) return;
    const k = sweepPick(ev, stage, st3, rows.length, { top: 56, bottom: 84 }, Math.max(0, rows.indexOf(cur))); if (k < 0) return;
    if (back3 === null) back3 = cur;
    if (rows[k] !== cur) show(rows[k]);
    clearTimeout(hint3); badge3.textContent = (k + 1) + " / " + rows.length; badge3.hidden = false;
  });
  stage.addEventListener("mouseleave", leave3);
  stage.addEventListener("pointerdown", () => { back3 = null; });                   // a click keeps the photo that is shown
  const set3 = (on) => {                                      // 3D: the mouse turns through this object's photos
    if (on && cmpBtn && !cmp.hidden) cmpBtn.click();          // the split view is flat: leave it first
    on3 = on; big.classList.toggle("mt-on", on); sw.set(on);
    if (!on) { leave3(); return; }
    badge3.textContent = "Move the mouse left or right to turn the photo"; badge3.hidden = false;
    clearTimeout(hint3); hint3 = setTimeout(() => { if (back3 === null) badge3.hidden = true; }, 4000);
  };
  sw = View3D.makeSwitch((on) => { M3.on = on; set3(on); }); big.append(sw); sw.hidden = rows.length < 2;
  if (rows.length >= 2 && M3.on) { sw.set(true); set3(true); }      // 3D is the default here too; the 2D / 3D choice is the same everywhere
  if (S.url) {                                                // the split view needs your photo
    imgA.src = S.url;
    cmpBtn = el("button", { class: "btn ghost", type: "button" }, use("i-compare", "bi", "0 0 24 24"), "Compare with your photo");
    cmpBtn.addEventListener("click", () => {
      if (cmp.hidden && on3) { sw.set(false); set3(false); }   // the split view is flat
      const on = cmp.hidden; cmp.hidden = !on; stage.hidden = on; tools.hidden = on;
      cmpBtn.lastChild.textContent = on ? "Back to zoom view" : "Compare with your photo";
      if (on) cmp.focus();
    });
  }
  const dl = el("dl");
  const add = (k, v, fr) => { if (v) dl.append(el("dt", { text: k }), el("dd", {}, biText(v, fr))); };
  add("Museum", r.museum + " · " + r.object_number); add("Period", r.period, r.period_fr); add("Type", r.louvre && r.type === r.title ? "" : r.type, r.type_fr); add("Material", r.medium); add("Findspot", r.findspot);
  add("Photos", r.photos.length + (r.photos.length === 1 ? " photo" : " photos") + " in the collection");
  const info = el("div", { class: "info" }, el("h3", { class: "bih" }, biText(r.title, r.title_fr)), credBox, dl, cmpBtn,
    r.source_url ? el("a", { href: r.source_url, target: "_blank", rel: "noopener noreferrer", text: "Open the museum's own page" }) : null,
    typeof askPanel === "function" ? askPanel(r) : null,
    el("button", { class: "btn ghost close", type: "button", text: "Close" }));
  info.querySelector(".close").addEventListener("click", () => dlg.close());
  const stripCap = el("p", { class: "strip-cap", text: rows.length > 1 ? "All " + rows.length + " photos of this object, every view we have. Move the mouse across the photo to turn them, or click one. 2D keeps it still." : (rows.length ? "1 photo of this object." : "") });
  dlg.append(el("div", { class: "dlg" }, big, info, stripCap, strip));
  if (rows.length) show(cur); else strip.hidden = true;
  dlg.onkeydown = (e) => {                                    // arrow keys turn through the photos (unless the split handle has focus)
    if (rows.length < 2 || e.target === cmp || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
    if (on3 && e.target.closest && e.target.closest(".v3")) return;
    e.preventDefault(); show(rows[(rows.indexOf(cur) + (e.key === "ArrowRight" ? 1 : -1) + rows.length) % rows.length]);
  };
  dlg.showModal();
}
$("dlg").addEventListener("click", (e) => { if (e.target === $("dlg")) $("dlg").close(); });

/* ---------- points that light up together: plates, findspots on the map, periods on the time scale */
function clearHl() { document.querySelectorAll("#results .hl").forEach((n) => n.classList.remove("hl")); }
function linkHover(e) {
  const t = e.target.closest ? e.target.closest(".nb, .dot, .era") : null;
  clearHl(); if (!t) return;
  const all = (sel) => Array.from(document.querySelectorAll("#results " + sel));
  t.classList.add("hl");
  if (t.classList.contains("nb")) {
    all(".dot").filter((n) => n.dataset.site && n.dataset.site === t.dataset.site).forEach((n) => n.classList.add("hl"));
    all(".era").filter((n) => n.dataset.era === t.dataset.era).forEach((n) => n.classList.add("hl"));
  } else if (t.classList.contains("dot")) {
    all(".nb").filter((n) => n.dataset.site === t.dataset.site).forEach((n) => n.classList.add("hl"));
  } else {
    all(".nb").filter((n) => n.dataset.era === t.dataset.era).forEach((n) => n.classList.add("hl"));
  }
}
$("results").addEventListener("mouseover", linkHover);
$("results").addEventListener("mouseleave", clearHl);
$("results").addEventListener("focusin", linkHover);
$("results").addEventListener("focusout", clearHl);

/* ---------- schematic map of the Nile (papyrus plate) */
const LAT_TOP = 31.9, LAT_BOT = 23.6, LON_L = 29.4, LON_R = 34.7, MW = 270, MH = 470;
const mx = (lon) => (lon - LON_L) / (LON_R - LON_L) * MW, my = (lat) => (LAT_TOP - lat) / (LAT_TOP - LAT_BOT) * MH;
const P = (pts) => pts.map(([lat, lon]) => mx(lon).toFixed(1) + "," + my(lat).toFixed(1)).join(" ");
const NILE = [[23.6, 32.95], [24.09, 32.9], [24.98, 32.87], [25.29, 32.55], [25.7, 32.64], [26.16, 32.72], [26.05, 32.24], [26.56, 31.69], [27.18, 31.18], [27.73, 30.84], [28.11, 30.75], [29.07, 31.1], [30.03, 31.23], [30.17, 31.13]];
const ROSETTA = [[30.17, 31.13], [30.6, 31.0], [31.0, 30.8], [31.47, 30.42]];
const DAMIETTA = [[30.17, 31.13], [30.7, 31.3], [31.0, 31.5], [31.5, 31.82]];
const SEA = [[31.9, 29.4], [31.9, 34.7], [31.4, 34.7], [31.25, 34.0], [31.1, 33.0], [31.28, 32.3], [31.5, 31.82], [31.55, 31.0], [31.47, 30.42], [31.2, 29.9], [31.0, 29.4]];
const GULF = [[29.97, 32.55], [29.6, 32.35], [29.1, 32.65], [28.35, 33.1], [27.25, 33.8], [26.75, 33.93], [26.1, 34.28], [25.1, 34.7], [27.9, 34.7], [27.95, 34.0], [28.4, 33.5], [29.2, 33.0], [30.05, 32.6]];
const CITIES = [["Cairo", 30.04, 31.24, 7, 4], ["Luxor", 25.7, 32.64, 7, 4], ["Aswan", 24.09, 32.9, 7, 4], ["Alexandria", 31.2, 29.9, -20, 17]];
const WATER = "#8FB8E8", NILE_C = "#1F4FA8", INK = "#2A2108";

function map(d) {
  const s = $("map"); s.innerHTML = "";
  s.append(svg("polygon", { points: P(SEA), fill: WATER }), svg("polygon", { points: P(GULF), fill: WATER }));
  for (const line of [NILE, ROSETTA, DAMIETTA]) s.append(svg("polyline", { points: P(line), fill: "none", stroke: NILE_C, "stroke-width": line === NILE ? 3.6 : 2.4, "stroke-linejoin": "round", "stroke-linecap": "round" }));
  const inside = [], outside = [];
  for (const p of d.sites) (p.lat <= LAT_TOP && p.lat >= LAT_BOT && p.lon >= LON_L && p.lon <= LON_R ? inside : outside).push(p);
  for (const [name, lat, lon, dx, dy] of CITIES) {
    const near = inside.some((p) => Math.hypot(mx(p.lon) - mx(lon), my(p.lat) - my(lat)) < 34);   // the findspot label takes over
    s.append(svg("circle", { cx: mx(lon), cy: my(lat), r: 2.8, fill: INK }));
    if (!near) s.append(svg("text", { x: mx(lon) + dx, y: my(lat) + dy, "text-anchor": "start", "font-size": 12.5, fill: "#5B4A18", text: name }));
  }
  inside.sort((a, b) => b.lat - a.lat);
  const groups = new Map();
  for (const p of inside) {
    const g = svg("g", { class: "dot", "data-site": p.name, tabindex: "0" }), r = 5 + 2.5 * p.count;
    g.append(svg("circle", { class: "core", cx: mx(p.lon), cy: my(p.lat), r, fill: "#D5553F", stroke: "#8E2A1C", "stroke-width": 2, opacity: 0.95 }),
      svg("circle", { class: "ring", cx: mx(p.lon), cy: my(p.lat), r: r + 3, fill: "none", "stroke-width": 1.4 }));
    groups.set(p.name, g); s.append(g);
  }
  let lastY = -99;
  for (const p of inside) {                                                // labels pushed apart so they do not overlap
    const g = groups.get(p.name), x = mx(p.lon), y0 = my(p.lat), r = 5 + 2.5 * p.count + 3, right = x < MW * 0.55;
    const y = Math.max(y0, lastY + 15); lastY = y;
    const tx = right ? Math.max(x + r + 16, 150) : x - r - 16;
    g.append(svg("line", { x1: x + (right ? r : -r), y1: y0, x2: tx + (right ? -4 : 4), y2: y - 4, stroke: INK, "stroke-width": 1 }),
      svg("text", { x: tx, y: y, "text-anchor": right ? "start" : "end", "font-size": 13.5, "font-weight": 700, fill: INK, text: p.name + (p.count > 1 ? " ×" + p.count : "") }));
  }
  const note = !d.sites.length ? "None of the five closest objects has a recorded findspot with coordinates." : outside.length ? outside.length + " findspot" + (outside.length > 1 ? "s" : "") + " fall outside this map: " + outside.map((p) => p.name).join(", ") + "." : "";
  $("map").parentElement.querySelector("figcaption").textContent = "Schematic map, not to scale. Dot size shows how many of the five closest objects come from that findspot." + (note ? " " + note : "");
}

/* ---------- the periods on one time scale */
const T0 = -3500, T1 = 1000;
function yr(y) { return y < 0 ? (-y) + " BCE" : y + " CE"; }
function span(e) { return e.start < -1e8 ? "before " + yr(e.end) : e.end > 1e8 ? "from " + yr(e.start) : (e.start < 0 && e.end < 0 ? (-e.start) + "–" + (-e.end) + " BCE" : yr(e.start) + "–" + yr(e.end)); }
function timeline(d) {
  const W = 620, LABEL = 172, VOTES = 182, X0 = 242, X1 = 606, ROW = 26, TOP = 6, H = TOP + ROW * d.eras.length + 30;
  const x = (t) => X0 + (clamp(t, T0, T1) - T0) / (T1 - T0) * (X1 - X0);
  const votes = {}; d.neighbour_periods.forEach((p) => { votes[p] = (votes[p] || 0) + 1; });
  const top = d.guesses.era && d.guesses.era.value;
  const s = svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": "Periods of Egyptian history with the periods of the five closest objects marked" });
  for (const t of [-3000, -2000, -1000, 0, 1000]) {
    s.append(svg("line", { x1: x(t), x2: x(t), y1: TOP, y2: TOP + ROW * d.eras.length, stroke: "rgba(227,185,76,.22)", "stroke-width": 1 }),
      svg("text", { x: t === 1000 ? W - 2 : x(t), y: H - 8, "text-anchor": t === 1000 ? "end" : "middle", "font-size": 12.5, fill: "#C3CDDD", text: t === 0 ? "1 CE" : t < 0 ? (-t) + " BCE" : t + " CE" }));
  }
  d.eras.forEach((e, i) => {
    const y = TOP + i * ROW, v = votes[e.name] || 0, isTop = e.name === top, g = svg("g", { class: "era", "data-era": e.name });
    const x0 = x(Math.max(e.start, T0)), x1 = x(Math.min(e.end, T1));
    const fill = v ? (isTop ? "#E3B94C" : "#2CC2B2") : "#3A362E";
    g.append(svg("rect", { class: "rowbg", x: 0, y: y, width: W, height: ROW, fill: v ? "rgba(227,185,76,.10)" : "rgba(0,0,0,0)" }));
    g.append(svg("text", { x: LABEL, y: y + 18, "text-anchor": "end", "font-size": 14.5, "font-weight": v ? 700 : 400, fill: v ? "#F6DC85" : "#C3CDDD", text: e.name }));
    for (let k = 0; k < v; k++) g.append(svg("rect", { x: VOTES + k * 10, y: y + 7, width: 8, height: 12, fill: isTop ? "#E3B94C" : "#2CC2B2" }));
    const bar = svg("rect", { class: "bar", x: x0, y: y + 5, width: Math.max(3, x1 - x0), height: ROW - 10, fill: fill, stroke: v ? "#F6DC85" : "#5A5446", "stroke-width": 1 });
    bar.append(svg("title", { text: e.name + ", " + span(e) + ", " + fmt(e.n) + " objects in the collection" }));
    g.append(bar);
    const fitsRight = x1 < X1 - 80;
    g.append(svg("text", { x: fitsRight ? x1 + 6 : x0 - 6, y: y + 18, "text-anchor": fitsRight ? "start" : "end", "font-size": 12.5, fill: "#C3CDDD", text: span(e) }));
    s.append(g);
  });
  $("timeline").innerHTML = ""; $("timeline").append(s);
  const parts = Object.entries(votes).sort((a, b) => b[1] - a[1]).map(([k, v]) => v + " " + k);
  $("timeNote").textContent = "Squares: how many of the five closest objects are dated to each period (" + parts.join(", ") + "). Gold marks the suggested period, turquoise the others. All bars share one time scale, so short periods look short.";
}

/* ---------- why */
function why(d) {
  const ul = $("why"); ul.innerHTML = "";
  for (const t of d.why) ul.append(el("li", { text: t }));
  const a = d.about_period, era = d.guesses.era && d.guesses.era.value, box = $("about"); box.innerHTML = "";
  if (a && era) {
    const list = (arr) => arr.slice(0, 3).map(([n, c]) => n + " (" + fmt(c) + ")").join(", ");
    box.hidden = false;
    box.append(el("h3", { text: "About the " + era + (a.years ? " (" + a.years + ")" : "") }),
      el("p", { text: fmt(a.n) + " objects in the collection are dated to this period." + (a.sites && a.sites.length ? " The most common findspots are " + list(a.sites) + "." : "") + (a.types && a.types.length ? " The most common kinds of object are " + list(a.types) + "." : "") }));
  } else box.hidden = true;
  const lm = $("limits"); lm.innerHTML = "";
  for (const t of d.limits) lm.append(el("p", { text: t }));
  lm.append(el("p", { text: "Answered in " + d.ms + " ms from a " + d.photo.width + " × " + d.photo.height + " px photo." }));
}

/* =====================================================================================================
   Choose a part of the photo to search (crop), and several photos of one object
   ===================================================================================================== */
const crop = { on: false, r: null, mode: null, start: null };
function cropRect() { const b = $("stage").getBoundingClientRect(); return b; }
function cropPaint() {
  const s = $("cropSel"), r = crop.r; s.hidden = !r;
  if (r) { s.style.left = r.x + "px"; s.style.top = r.y + "px"; s.style.width = r.w + "px"; s.style.height = r.h + "px"; }
}
function cropToggle(force) {
  const on = force === undefined ? !crop.on : !!force;
  if (on === crop.on) return;
  crop.on = on; $("cropLayer").hidden = !on; $("stage").classList.toggle("cropping", on);
  document.querySelector('[data-act="crop"]').classList.toggle("on", on);
  if (on) { const b = cropRect(); crop.r = { x: b.width * 0.2, y: b.height * 0.2, w: b.width * 0.6, h: b.height * 0.6 }; cropPaint(); $("hint").hidden = true; }
  syncTools(); syncMt();
}
(function cropEvents() {
  const layer = $("cropLayer");
  layer.addEventListener("pointerdown", (e) => {
    e.stopPropagation(); layer.setPointerCapture(e.pointerId);
    const b = cropRect(), x = e.clientX - b.left, y = e.clientY - b.top, h = e.target.dataset ? e.target.dataset.h : null;
    crop.start = { x, y, r: { ...crop.r } };
    if (h) crop.mode = h; else if (e.target === $("cropSel")) crop.mode = "move"; else { crop.mode = "new"; crop.r = { x, y, w: 0, h: 0 }; }
  });
  layer.addEventListener("pointermove", (e) => {
    if (!crop.mode) return;
    const b = cropRect(), x = clamp(e.clientX - b.left, 0, b.width), y = clamp(e.clientY - b.top, 0, b.height), s = crop.start, o = s.r;
    if (crop.mode === "new") crop.r = { x: Math.min(s.x, x), y: Math.min(s.y, y), w: Math.abs(x - s.x), h: Math.abs(y - s.y) };
    else if (crop.mode === "move") crop.r = { ...o, x: clamp(o.x + x - s.x, 0, b.width - o.w), y: clamp(o.y + y - s.y, 0, b.height - o.h) };
    else {
      let x0 = o.x, y0 = o.y, x1 = o.x + o.w, y1 = o.y + o.h; const m = crop.mode;
      if (m.includes("w")) x0 = Math.min(x, x1 - 24); if (m.includes("e")) x1 = Math.max(x, x0 + 24);
      if (m.includes("n")) y0 = Math.min(y, y1 - 24); if (m.includes("s")) y1 = Math.max(y, y0 + 24);
      crop.r = { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
    }
    cropPaint();
  });
  const end = () => { if (crop.mode === "new" && crop.r && (crop.r.w < 24 || crop.r.h < 24)) crop.r = crop.start.r; crop.mode = null; cropPaint(); };
  layer.addEventListener("pointerup", end); layer.addEventListener("pointercancel", end);
})();
function renderRegion() {                                    // the part inside the frame, as the pixels of the photo (turned and zoomed as shown)
  const img = $("photo"), b = cropRect(), r = crop.r, nw = img.naturalWidth, nh = img.naturalHeight;
  const k = Math.min((b.width - 24) / nw, (b.height - 24) / nh), m = Math.min(1 / (k * pan.s), 1600 / Math.max(r.w, r.h));
  const cv = document.createElement("canvas"); cv.width = Math.max(16, Math.round(r.w * m)); cv.height = Math.max(16, Math.round(r.h * m));
  const g = cv.getContext("2d"); g.fillStyle = "#8a8a8a"; g.fillRect(0, 0, cv.width, cv.height);
  g.translate(m * (b.width / 2 + pan.x - r.x), m * (b.height / 2 + pan.y - r.y)); g.rotate(pan.r * Math.PI / 180); g.scale(m * pan.s * k, m * pan.s * k); g.translate(-nw / 2, -nh / 2); g.drawImage(img, 0, 0);
  return new Promise((res) => cv.toBlob(res, "image/jpeg", 0.92));
}
async function cropSearch() {
  const blob = await renderRegion(); if (!blob) { toast("Could not prepare this part.", true); return; }
  cropToggle(false); run({ file: new File([blob], "part.jpg", { type: "image/jpeg" }) });
}

/* several photos of one object: their fingerprints are averaged */
function renderQueries() {
  const box = $("qstrip"), q = S.queries;
  if (q.length < 2) { box.hidden = true; box.innerHTML = ""; return; }
  box.hidden = false; box.innerHTML = "";
  box.append(el("span", { class: "qlab", text: "Searching with " + q.length + " photos" }));
  q.forEach((it, i) => {
    const b = el("button", { type: "button", class: "qthumb" + (it.url === S.url ? " on" : ""), title: "Show this photo" }, el("img", { src: it.url, alt: "" }));
    const x = el("span", { class: "qx", role: "button", "aria-label": "Remove this photo", title: "Remove from the search" }, use("i-close", "", "0 0 24 24"));
    x.addEventListener("click", (e) => { e.stopPropagation(); removeQuery(i); });
    b.append(x); b.addEventListener("click", () => { S.url = it.url; setStage(it.url, false); renderQueries(); });
    box.append(b);
  });
  syncMt();
}
async function runMulti(queries) {
  const my = ++ticket; $("busy").hidden = false;
  try {
    for (const it of queries) if (!it.md5) {                  // the server keeps each fingerprint, so a photo is only sent once
      const r = await fetch("/api/embed", { method: "POST", headers: { "Content-Type": it.file.type || "application/octet-stream" }, body: it.file });
      const j = await r.json(); if (!r.ok || j.error) throw new Error(j.error || "A photo could not be read."); it.md5 = j.md5;
    }
    const r = await fetch("/api/analyze", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ md5s: queries.map((x) => x.md5) }) });
    const data = await r.json(); if (my !== ticket) return;
    if (!r.ok || data.error) throw new Error(data.error || "The viewer could not analyse these photos.");
    current = data; S.queries = queries; S.url = queries[queries.length - 1].url; cropToggle(false); setStage(S.url, false); render(data, null);
    verdictNote("Combined from " + queries.length + " photos of the same object: their fingerprints are averaged before the search.");
    if (typeof Hist !== "undefined") Hist.add(data, queries[0].url, null);
  } catch (e) { if (my === ticket) toast(e.message || String(e), true); }
  finally { if (my === ticket) $("busy").hidden = true; }
}
function verdictNote(t) { $("verdict").append(el("p", { class: "demo", text: t })); }
function addPhotos(files) {
  if (!S.queries.length) { run({ file: files[0] }); return; }
  const more = files.map((f) => ({ file: f, url: URL.createObjectURL(f), md5: null }));
  runMulti(S.queries.concat(more).slice(0, 8));
}
function removeQuery(i) {
  const left = S.queries.filter((_, j) => j !== i);
  if (!left.length) { reset(); return; }
  if (left.length === 1) { const it = left[0]; if (it.file) run({ file: it.file }); else if (it.row !== undefined) run({ sample: { photo_row: it.row, row: it.row } }); else toast("This photo cannot be searched alone any more. Add it again.", true); return; }
  runMulti(left);
}

const Ready = boot();
