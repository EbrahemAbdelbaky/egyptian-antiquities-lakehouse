"""ask_api.py - Phase 4: the service the Viewer calls for the "Ask the guide" screen.

  svc = AskService(out_dir, model_url)
  svc.status()                       -> {"mode": "model" | "demo", ...}
  svc.handle(request, analyze)       -> the answer (see ask_engine.AskEngine.ask) plus what the photo check said
      request  {"question": str, "history": [...earlier messages the last answer returned...], "photo": "<base64 jpeg>" (first turn only)}
      analyze  a function the Viewer passes in: analyze(photo_bytes) -> the Viewer's own result for a photo
               (its Egyptian check, its closest collection objects). This module does not read photos itself.

If the model server (model_server.py) is not running the service answers in "demo" mode with MockModel (an answer cut from the record,
no language model) and says so, so a demo is never mistaken for the trained assistant.
"""
import base64
import re
import threading

import ask_engine as A
import listing as L
import retrieval as R
import tourist as T


class AskService:
    def __init__(self, out_dir, model_url: str = "http://127.0.0.1:8770", system_prompt_path=None):
        self.out_dir, self.system_prompt_path = out_dir, system_prompt_path
        self.http = A.HttpModel(model_url, cache=True)
        self.mock = A.MockModel()
        self._engine = None
        self._lock = threading.Lock()                         # one question at a time: the model and the engine are shared

    # ------------------------------------------------------------------ pieces
    def engine(self) -> A.AskEngine:
        if self._engine is None:
            self._engine = A.AskEngine(self.out_dir, self.mock, self.system_prompt_path)
        return self._engine

    def mode(self) -> str:
        return "model" if self.http.available() else "demo"

    def status(self) -> dict:
        m = self.mode()
        return {"mode": m, "model": self.http.name if m == "model" else self.mock.name, "built": self._engine is not None,
                "note": "" if m == "model" else "Demo mode: no model server is running, so answers are cut from the records without a language model."}

    @staticmethod
    def photo_objects(result: dict) -> list[tuple[str, str]]:
        """(museum, object number) of the photo's closest collection objects, the exact match first"""
        objs = []
        v = (result or {}).get("verdict") or {}
        if v.get("kind") == "exact" and v.get("object"):
            objs.append((v["object"].get("museum"), v["object"].get("object_number")))
            return [(m or "", n) for m, n in objs if n]            # a photo from the collection: it is that object, the look-alikes are not part of the answer
        for nb in (result or {}).get("neighbours") or []:
            objs.append((nb.get("museum"), nb.get("object_number")))
        return [(m or "", n) for m, n in objs if n]

    # ------------------------------------------------------------------ the request
    def handle(self, req: dict, analyze, lister=None, eras=None) -> dict:
        """lister(pairs, limit) -> the Viewer's own items (key, row, title, museum, object_number) for (museum, object number) pairs that have a photo"""
        if eras:
            self.eras = {e["name"]: (e["start"], e["end"]) for e in eras if e.get("name")}
        with self._lock:
            return self._handle(req, analyze, lister)

    def _list_out(self, eng, question, lister, history, mode, photo_info=None, looks=None):
        """a list question, answered from the cards without the model (listing.py, D78)"""
        asked = L.count_asked(question, default=96 if L.wants_all(question) else 24, top=96)
        if looks is not None:                                     # "objects like this photo": the photo models already ranked them
            items = looks[:asked]
            n = len(items)
            ans = (f"Here {'is' if n == 1 else 'are'} the {n} object{'s' if n != 1 else ''} in the collection whose photos look most like yours, "
                   "closest first. Looking alike is not proof of the same type or date: open one to read its record and ask about it."
                   if n else "No object in the collection looks close enough to this photo.")
            return {"answer": ans, "records": [], "guard": {"replaced": False, "claims_checked": 0, "reasons": []}, "messages": [],
                    "model": "the photo models (no language model)", "mode": mode, "photo": photo_info or {"sent": False},
                    "list": {"total": n, "items": items, "kind": "similar"}}
        ix = eng.index
        groups, fixes, museum = L.query_terms(ix, question)
        fixes = {**getattr(self, "_pre_fixes", {}), **fixes}
        st = self.stats()
        named = st.named(question)                               # a period / ruler / dynasty / site named in full: matched on that field, not as loose words
        field_docs, field_used = None, []
        for d, v in named.items():
            words = set(R.tokens(v))
            groups = [g for g in groups if not (g & words)]
            docs_v = set(st.by[d][v])
            field_docs = docs_v if field_docs is None else field_docs & docs_v
            field_used.append(v)
        if groups:
            docs, used = L.find_cards(ix, groups, museum, lambda i: (eng.store.get(ix.ids[i]) or {}).get("text", ""))
            if field_docs is not None:
                docs = [i for i in docs if i in field_docs]
        elif field_docs is not None:
            docs, used = sorted(field_docs), []
            if museum:
                docs = [i for i in docs if ix.museum[i] == museum]
        elif not museum and re.search(r"\b(total|how many|number of|count)\b", question, re.I):      # 'total objects', 'how many objects are there'
            docs, used = list(range(st.n)), ["all its objects"]
        elif museum:                                             # 'how many objects does the Cleveland museum have'
            docs, used = [i for i in range(st.n) if ix.museum[i] == museum], ["all its objects"]
        else:
            docs, used = [], []
        used = used + field_used
        rng, onv = L.date_filter(question), bool(L.ONVIEW_RX.search(question))
        if rng or onv:                                           # 'older than 2000 BCE', 'on view': filters over the cards
            if not groups and field_docs is None:
                docs = [i for i in range(st.n) if not museum or ix.museum[i] == museum]
            if rng:
                docs = st.in_years(docs, rng)
                used = used + [("before " + L.year_text(rng[1])) if rng[0] <= -99999 else ("after " + L.year_text(rng[0])) if rng[1] >= 99999
                               else f"{L.year_text(rng[0])} to {L.year_text(rng[1])}"]
            if onv:
                docs = [i for i in docs if st.onview[i]]
                used = used + ["on view"]
        order = ""
        if L.OLDEST_RX.search(question) or L.NEWEST_RX.search(question):     # 'the oldest objects': by the record's own date
            old = bool(L.OLDEST_RX.search(question))
            if not docs and not groups and field_docs is None:
                docs = [i for i in range(st.n) if not museum or ix.museum[i] == museum]
            dated = [i for i in docs if st.dates[i]]
            dated.sort(key=lambda i: st.dates[i][0] if old else -st.dates[i][1])
            docs = dated
            order = "oldest" if old else "newest"
            if not re.search(r"\b\d+\b|\b(objects|pieces|items|things)\b", question) and asked > 1:
                asked = 1 if re.search(r"\b(the )?(oldest|newest|earliest|latest) (object|piece|item|thing)\b", question, re.I) else asked
        pairs = []
        for i in docs[:4000]:
            c = eng.store.get(ix.ids[i]) or {}
            if c.get("object_number"):
                pairs.append((ix.museum[i], c["object_number"]))
        items = lister(pairs, asked) if lister and pairs else []
        if order and docs:
            d0 = st.dates[docs[0]]
            first = eng.store.get(ix.ids[docs[0]]) or {}
            t0 = next((x.get("value") for x in first.get("fields", []) if x.get("label") in ("Title (English)", "Title")), "") or first.get("object_number", "")
            order = (f" They are sorted {order} first by the date in each record: the {order} is “{t0}” ({ix.museum[docs[0]]} "
                     f"{first.get('object_number', '')}), dated {L.year_text(d0[0])} to {L.year_text(d0[1])}.")
            if not used:
                used = ["a date in the record"]
        ans = L.list_answer(len(docs), len(items), used, fixes, museum, ix, docs, asked if L.COUNT_RX.search(question) else None)
        if order and docs:
            ans = ans.replace(" Here ", order + " Here ", 1) if " Here " in ans else ans + order
        return {"answer": ans, "records": [], "guard": {"replaced": False, "claims_checked": 0, "reasons": []}, "messages": [],
                "topic": " ".join(min(g, key=len) for g in groups if not any(" " in w for w in g)) + (" " + museum if museum else ""),
                "model": "a search of all the records (no language model)", "mode": mode, "photo": photo_info or {"sent": False},
                "list": {"total": len(docs), "items": items, "kind": "search", "terms": used, "fixes": fixes, "museum": museum}}

    @staticmethod
    def _new_subject(eng, question: str, history: list) -> bool:
        """a follow-up that names something (a ruler, a god, a kind of object, a number) the records of this conversation do not hold starts a
        new search; 'when is it from?' or 'what is it made of?' stays with the records already chosen"""
        if L.THIS_RX.search(question):                           # 'is it gold?', 'where was this found?': about the same object
            return False
        if L.is_list(question) or L.stats_dimension(question):
            return True                                          # a list or a count is always a new search
        groups, _, _ = L.query_terms(eng.index, question)
        if not groups and not R.number_candidates(question):
            return False
        try:
            first = history[0]["content"]
            have = set(eng._ids_in(first))
        except Exception:
            return False
        text = R.fold(first)
        if groups and not any(any(w in text for w in g) for g in groups):
            return True                                          # none of its subject words is in the records of this conversation
        top = R.decide(eng.index, question, k=3)
        return bool(top) and not (set(top) & have)

    def stats(self):
        from pathlib import Path
        if getattr(self, "_stats", None) is None:
            self._stats = L.Stats(Path(self.out_dir) / "cards.jsonl")
        return self._stats

    def _items(self, eng, docs, lister, limit):
        ix = eng.index
        pairs = []
        for i in docs[:4000]:
            c = eng.store.get(ix.ids[i]) or {}
            if c.get("object_number"):
                pairs.append((ix.museum[i], c["object_number"]))
        return lister(pairs, limit) if lister and pairs else []

    @staticmethod
    def _plain(ans, mode, kind, items, total, how, extra=None):
        out = {"answer": ans, "records": [], "guard": {"replaced": False, "claims_checked": 0, "reasons": []}, "messages": [],
               "model": how, "mode": mode, "photo": {"sent": False}, "list": {"total": total, "items": items, "kind": kind}}
        out["list"].update(extra or {})
        return out

    def _stats_out(self, eng, question, dim, lister, history, mode):
        """'which ruler has the most objects?': counted over every card, no model (listing.Stats, D79)"""
        import re
        st, ix = self.stats(), eng.index
        museum = R.museum_mentioned(question) if dim != "museum" else None
        fewest = bool(re.search(r"\b(fewest|least|smallest|lowest)\b", question, re.I))
        named = st.named(question, skip=dim)
        within, where_extra = None, ""
        for d, v in named.items():                               # 'which ruler has the most objects in the New Kingdom'
            docs = set(st.by[d][v])
            within = docs if within is None else within & docs
            where_extra += f" of {v}" if d != "site" else f" found at {v}"
        subj = L.stats_subject_groups([g for g in L.query_terms(ix, question)[0] if not any(g & set(R.tokens(v)) for v in named.values())])
        if subj:                                                 # 'which museum has the most scarabs': counted among the scarabs only
            sdocs, sused = L.find_cards(ix, subj, None, lambda i: (eng.store.get(ix.ids[i]) or {}).get("text", ""))
            if sdocs:
                within = set(sdocs) if within is None else within & set(sdocs)
                where_extra += " among the objects matching " + " + ".join(f"“{u}”" for u in sused)
        rows, known, nvals = st.top(dim, museum, ix, 5, fewest, within)
        ans = L.stats_answer(dim, rows, known, nvals, museum, fewest, len(within) if within is not None else
                             (st.n if not museum else sum(1 for m in ix.museum if m == museum)))
        if where_extra:
            ans = ans.replace(" in the ", where_extra + " in the ", 1)
        if L.FAME_RX.search(question):                           # the records say nothing about fame: say so, and give what they do hold
            ans = "The records do not say who was the most famous, so I went by how many objects each one has in them. " + ans
        items = []
        if rows and lister:
            pairs = []
            for i in rows[0][1][:4000]:
                c = eng.store.get(ix.ids[i]) or {}
                if c.get("object_number"):
                    pairs.append((ix.museum[i], c["object_number"]))
            items = lister(pairs, 24)
        return {"answer": ans, "records": [], "guard": {"replaced": False, "claims_checked": 0, "reasons": []}, "messages": [],
                "model": "a count over all the records (no language model)", "mode": mode, "photo": {"sent": False},
                "list": {"total": len(rows[0][1]) if rows else 0, "items": items, "kind": "stats",
                         "table": [{"value": v, "count": len(d)} for v, d in rows]}}

    def _compare_out(self, eng, question, lister, mode, looks=None, photo_info=None):
        """one similar object from each museum, side by side (listing.compare_table, D80)"""
        ix = eng.index
        chosen, subject, cid_of = {}, "", {}
        if looks:                                                # a photo: the closest object of each museum among the photo's neighbours
            for o in looks:
                m = next((x for x in L.MUSEUMS if x.lower() in str(o.get("museum", "")).lower()), None)
                if m and m not in chosen:
                    chosen[m] = o
            first = looks[0]
            subject = "object like your photo"
            groups, _, _ = L.query_terms(ix, first.get("title", ""))
        else:
            groups, fixes, _ = L.query_terms(ix, question)
            subject = " ".join(min(g, key=len) for g in groups) if groups else "object"
        for m in L.MUSEUMS:                                       # the museums still missing: the best card of that museum for the same words
            if m in chosen or not groups:
                continue
            docs, _ = L.find_cards(ix, groups, m)
            words = {w for g in groups for w in g}
            def in_title(i):                                     # an object whose TITLE says the word is a better example than one that mentions it
                c = eng.store.get(ix.ids[i]) or {}
                t = R.fold(" ".join(str(x.get("value", "")) for x in c.get("fields", []) if x.get("label") in ("Title", "Title (English)", "Object name", "Type")))
                return 0 if any(w in t for w in words) else 1
            docs = sorted(docs[:300], key=in_title)
            pairs = []
            for i in docs[:300]:
                c = eng.store.get(ix.ids[i]) or {}
                if c.get("object_number"):
                    pairs.append((m, c["object_number"]))
                    cid_of[(m, str(c["object_number"]).strip().lower())] = ix.ids[i]
            got = lister(pairs, 1) if lister and pairs else []
            if got:
                chosen[m] = got[0]
            elif pairs:                                          # a record without a photo still compares
                chosen[m] = {"museum": m, "object_number": pairs[0][1], "title": "", "key": None, "row": None}
        cols = [chosen[m] for m in L.MUSEUMS if m in chosen]
        cards = []
        for o in cols:
            num = str(o.get("object_number") or "")
            cid = cid_of.get((o.get("museum"), num.strip().lower())) or \
                (R.cards_for_numbers(ix, [(o.get("museum") or "", num)]) or R.cards_for_numbers(ix, [(o.get("museum") or "", num.split(";")[0])]) or [None])[0]
            cards.append(eng.store.get(cid) if cid else {"museum": o.get("museum"), "object_number": o.get("object_number"), "fields": [], "derived": []})
        table = L.compare_table(cards)
        missing = [m for m in L.MUSEUMS if m not in chosen]
        ans = L.compare_answer(cards, table, subject, missing)
        return {"answer": ans, "records": [], "guard": {"replaced": False, "claims_checked": 0, "reasons": []}, "messages": [],
                "model": "the museums' records side by side (no language model)", "mode": mode, "photo": photo_info or {"sent": False},
                "compare": {"museums": [c.get("museum") for c in cards], "items": cols, "table": table}}

    def _era_years(self, st) -> dict:
        ey = dict(getattr(self, "eras", {}) or {})
        for v, docs in st.by.get("era", {}).items():               # without the Viewer's table: the span of the records' own dates
            if v not in ey:
                ds = sorted(st.dates[i][0] for i in docs if st.dates[i])
                de = sorted(st.dates[i][1] for i in docs if st.dates[i])
                if ds:                                           # the middle of the records' own dates: rough, used only without the era table
                    ey[v] = (ds[len(ds) // 2], de[len(de) // 2])
        return ey

    def _more_kinds(self, eng, question, lister, mode, photo):
        """timeline, 'which rulers are in ...', 'a random object', two periods / rulers / objects compared (D83); None = not one of these"""
        import random
        if photo:
            return None
        ix = eng.index
        if L.timeline_wanted(question):
            st = self.stats()
            ey = self._era_years(st)
            eras = sorted(({"name": n, "start": a, "end": b} for n, (a, b) in ey.items() if n in st.by.get("era", {})), key=lambda e: (e["start"], e["end"]))
            counts = {v: len(d) for v, d in st.by.get("era", {}).items()}
            text = L.timeline_answer(eras, counts)
            if not getattr(self, "eras", None):
                text = text.replace("The periods of the project's era table", "The periods (years: the typical dates of their records; the era table was not loaded)")
            return self._plain(text, mode, "values", [], len(eras), "the era table and the records (no language model)")
        if L.VS_RX.search(question) and not L.compare_wanted(question):
            nums = [n for n in re.findall(r"\b(?:[A-Z]{1,3}\s?)?\d[\w.\-/]*", question) if R.number_candidates(n)]
            cids = []
            for n in nums:
                c = R.cards_for_numbers(ix, [(R.museum_mentioned(question) or "", n)])
                if c and c[0] not in cids:
                    cids.append(c[0])
            if len(cids) >= 2:                                    # 'compare 26.2.167 and E 2454'
                cards = [eng.store.get(c) for c in cids[:3]]
                table = L.compare_table(cards)
                cols = []
                for c in cards:
                    got = lister([(c.get("museum"), c.get("object_number"))], 1) if lister else []
                    cols.append(got[0] if got else {"museum": c.get("museum"), "object_number": c.get("object_number"), "key": None, "row": None})
                diff = [r["field"].lower() for r in table if r["differs"] and r["field"] not in ("Title", "Object number")]
                ans = "These objects side by side, from their records." + (" They differ in " + ", ".join(diff) + "." if diff else "")
                out = self._plain(ans, mode, "none", [], 0, "the museums' records side by side (no language model)")
                out["compare"] = {"museums": [c.get("museum") for c in cards], "items": cols, "table": table}
                return out
            st = self.stats()
            for dim in ("era", "ruler", "dynasty", "site"):
                names = st.find_all(dim, question)
                if len(names) >= 2:                              # 'the difference between the Middle Kingdom and the New Kingdom'
                    names = names[:3]
                    profs = [st.profile(dim, n, None, ix) for n in names]
                    table = L.two_profiles_table(dim, names, profs, self._era_years(st))
                    diff = [r["field"].lower() for r in table if r["differs"]]
                    ans = (" and ".join(names) + " side by side, counted from the records." +
                           (" Look at: " + ", ".join(diff) + "." if diff else ""))
                    cols = []
                    for n, p in zip(names, profs):
                        it = self._items(eng, p["docs"], lister, 1)
                        cols.append({**(it[0] if it else {"key": None, "row": None}), "museum": n, "object_number": ""})
                    out = self._plain(ans, mode, "none", [], 0, "the records counted side by side (no language model)")
                    out["compare"] = {"museums": names, "items": cols, "table": table}
                    return out
        dim = L.values_dim(question)
        if dim:
            st = self.stats()
            named = st.named(question, skip=dim)
            within, label = None, ""
            for d, v in named.items():
                docs = set(st.by[d][v])
                within = docs if within is None else within & docs
                label = (label + " / " if label else "") + v
            museum = R.museum_mentioned(question)
            rows, known, nvals = st.top(dim, museum, ix, 15, False, within)
            ans = L.values_answer(dim, rows, label + (f" in the {museum}" if museum else ""), nvals)
            items = self._items(eng, rows[0][1], lister, 24) if rows else []
            out = self._plain(ans, mode, "stats", items, len(rows), "a count over all the records (no language model)")
            if rows:
                out["list"]["note"] = f"Objects of {rows[0][0]}, the first in the list. Click one to open its record."
                out["topic"] = rows[0][0]
            return out
        if L.RANDOM_RX.search(question):
            st = self.stats()
            museum = R.museum_mentioned(question)
            pool = [i for i in range(st.n) if not museum or ix.museum[i] == museum]
            subj = [g for g in L.query_terms(ix, question)[0] if not (g & ({"random", "randomly", "surprise", "something", "interesting", "pick"} | set(L.WORDS)))]
            if subj:                                             # 'ten random scarabs': picked among the scarabs
                sdocs, _u = L.find_cards(ix, subj, museum, lambda i: (eng.store.get(ix.ids[i]) or {}).get("text", ""))
                if sdocs:
                    pool = list(sdocs)
            items = self._items(eng, random.sample(pool, min(400, len(pool))), lister, 6)
            if items:
                o = items[0]
                ans = (f"Here is an object picked at random: “{o.get('title') or 'untitled'}” ({o.get('museum')} {o.get('object_number')}). "
                       "Open it and ask me about it, or ask again for another one. Five more are below.")
                return self._plain(ans, mode, "search", items, len(items), "a random pick from the records (no language model)")
        return None

    def _handle(self, req: dict, analyze, lister=None) -> dict:
        question = (req.get("question") or "").strip()
        history = req.get("history") or []
        photo = None
        if req.get("photo") and not history:                 # a photo belongs to the first turn: the records are chosen once
            try:
                photo = base64.b64decode(req["photo"], validate=False)
            except Exception:
                return {"error": "The photo could not be read."}
        eng = self.engine()
        mode = self.mode()
        eng.model = self.http if mode == "model" else self.mock
        question = L.normalize_question(L.fix_control_words(eng.index, question))
        self._pre_fixes = {}
        fx0 = L.query_terms(eng.index, question)[1]
        if fx0 and not photo:                                    # a misspelt name ('Amnhotep', 'Thebse', 'Ramess'): read as the name, so every route finds it
            st0 = self.stats()
            vocab = {w for a in L.ALIASES for w in a}
            for dim in ("era", "ruler", "dynasty", "site"):
                for v in st0.by.get(dim, {}):
                    vocab.update(R.tokens(v))
            for bad, good in fx0.items():
                if good in vocab:
                    question = re.sub(rf"\b{re.escape(bad)}\b", good, question, flags=re.I)
                    self._pre_fixes[bad] = good      # 'objcts', 'waht', 'abuot': slips in the words the question itself is built from
        if not photo:                                            # a name too far off for the edit rules ('amentohtop' for Amenhotep): the closest ruler / site / period word, or a request to write it again
            import difflib
            st1 = self.stats()
            names = {w for dim in ("ruler", "dynasty", "site", "era") for v in st1.by.get(dim, {}) for w in R.tokens(v) if len(w) >= 5 and w.isalpha()}
            for w in sorted(set(R.tokens(question))):
                if len(w) < 6 or not w.isalpha() or w in eng.index.post or w in names or w in self._pre_fixes:
                    continue
                sc = sorted(((difflib.SequenceMatcher(None, w, n, autojunk=False).ratio(), n) for n in names if n[0] == w[0] and abs(len(n) - len(w)) <= 3), reverse=True)
                if not sc or sc[0][0] < 0.6:
                    continue
                if len(sc) > 1 and sc[0][0] - sc[1][0] < 0.05:     # two names fit equally well: ask, do not guess
                    ans = f"I could not tell which name you meant by \u201c{w}\u201d: {sc[0][1].title()} or {sc[1][1].title()}? Please write the name again."
                    out = self._plain(ans, mode, "none", [], 0, "a spelling check (no language model)")
                    out["photo"] = {"sent": False}
                    return out
                question = re.sub(rf"\b{re.escape(w)}\b", sc[0][1], question, flags=re.I)
                self._pre_fixes[w] = sc[0][1]
        objects, gate_kind, closest, looks = [], None, [], []
        about = req.get("object") if not history else None      # the object the visitor is looking at (Collection, Atlas, a record): its card comes first
        if isinstance(about, dict) and about.get("object_number"):
            objects.append((str(about.get("museum") or ""), str(about["object_number"])))
        if photo:
            res = analyze(photo)
            gate = res.get("gate") or {}
            gate_kind = gate.get("kind") if gate.get("on") else None
            outside = gate.get("on") and gate.get("kind") == "outside" and not gate.get("in_collection")
            if outside and gate.get("fixed"):                    # Gemma's culture check said "not Egyptian": a fixed message, no language model, no guesses
                said = re.sub(r"[^a-z]", "", str(gate.get("answer") or "").lower())
                cul = {"greek": "Greek", "roman": "Roman", "etruscan": "Etruscan", "neareastern": "Near Eastern"}.get(said)
                ans = ("This does not look like an ancient Egyptian museum piece, so I will not guess its period, king, material or findspot."
                       + (f" The photo looks more like {cul} work." if cul else " I cannot tell what it is."))
                out = self._plain(ans, mode, "none", [], 0, "the Egyptian check (a fixed message, no language model)")
                out["photo"] = {"sent": True, "egyptian_check": "outside", "closest": [], "looks_like": []}
                return out
            if not outside:
                objects = objects + self.photo_objects(res)
                closest = [{"museum": m, "object_number": n} for m, n in objects[:3]]
                looks = []                                       # the photo's closest collection objects, with a photo each: shown as a strip
                v = res.get("verdict") or {}
                for c in ([v["object"]] if v.get("kind") == "exact" and v.get("object") else list(res.get("neighbours") or [])):
                    if c.get("artifact_key") and c.get("row") is not None and all(x["key"] != c["artifact_key"] for x in looks):
                        looks.append({"key": c["artifact_key"], "row": c["row"], "title": c.get("title") or "", "museum": c.get("museum") or "",
                                      "object_number": c.get("object_number") or ""})
                looks = looks[:48]
        open_ids = [i for i in R.cards_for_numbers(eng.index, objects[:1])] if objects and not photo else (eng._ids_in(history[0]["content"])[:1] if history else [])
        open_card = eng.store.get(open_ids[0]) if open_ids else None
        topic0 = (req.get("topic") or "").strip()
        if topic0 and not photo and L.NUMBER_ONLY_RX.search(question) and L.ruler_choices(self.stats()).get(L.base_name(topic0)):
            question = f"{topic0} {question.strip(' ?.!')}"        # 'the third' after 'which Thutmose do you mean?'
        rc = L.ruler_choice(self.stats(), question) if not photo and not (open_card and L.THIS_RX.search(question)) else None
        if rc and rc[0] == "resolved":
            question = rc[1]                                     # 'Thutmose 3', 'Ramses the second': the king, written in full
        elif rc:
            _k, base, cands = rc
            st = self.stats()
            docs = []
            for v, _n in cands:
                docs += st.by["ruler"][v]
            pretty = max(cands, key=lambda c: c[1])[0].split()[0]
            names = ", ".join(f"{v} ({n:,} object{'s' if n != 1 else ''})" for v, n in cands)
            ans = (f"There are {len(cands)} kings called {pretty} in the records: {names}. Which one do you mean? Tell me the number (for example “{cands[min(1, len(cands) - 1)][0]}”) "
                   f"and I will answer about that king. Meanwhile, the objects of all of them are below.")
            out = self._plain(ans, mode, "search", self._items(eng, sorted(set(docs)), lister, 24), len(set(docs)), "a search of all the records (no language model)",
                              {"choices": [v for v, _n in cands]})
            out["topic"] = pretty
            return out
        if open_card and not photo:
            question = L.resolve_this_period(question, open_card)
            full = L.expand_followup(question)
            if full:                                             # 'material', 'and the date?': a question about the object that is open
                question = full
        if open_card and not photo:
            key = L.field_question(question)
            if key and (L.THIS_RX.search(question) or (len(R.tokens(question)) <= 5 and not L.query_terms(eng.index, question)[0])):
                ans = L.direct_answer(open_card, key)
                if ans:                                          # 'from which period', 'how big is it': the open object, straight from its record
                    cid = open_card["card_id"]
                    sh = eng.shown_of(cid)
                    ans = f"{sh.title} ({sh.museum} {sh.object_number}): " + ans
                    out = self._plain(ans, mode, "none", [], 0, "read straight from the record (no language model)")
                    out["records"] = [sh.to_dict()]
                    first = history[0] if history else {"role": "user", "content": A.E.format_user_turn(eng.store_texts([cid]), question)}
                    out["messages"] = ([first] + history[1:] if history else [first]) + ([{"role": "user", "content": question}] if history else []) + [{"role": "assistant", "content": ans}]
                    if history:
                        out["messages"] = history + [{"role": "user", "content": question}, {"role": "assistant", "content": ans}]
                    out["followup"] = bool(history)
                    return out
        if history and self._new_subject(eng, question, history):
            history = []                                         # 'who is Cleopatra' after a question about a bowl: a new subject, so new records
        if history and not photo and L.THIS_RX.search(question):  # 'is it rare?' after an answer that used three records: the visitor means the first one
            ids0 = eng._ids_in(history[0]["content"])
            if len(ids0) > 1:
                q0 = history[0]["content"].rsplit("QUESTION\n", 1)[-1]
                history = [{"role": "user", "content": A.E.format_user_turn(eng.store_texts(ids0[:1]), q0)}] + history[1:]
        listq = L.is_list(question)
        if not listq and not photo and not open_card and L.bare_plural(question) and L.query_terms(eng.index, re.sub(r"\b(please|pls|thanks)\b", " ", question))[0]:
            listq = True                                         # 'faience bowls', 'scarabs please'
        if open_card and not photo and L.like_this_list(question, open_card) and not L.stats_subject_groups([g for g in L.query_terms(eng.index, question)[0]
                                                                                                         if not (g & {"same", "other", "more", "another", "alike", "related"})]):
            like = L.like_this_list(question, open_card)         # 'give 5 pieces like this' with an object open: objects of its kind and material
            if like:
                n = L.count_asked(question, default=12, top=48)
                for terms in (like, like[:1], like[-1:]):
                    out = self._list_out(eng, f"give me {n} " + " ".join(terms), lister, [], mode)
                    its = [x for x in out["list"]["items"] if str(x.get("object_number")) != str(open_card.get("object_number"))]
                    if its:
                        out["list"]["items"] = its[:n]
                        out["answer"] = ("Objects like the one you have open (" + " + ".join(terms) + "), from the records. " + out["answer"])
                        return out
        if listq and photo and L.wants_similar(question) or listq and photo and not L.query_terms(eng.index, question)[0]:
            info = {"sent": True, "egyptian_check": gate_kind, "closest": closest, "looks_like": []}
            return self._list_out(eng, question, lister, history, mode, info, looks)
        topic = (req.get("topic") or "").strip()
        if topic and not photo and re.search(r"\b(it|this|that|them|these|those|its|there|then)\b", question, re.I):
            q2 = re.sub(r"\b(from|of|in|during|for)\s+(it|this|that|them|these|those|there|then)\b", r"\1 " + topic, question, flags=re.I)
            if q2 == question:
                q2 = question + " " + topic
            q2 = re.sub(r"\b(it|this|that|them|these|those|there|then)\b", "", q2, flags=re.I)
            if L.is_list(q2) or L.stats_dimension(q2) or L.compare_wanted(q2):
                question = q2                                    # 'give me 5 pieces from it' after 'tell me about the New Kingdom'
                listq = True if L.is_list(q2) else listq
        hello = L.small_talk(question) if not photo else None
        if hello:
            return self._plain(hello, mode, "none", [], 0, "the guide's own help text")
        extra = self._more_kinds(eng, question, lister, mode, photo)
        if extra is not None:
            return extra
        if L.compare_wanted(question):
            about_q = question
            if not photo and not L.query_terms(eng.index, question)[0] and history:      # 'compare it across the museums': the object talked about
                c0 = eng.store.get((eng._ids_in(history[0]["content"]) or [""])[0]) or {}
                about_q = question + " " + str(c0.get("object_key") and next((x.get("value") for x in c0.get("fields", []) if x.get("label") in ("Title (English)", "Title")), "") or "")
            info = {"sent": bool(photo), "egyptian_check": gate_kind, "closest": closest, "looks_like": []} if photo else None
            return self._compare_out(eng, about_q, lister, mode, looks if photo else None, info)
        dim = L.stats_dimension(question) if not photo else None
        if dim:
            return self._stats_out(eng, question, dim, lister, history, mode)
        if listq and not photo:
            return self._list_out(eng, question, lister, history, mode)
        if not photo and not L.THIS_RX.search(question) and (L.PROFILE_RX.search(question) or len(R.tokens(question)) <= 3):
            st = self.stats()                                    # 'tell me about the New Kingdom', 'who was Amenhotep III', 'Saqqara'
            fx = L.query_terms(eng.index, question)[1]
            fixed_q = question
            for bad, good in fx.items():                         # 'the Midle Kingdom' -> 'the middle Kingdom', in place, so a two-word name still matches
                fixed_q = re.sub(rf"\b{re.escape(bad)}\b", good, fixed_q, flags=re.I)
            fixed_q += " " + " ".join(fx.values())               # with misspellings corrected
            for dim in ("era", "ruler", "dynasty", "site"):
                v = st.find_value(dim, fixed_q) or (st.find_name(dim, fixed_q) if dim == "ruler" else None)
                if v and not L.PROFILE_RX.search(question):      # 'jewelry from Tutankhamun' names a kind of object as well: a list, not the profile of the ruler
                    own = set(R.tokens(v))
                    for a in L.ALIASES:
                        if own & a:
                            own |= a
                    left = [t for t in R.tokens(fixed_q) if t not in L.NOISE and t not in own and not t.isdigit() and t != "dynasty"
                            and t not in L._ROMAN and t not in ("first", "second", "third", "fourth", "fifth", "sixth")]
                    if left:
                        v = None
                if v:
                    museum = R.museum_mentioned(question)
                    p = st.profile(dim, v, museum, eng.index)
                    ans = L.profile_answer(dim, v, p, (getattr(self, "eras", {}) or {}).get(v), museum)
                    out = self._plain(ans, mode, "profile", self._items(eng, p["docs"], lister, 96), len(p["docs"]),
                                      "a summary of the records (no language model)", {"value": v, "dim": dim})
                    out["topic"] = v
                    return out
        if not photo and not open_card and lister and L.bare_phrase(question):
            grp, _fx, mus = L.query_terms(eng.index, re.sub(r"\b(please|pls|thanks)\b", " ", question))
            if grp or mus:                                       # 'scarab', 'gold jewelry in the Met', "what's in the Louvre": the objects the words name
                return self._list_out(eng, question, lister, history, mode)
        try:
            out = eng.ask(question or "What is this?", history=history, photo_objects=objects, has_photo=bool(photo),
                          photo_images=[photo] if photo else None)
        except Exception as e:
            if mode != "model":
                raise
            try:                                               # the model server stopped or timed out: ask once more, then fall back to the record itself
                eng.model = self.http
                out = eng.ask(question or "What is this?", history=history, photo_objects=objects, has_photo=bool(photo),
                              photo_images=[photo] if photo else None)
            except Exception:
                try:
                    eng.model = self.mock
                    out = eng.ask(question or "What is this?", history=history, photo_objects=objects, has_photo=bool(photo),
                                  photo_images=[photo] if photo else None)
                except Exception:
                    return {"error": f"The model server did not answer ({type(e).__name__}). Start model_server.py again."}
                mode = "demo"                                  # said plainly on the screen: this answer is cut from the record, not written by the model
                out["note"] = "The language model did not answer, so this answer is cut straight from the record."
        out["mode"] = mode
        if mode == "demo" and out.get("model") in (None, "", "mock"):
            out["model"] = "the record itself, cut by rules (no language model)"   # a demo answer is never labelled as if a model wrote it
        if not photo and lister and not out.get("list") and L.looks_like_refusal(out.get("answer", "")) and L.query_terms(eng.index, question)[0]:
            extra = self._list_out(eng, question, lister, history, mode)   # the records chosen did not say; show what the records DO hold
            if extra["list"]["items"]:
                out["list"] = extra["list"]
                out["list"]["note"] = "Objects in the records that match your words: " + extra["answer"]
        if L.about_a_name(question) and not photo and lister and not out.get("list"):     # "who is Ahmose": the model's answer, and the objects that name him
            extra = self._list_out(eng, question, lister, history, mode)
            if extra["list"]["items"]:
                out["list"] = extra["list"]
                out["list"]["note"] = extra["answer"]
        out["photo"] = {"sent": bool(photo), "egyptian_check": gate_kind, "closest": closest, "looks_like": looks[:8]} if photo else {"sent": False}
        out["answer"] = T.tidy(out.get("answer", ""))             # shown text only: no object numbers or project wording for a visitor (the checked text stays in 'messages')
        return out
