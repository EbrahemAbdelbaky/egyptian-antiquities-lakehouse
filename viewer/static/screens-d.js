/* The Ask screen: a conversation about the collection, with or without a photo.
   A question goes to /api/ask; the server picks the museum records, the language model answers from them, a safety check reads the answer
   and replaces it with the record's own words when it says something the records do not. This screen shows all three: the answer, the records used, and what the check did. */
"use strict";
registerScreen("ask", (() => {
  const MAX_PHOTO = 20 * 1024 * 1024;
  const SUGGEST = [                                             // a few are drawn at random each time the empty screen is shown
    "What is object 26.2.167?", "Tell me about Louvre object E 2454", "What is a canopic jar?", "Is there a faience hippo in the collection?",
    "Tell me about the New Kingdom", "When was the Middle Kingdom?", "What was the Late Period?", "Talk about the Old Kingdom",
    "Who was Amenhotep III?", "Who is Ahmose?", "Tell me about Hatshepsut", "Akhenaten",
    "Tell me about Saqqara", "What was found at Lisht?", "Objects found at Thebes",
    "Show me all objects of Ramesses II", "Show me scarabs of Thutmose III", "Roman Period objects in the Louvre", "All the shabtis in the Met",
    "5 pieces made of gold", "Ten faience amulets", "Are there any glass vessels?", "5 statues",
    "Objects older than 3000 BCE", "Scarabs between 1500 and 1000 BCE", "What objects are on view in the Louvre?", "Objects on display in the Met made of gold",
    "What is the oldest object?", "The 5 oldest objects in the Louvre", "How many objects does the Cleveland museum have?",
    "Which ruler has the most objects?", "Which period has the most objects in the Louvre?", "What is the most common material?",
    "Which find site has the most objects?", "What kind of object is most common in the New Kingdom?",
    "A scarab from each of the three museums, and how they differ", "Compare a shabti in the 3 museums", "An amulet in all three museums: what is the difference?",
    "What are the periods of ancient Egypt?", "Which rulers are in the New Kingdom?", "What is the difference between the Middle Kingdom and the New Kingdom?",
    "Compare Ramesses II and Amenhotep III", "Compare 26.2.167 and 26.7.128", "Show me a random object", "Where is Saqqara?",
    "What can you do?"];
  const pickSome = (n) => { const a = SUGGEST.slice(); for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a.slice(0, n); };
  let root, logEl, boxEl, input, sendBtn, photoBtn, fileIn, thumbEl, modeEl, recEl, idBtn, newBtn;
  let history = [], photo = null, busy = false, records = [], pinned = null, pinEl, pending = null, topic = "";

  const MODE_TEXT = {
    model: ["", (s) => "The language model is running (" + s.model + "). It answers only from the museums' records, and a safety check reads every answer before you see it."],
    demo: ["warn", () => "Demo mode: no language model is running, so each answer is cut straight from the closest record. Start model_server.py to hear the trained assistant."],
    off: ["warn", (s) => s.note || "The assistant is not loaded."],
  };

  async function showMode() {
    let s;
    try { s = await (await fetch("/api/ask-status")).json(); } catch (e) { s = { mode: "off", note: "The viewer did not answer." }; }
    const [tone, text] = MODE_TEXT[s.mode] || MODE_TEXT.off;
    modeEl.className = "note ask-mode" + (tone ? " " + tone : "");
    modeEl.textContent = text(s);
    const off = s.mode === "off";
    sendBtn.disabled = off || busy; input.disabled = off;
  }

  function b64(blob) {
    return new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = () => no(r.error); r.readAsDataURL(blob); });
  }

  function say(role, text, extra) {
    const m = el("div", { class: "msg " + (role === "me" ? "me" : "bot") + (extra && extra.replaced ? " replaced" : "") },
      el("span", { class: "who", text: role === "me" ? "You" : "Guide" }));
    if (extra && extra.shot) m.append(el("img", { class: "shot", src: extra.shot, alt: "The photo you sent" }));
    m.append(el("div", { class: "body", text }));
    return m;
  }

  function reasonsOf(g) {
    if (!g || !g.replaced) return null;
    const why = [].concat(g.reasons || []);
    return el("div", { class: "guard bad" },
      "The safety check did not accept the model's own wording, so this is the museum record's text instead.",
      why.length ? el("details", {}, el("summary", { text: "What the check found" }), el("ul", {}, why.map((w) => el("li", { text: w })))) : null);
  }

  function addAnswer(out) {
    const m = say("bot", out.answer, { replaced: out.guard && out.guard.replaced });
    const used = out.records || [];
    if (used.length) m.append(el("div", { class: "used" }, "Answered from",
      used.map((r) => el("span", { class: "chip", text: r.museum + " " + r.object_number }))));
    const g = reasonsOf(out.guard);
    if (g) m.append(g);
    else if (out.guard && out.guard.claims_checked) m.append(el("p", { class: "guard", text: out.guard.claims_checked + " factual claim" + (out.guard.claims_checked === 1 ? "" : "s") + " checked against the records." }));
    if (out.compare && out.compare.items && out.compare.items.length) {     // one similar object per museum, side by side
      const cols = out.compare.items, rows = out.compare.table || [];
      const head = el("tr", {}, el("th", { text: "" }), cols.map((o) => {
        const pic = o.row != null ? gone(el("img", { src: photoUrl(o.row, 240), alt: o.title || "" })) : el("div", { class: "nopic", text: "no photo" });
        const b = el("button", { type: "button", class: "cmp-pic", title: "Open its record" }, pic, el("b", { text: o.museum || "" }));
        if (o.key) b.addEventListener("click", () => openRecord(o.key, o.row)); else b.disabled = true;
        return el("th", {}, b);
      }));
      const body = rows.map((r) => el("tr", { class: r.differs ? "diff" : "" }, el("th", { text: r.field }), r.values.map((v) => el("td", { text: v || "—" }))));
      m.append(el("div", { class: "ask-cmp" }, el("table", {}, el("thead", {}, head), el("tbody", {}, body)),
        el("p", { class: "lk", text: "Gold rows: the records disagree. — : that museum's record does not give it." })));
    }
    const listed = (out.list && out.list.items) || [];
    const looks = listed.length ? listed : (out.photo && out.photo.looks_like) || [];
    if (looks.length) {                                         // "show me objects like this": the photo models already found them; no language model needed
      const PAGE = 24;
      const strip = el("div", { class: "ask-looks" }, looks.map((o, i) => {
        const b = el("button", { type: "button", title: o.title + " · " + o.museum + " " + o.object_number },
          gone(el("img", { src: photoUrl(o.row, 200), alt: o.title, loading: "lazy" })), el("span", { text: o.title }));
        b.addEventListener("click", () => openRecord(o.key, o.row));
        if (i >= PAGE) b.hidden = true;
        return b;
      }));
      let moreBtn = null;
      if (looks.length > PAGE) {                                 // "all the objects of ...": 24 at a time
        moreBtn = el("button", { type: "button", class: "btn ghost", text: "Show more (" + (looks.length - PAGE) + ")" });
        moreBtn.addEventListener("click", () => {
          const hid = [...strip.children].filter((x) => x.hidden).slice(0, PAGE); hid.forEach((x) => { x.hidden = false; });
          const left = [...strip.children].filter((x) => x.hidden).length;
          if (left) moreBtn.textContent = "Show more (" + left + ")"; else moreBtn.remove();
        });
      }
      const cap = listed.length ? (out.list.note || (out.list.kind === "similar" ? "Closest first. Click one to open its record and ask about it." :
        "Click one to open its record and ask about it.")) : "Objects in the collection that look like your photo (click one to open its record and ask about it):";
      m.append(el("div", { class: "ask-looks-box" }, el("p", { class: "lk", text: cap }), strip, moreBtn));
    }
    if (out.photo && out.photo.sent) {
      if (out.photo.egyptian_check === "outside") m.append(el("div", { class: "guard bad" }, "The photo check says this does not look like an Egyptian museum piece, so no record was taken from the photo."));
      else if (!used.length && !looks.length && !out.compare) m.append(el("p", { class: "guard", text: "No record matched this photo with enough confidence." }));
    }
    logEl.append(m);
    scroll();
  }

  const scroll = () => { logEl.scrollTop = logEl.scrollHeight; };

  function renderRecords() {
    recEl.innerHTML = "";
    if (!records.length) { recEl.append(el("p", { class: "none", text: "No record yet. Ask a question and the records it is answered from appear here." })); return; }
    recEl.append(el("ul", { class: "rec-list" }, records.map((r, i) => el("li", { class: "rec" + (i === 0 ? " first" : "") },
      el("span", { class: "t", text: r.title || "(no title)" }),
      el("span", { class: "m" }, el("span", { class: "chip", style: "margin:0", text: r.museum }), el("b", { text: r.object_number })),
      r.source_url ? el("a", { href: r.source_url, target: "_blank", rel: "noopener noreferrer", text: "Open the museum's page" }) : null))));
  }

  function setPhoto(file) {
    if (!file) { photo = null; thumbEl.innerHTML = ""; return; }
    if (!/^image\//.test(file.type || "")) { thumbEl.replaceChildren(el("span", { class: "ask-hint", text: "That file is not a photo. Use a JPG, PNG or WEBP picture." })); photo = null; return; }
    if (file.size > MAX_PHOTO) { thumbEl.replaceChildren(el("span", { class: "ask-hint", text: "That photo is larger than 20 MB." })); photo = null; return; }
    photo = file;
    const url = URL.createObjectURL(file);
    const x = el("button", { type: "button", "aria-label": "Remove the photo", title: "Remove the photo", text: "×" });
    x.addEventListener("click", () => { URL.revokeObjectURL(url); setPhoto(null); });
    thumbEl.replaceChildren(el("div", { class: "ask-thumb" }, el("img", { src: url, alt: "" }), el("span", { text: "This photo goes with your question" }), x));
  }

  function setPinned(obj) {
    pinned = obj && obj.object_number ? obj : null;
    if (!pinEl) return;
    if (!pinned) { pinEl.replaceChildren(); return; }
    const x = el("button", { type: "button", "aria-label": "Stop asking about this object", title: "Stop asking about this object", text: "×" });
    x.addEventListener("click", () => setPinned(null));
    const back = pinned.from ? el("button", { type: "button", class: "linkish", text: "Back to " + pinned.from }) : null;
    if (back) back.addEventListener("click", () => history_back(pinned.from));
    pinEl.replaceChildren(el("div", { class: "ask-pin" }, el("span", { class: "k", text: "Asking about" }),
      el("b", { text: pinned.title || "(no title)" }), el("span", { class: "m", text: (pinned.museum || "") + " " + pinned.object_number }), back, x));
  }
  function history_back(from) { const it = NAV.flatMap((g) => g.items).find((i) => i.label === from); goto(it ? it.id : "collection"); }

  // other screens hand the Ask screen a photo, an object or a question: AskBus.open({ photo, object, question, identify })
  window.AskBus = {
    open(o) { pending = o || {}; goto("ask"); if (root) consume(); },
  };
  async function consume() {
    const o = pending; pending = null;
    if (!o || busy) return;
    reset();
    if (o.object) setPinned(o.object);
    if (o.photo) setPhoto(o.photo);
    else if (o.identify) await useIdentifyPhoto();
    if (o.question) { input.value = o.question; if (o.send) ask(); }
  }

  async function useIdentifyPhoto() {
    if (!S.url) { thumbEl.replaceChildren(el("span", { class: "ask-hint", text: "There is no photo in Identify yet." })); return; }
    try { const q = (S.queries || []).slice(-1)[0]; setPhoto((q && q.file) || await (await fetch(S.url)).blob()); }
    catch (e) { thumbEl.replaceChildren(el("span", { class: "ask-hint", text: "That photo could not be read." })); }
  }

  function reset() {
    if (busy) return;
    history = []; records = []; topic = ""; setPhoto(null); setPinned(null); logEl.replaceChildren(emptyState()); renderRecords(); input.value = ""; input.focus();
    photoBtn.disabled = false; idBtn.disabled = false;
  }

  function emptyState() {
    const sug = el("div", { class: "ask-sugg" });
    const fill = () => sug.replaceChildren(...pickSome(6).map((t) => { const b = el("button", { type: "button", text: t }); b.addEventListener("click", () => { input.value = t; input.focus(); }); return b; }),
      (() => { const r = el("button", { type: "button", class: "more", title: "Other examples", text: "↻ Other examples" }); r.addEventListener("click", fill); return r; })());
    fill();
    return el("div", { class: "ask-empty" }, el("h2", { text: "Ask about an object" }),
      el("p", { text: "Type a question, or attach a photo and ask what it is. The guide answers only from the records of the Met, the Cleveland Museum of Art and the Louvre. If the records do not say, it says so." }), sug);
  }

  async function ask() {
    const q = input.value.trim();
    if (busy || !q) return;
    busy = true; sendBtn.disabled = true;
    const first = !history.length, sent = first ? photo : null;
    if (logEl.querySelector(".ask-empty")) logEl.replaceChildren();
    logEl.append(say("me", q, { shot: sent ? URL.createObjectURL(sent) : null }));
    const wait = el("div", { class: "msg bot wait" }, el("span", { class: "who", text: "Guide" }), el("div", { class: "body" }, el("span", { class: "dots" }, el("i"), el("i"), el("i")), "Reading the records…"));
    logEl.append(wait); scroll(); input.value = "";
    try {
      const body = { question: q, history, topic };            // topic: the period / ruler / words of the last list, for 'give me 5 from it'
      if (sent) body.photo = await b64(sent);
      if (first && pinned) body.object = { museum: pinned.museum, object_number: pinned.object_number };
      const r = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const out = await r.json();
      wait.remove();
      if (!r.ok || out.error) { logEl.append(el("div", { class: "note warn", text: out.error || "The assistant could not answer." })); input.value = q; }
      else {
        history = out.messages; if (out.topic !== undefined) topic = out.topic || topic; if (first || (out.records || []).length) { records = out.records || []; renderRecords(); }
        addAnswer(out);
        if (first) { setPhoto(null); photoBtn.disabled = true; idBtn.disabled = true; }       // the photo belongs to the first turn: the records were chosen with it
      }
    } catch (e) {
      wait.remove(); logEl.append(el("div", { class: "note warn", text: "The viewer did not answer. Is it still running?" })); input.value = q;
    }
    busy = false; sendBtn.disabled = false; scroll(); input.focus(); showMode();
  }

  return {
    build(r) {
      root = r;
      modeEl = el("p", { class: "note ask-mode", text: "Checking the assistant…" });
      logEl = el("div", { class: "ask-log", role: "log", "aria-live": "polite", "aria-label": "The conversation" }, emptyState());
      input = el("textarea", { id: "askInput", rows: 2, placeholder: "Ask a question, for example: What is it made of?", "aria-label": "Your question" });
      sendBtn = el("button", { type: "button", class: "btn", text: "Ask" });
      photoBtn = el("button", { type: "button", class: "btn ghost", title: "Attach a photo to your first question" }, "Attach a photo");
      idBtn = el("button", { type: "button", class: "btn ghost", title: "Use the photo you analysed in Identify" }, "Use the Identify photo");
      newBtn = el("button", { type: "button", class: "btn ghost", text: "New conversation" });
      fileIn = el("input", { type: "file", accept: "image/*", hidden: true });
      thumbEl = el("div", { "aria-live": "polite" });
      pinEl = el("div", { "aria-live": "polite" });
      boxEl = el("div", { class: "ask-box" }, pinEl, input, thumbEl,
        el("div", { class: "ask-row" }, sendBtn, photoBtn, idBtn, el("span", { class: "grow" }), newBtn, fileIn),
        el("p", { class: "ask-hint", text: "Enter sends, Shift+Enter starts a new line. Drop or paste a photo anywhere on this page (first question only). Nothing is saved." }));
      recEl = el("div");
      const side = el("aside", { class: "ask-side", "aria-label": "The records used" }, el("section", { class: "panel" }, el("h3", { text: "Records it used" }),
        el("p", { class: "sub", text: "The only sources of the answers." }), recEl),
        el("section", { class: "panel" }, el("h3", { text: "How to read an answer" }), el("ul", { class: "plain" },
          el("li", { text: "Every fact comes from one of the records on this panel." }),
          el("li", { text: "A red line means the safety check rejected the model's wording and the record's own text is shown." }),
          el("li", { text: "A photo is matched by the Identify models; a photo that does not look Egyptian gets no records." }))));
      sendBtn.addEventListener("click", ask);
      photoBtn.addEventListener("click", () => fileIn.click());
      idBtn.addEventListener("click", useIdentifyPhoto);
      newBtn.addEventListener("click", reset);
      fileIn.addEventListener("change", () => { setPhoto(fileIn.files[0]); fileIn.value = ""; });
      input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(); } });
      boxEl.addEventListener("dragover", (e) => { e.preventDefault(); boxEl.classList.add("drag"); });
      boxEl.addEventListener("dragleave", () => boxEl.classList.remove("drag"));
      boxEl.addEventListener("drop", (e) => { e.preventDefault(); e.stopPropagation(); boxEl.classList.remove("drag"); if (!history.length && e.dataTransfer.files[0]) setPhoto(e.dataTransfer.files[0]); });
      input.addEventListener("paste", (e) => {                 // Ctrl+V of a copied picture attaches it
        const f = [...(e.clipboardData && e.clipboardData.files || [])].find((x) => /^image\//.test(x.type));
        if (f && !history.length) { e.preventDefault(); setPhoto(f); }
      });
      root.append(el("div", { class: "page" },
        el("div", { class: "page-head" }, el("h1", { text: "Ask" }), el("p", { text: "Ask about an object in your own words, with or without a photo. The answer comes from the museums' records, and a safety check reads it before you do." })),
        el("div", { class: "ask" }, el("div", { class: "ask-main" }, modeEl, logEl, boxEl), side)));
      renderRecords();
    },
    show() { showMode(); if (pending) consume(); input.focus({ preventScroll: true }); },
    dropPhoto(f) { if (!history.length) setPhoto(f); else AskBus.open({ photo: f }); },
  };
})());


/* ---------- Ask from every screen: a button in the corner, a photo dropped anywhere, and a small "ask about this object" box in every record */
(function askEverywhere() {
  const IMG = (f) => f && /^image\//.test(f.type || "");
  const OWN_DROP = new Set(["identify", "compare"]);            // these screens take a dropped photo themselves
  const here = () => (location.hash.match(/^#\/([a-z]+)/) || [])[1] || "identify";

  const fab = el("button", { type: "button", class: "ask-fab", title: "Ask about an object, with or without a photo" }, use("ask", "", "0 0 56 52"), el("span", { text: "Ask" }));
  fab.addEventListener("click", () => {
    if (here() === "identify" && S.url) AskBus.open({ identify: true, question: "What is this object?" });
    else AskBus.open({});
  });
  const label = () => {
    const id = here();
    fab.hidden = id === "ask";
    fab.lastChild.textContent = id === "identify" && S.url ? "Ask about this photo" : "Ask";
  };
  document.body.append(fab);
  window.addEventListener("hashchange", label);
  setInterval(label, 1500);                                     // the Identify photo can change without a route change
  label();

  const veil = el("div", { class: "ask-veil", hidden: true }, el("div", {}, use("ask", "", "0 0 56 52"), el("p", { text: "Drop the photo to ask about it" })));
  document.body.append(veil);
  let depth = 0;
  const wantsIt = (e) => !OWN_DROP.has(here()) && e.dataTransfer && [...e.dataTransfer.types].includes("Files") && !$("dlg").open;
  window.addEventListener("dragenter", (e) => { if (!wantsIt(e)) return; depth++; veil.hidden = false; });
  window.addEventListener("dragover", (e) => { if (wantsIt(e)) e.preventDefault(); });
  window.addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; veil.hidden = true; } });
  window.addEventListener("drop", (e) => {
    depth = 0; veil.hidden = true;
    if (!wantsIt(e)) return;
    e.preventDefault();
    const f = [...e.dataTransfer.files].find(IMG);
    if (!f) { toast("That file is not a photo. Use a JPG, PNG or WEBP picture.", true); return; }
    if (here() === "ask" && Screens.ask.dropPhoto) Screens.ask.dropPhoto(f);
    else AskBus.open({ photo: f, question: "What is this object?" });
  });
  document.addEventListener("paste", (e) => {                   // Ctrl+V of a picture on a screen that is not Identify / Compare / Ask
    if (OWN_DROP.has(here()) || here() === "ask" || /INPUT|TEXTAREA/.test((e.target || {}).tagName || "") || $("dlg").open) return;
    const f = [...(e.clipboardData && e.clipboardData.files || [])].find(IMG);
    if (f) { e.preventDefault(); AskBus.open({ photo: f, question: "What is this object?" }); }
  });
})();

/* the box inside every object record (Collection, Atlas, Identify results...): questions about THIS object, answered in place */
function askPanel(r) {
  const obj = { museum: r.museum, object_number: r.object_number, title: r.title };
  let hist = [], busy = false;
  const log = el("div", { class: "rec-ask-log", "aria-live": "polite" });
  const inp = el("input", { type: "text", placeholder: "Ask about this object…", "aria-label": "Your question about this object" });
  const go = el("button", { type: "button", class: "btn", text: "Ask" });
  const more = el("button", { type: "button", class: "linkish", text: "Open in Ask" });
  const chips = el("div", { class: "rec-ask-chips" }, ["When is it from?", "What is it made of?", "Where was it found?", "Tell me about it."].map((q) => {
    const b = el("button", { type: "button", text: q }); b.addEventListener("click", () => { inp.value = q; send(); }); return b; }));
  async function send() {
    const q = inp.value.trim(); if (!q || busy) return;
    busy = true; go.disabled = true; inp.value = "";
    log.append(el("p", { class: "q", text: q }));
    const wait = el("p", { class: "a wait" }, el("span", { class: "dots" }, el("i"), el("i"), el("i")), " Reading the record…"); log.append(wait);
    try {
      const body = { question: q, history: hist }; if (!hist.length) body.object = obj;
      const res = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const out = await res.json(); wait.remove();
      if (!res.ok || out.error) log.append(el("p", { class: "a bad", text: out.error || "The assistant could not answer." }));
      else {
        hist = out.messages;
        const a = el("p", { class: "a" + (out.guard && out.guard.replaced ? " replaced" : ""), text: out.answer });
        log.append(a);
        if (out.guard && out.guard.replaced) log.append(el("p", { class: "g bad", text: "The safety check replaced the model's wording with the record's own text." }));
        if (out.mode === "demo") log.append(el("p", { class: "g", text: "Demo mode: no language model is running." }));
      }
    } catch (e) { wait.remove(); log.append(el("p", { class: "a bad", text: "The viewer did not answer." })); }
    busy = false; go.disabled = false; inp.focus(); log.scrollTop = log.scrollHeight;
  }
  go.addEventListener("click", send);
  inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); send(); } });
  more.addEventListener("click", () => { $("dlg").close(); AskBus.open({ object: Object.assign({ from: $("crumb").textContent }, obj) }); });
  return el("section", { class: "rec-ask" }, el("h4", {}, use("ask", "", "0 0 56 52"), "Ask about this object"), chips, log,
    el("div", { class: "rec-ask-row" }, inp, go), more);
}
