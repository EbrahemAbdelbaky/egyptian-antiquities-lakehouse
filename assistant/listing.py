"""listing.py - questions that ask for MANY objects ("show me objects of Ahmose", "all New Kingdom pieces in the Louvre", "5 objects like this photo").

The language model answers about the few records it is handed; it cannot list a hundred objects. A list question is therefore answered here,
without the model: the words of the question are looked up in every record card (with the same spelling tolerance as the search), the cards
that hold all of them are counted, and the Viewer shows the ones with photos as a gallery. Every object listed is a real record, so a list
answer cannot invent anything. Decision D78.
"""
import re

import numpy as np

import retrieval as R

LIST_RX = re.compile(
    r"\b(give me|show me|show|list|find|search|all|every|how many|which|what|other|more|any|some|examples?|similar|look(s|ing)? like|like (this|that|it))\b", re.I)
THING_RX = re.compile(r"\b(objects?|pieces?|items?|artifacts?|artefacts?|things|works?|photos?|pictures?|images?|examples?|ones)\b", re.I)
SIMILAR_RX = re.compile(r"\b(similar|look(s|ing)? like|like (this|that|it|the photo|my photo)|resembl\w*|same kind)\b", re.I)
COUNT_RX = re.compile(r"\b(\d{1,3})\s+(?:[a-z]+\s+){0,2}(objects?|pieces?|items?|artifacts?|artefacts?|photos?|pictures?|images?|examples?|things|ones|[a-z]{3,}s)\b", re.I)
WHO_RX = re.compile(r"\b(who (is|was|were)|tell me about|about)\b.*\b(king|pharaoh|queen|ruler|god|goddess)\b|\b(who (is|was))\s+\w+", re.I)
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "twenty": 20}

# words that say "list" or carry no subject; everything else in the question is what the objects must match
NOISE = set("""
give me show list find search all every any some how many which what other more examples example similar look looks looking like this that it these those
objects object pieces piece items item artifacts artifact artefacts artefact things thing works work photos photo pictures picture images image ones one
just only simply of from by made maade maed madee mad with in at during for to the a an and or is are was were there do does did have has please can could would you your my i we our
museum museums collection collections belong belonging belongs related relating linked connected time times reign reigned ruled ruler rulers king kings
famous important notable popular greatest well known pharaoh pharaohs queen queens who tell about period periods era eras age date dated dating kind kinds type types same
met metropolitan cleveland louvre art new york paris total number numbers count amount what's whats random randomly surprise something interesting want wanted looking interested need needs pls thanks thank hello hey
compare comparing comparison compared difference differences different differ between them each both three two versus vs contrast alike
comparable similar same one oldest earliest ancient newest latest recent youngest first last found excavated discovered unearthed dated made view display displayed exhibited see galleries gallery older newer earlier later before after between than bce ce bc ad
""".split()) - {"new"}   # 'new' stays: 'New Kingdom'


WANT_RX = re.compile(r"\b(i want( to see)?|i'd like( to see)?|i would like( to see)?|looking for|let me see|can (i|you) (see|show|find))\b", re.I)
STRONG_RX = re.compile(r"\b(give me|show me|list|find me|how many|are there( any)?|is there (any|a|an)|do you have|search for|in the collections?)\b", re.I)
LEAD_RX = re.compile(r"^\s*(the\s+|all\s+|other\s+|more\s+)?(objects?|pieces?|items?|artifacts?|artefacts?|things|works)\s+(of|from|by|made|with|in|during|that|which|showing|for)\b", re.I)
PLURAL_RX = re.compile(r"\b(objects|pieces|items|artifacts|artefacts|things|works|photos|pictures|images|examples|ones)\b", re.I)
THIS_RX = re.compile(r"\b(this|that|it|its)\b", re.I)

# other spellings the cards use for the same ruler or god (each group is searched as one word)
ALIASES = [
    {"ramses", "rameses", "ramesses", "ramesse"}, {"tutankhamun", "tutankhamen", "tutankhamon", "tutankamun"},
    {"amenhotep", "amenophis", "amenhetep"}, {"thutmose", "thutmosis", "tuthmosis", "thutmosis"}, {"akhenaten", "akhenaton", "akhnaton"},
    {"khufu", "cheops"}, {"khafre", "chephren", "khafra"}, {"menkaure", "mycerinus", "menkaura"}, {"senusret", "sesostris", "senwosret"},
    {"amenemhat", "amenemhet", "ammenemes"}, {"hatshepsut", "hatchepsout"}, {"ahmose", "ahmosis", "amosis"}, {"psamtik", "psammetichus", "psametik"},
    {"cleopatra", "kleopatra"}, {"shabti", "ushabti", "shawabti", "shabtis", "ushabtis"}, {"ptolemy", "ptolemaios"}, {"nefertiti", "nofretete"}, {"osiris", "ousir"}, {"isis", "aset"}, {"horus", "hor"},
]


OLDEST_RX = re.compile(r"\b(oldest|earliest|most ancient|first)\b", re.I)
NEWEST_RX = re.compile(r"\b(newest|latest|most recent|youngest|last)\b", re.I)


def is_list(q: str) -> bool:
    """a question that asks for several objects"""
    q = q or ""
    if (OLDEST_RX.search(q) or NEWEST_RX.search(q)) and re.search(r"\b(objects?|pieces?|items?|things?|artifacts?|[a-z]{3,}s)\b", q, re.I) \
            and not THIS_RX.search(q):
        return True                                              # 'what is the oldest object', 'the 5 newest objects in the Louvre'
    if re.search(r"\bhow many\b", q, re.I) or LEAD_RX.search(q):
        return True
    if WANT_RX.search(q) and not THIS_RX.search(q) and not re.search(r"\bknow\b", q, re.I):
        return True                                              # 'I want to see statues of Ramses', 'looking for scarabs'
    if (OLDEST_RX.search(q) or NEWEST_RX.search(q)) and not THIS_RX.search(q) and (R.museum_mentioned(q) or len(q.split()) <= 4) \
            and not re.search(r"\b(who|what|when|which|is|was)\b.*\b(first|last)\b", q, re.I):
        return True                                              # 'oldest in the Met', 'newest pieces'
    if STRONG_RX.search(q) and not THIS_RX.search(q):
        return True
    if SIMILAR_RX.search(q) and THING_RX.search(q):
        return True
    if re.match(r"^\s*(?!(what|who|whom|where|when|why|how|which|is|are|was|does|do|can|tell)\b)([a-z'\-]+\s+){0,5}(objects|pieces|items|artifacts|artefacts|works)\s*(please)?\s*[?.!]*\s*$", q, re.I) \
            and not THIS_RX.search(q):
        return True                                              # 'Tutankhamun objects', 'Roman Period pieces'
    if re.match(r"^\s*(?!(this|that|was|has|does|its|his|is|ramses)\b)[a-z]{4,}s\s+(of|from|at|in|found|made|dated|during|by)\b", q, re.I) and not THIS_RX.search(q):
        return True                                              # 'scarabs of Thutmose III', 'faience bowls from Thebes'
    if re.match(r"^\s*(all|every)\b", q, re.I) or (re.search(r"\b(objects|pieces|items|artifacts|artefacts|works)\s+(in|from|of|at|found|made|dated|during|by)\b", q, re.I)
                                                      and not THIS_RX.search(q)):
        return True                                              # 'all the shabtis in the Met', 'Roman Period objects in the Louvre'
    if re.match(r"^\s*(\d{1,3}|two|three|four|five|six|seven|eight|nine|ten|twenty)\s+(\w+\s+)?\w+s\b", q, re.I):
        return True                                              # '5 statues', 'ten gold amulets'
    if ONVIEW_RX.search(q) and PLURAL_RX.search(q) and not THIS_RX.search(q):
        return True
    if date_filter(q) and not THIS_RX.search(q):               # 'objects older than 2000 BCE', 'scarabs between 1500 and 1000 BCE'
        return True
    if R.number_candidates(COUNT_RX.sub(" ", q)):              # a question about one numbered object ('5 pieces' is a count, not a number)
        return False
    return bool(LIST_RX.search(q) and PLURAL_RX.search(q) and not THIS_RX.search(q))


def wants_similar(q: str) -> bool:
    return bool(SIMILAR_RX.search(q or ""))


def count_asked(q: str, default: int = 24, top: int = 48) -> int:
    m = COUNT_RX.search(q or "")
    if m:
        return max(1, min(int(m.group(1)), top))
    for w, n in WORDS.items():
        if re.search(rf"\b{w}\s+(?:[a-z]+\s+){{0,2}}[a-z]{{3,}}s\b", q or "", re.I):
            return n
    return default


def about_a_name(q: str) -> bool:
    """'who is Ahmose', 'tell me about king Thutmose': worth a gallery of the objects that name it, next to the model's answer"""
    return bool(WHO_RX.search(q or ""))


def query_terms(ix: "R.TextIndex", q: str):
    """(groups, fixes, museum): the subject words of the question as the cards write them (misspellings corrected, other spellings of a ruler
    added: each group is a set of words, any of which counts), and a named museum. 'Dynasty 18' becomes the group {'dynasty 18'}, matched as a phrase."""
    museum = R.museum_mentioned(q)
    groups, fixes = [], {}
    dyn = re.findall(r"\bdynast(?:y|ies)\s+(\d{1,2})\b", q, re.I)
    for n in dyn:
        groups.append({f"dynasty {int(n)}"})
    for t in R.tokens(q):
        if t in NOISE or t.isdigit() or t == "dynasty":
            continue
        alias = next((a for a in ALIASES if t in a), None)
        if alias:
            g = {w for w in alias if w in ix.post}
            if g:
                groups.append(g)
                continue
        if t in ix.post or (len(t) > 3 and t.endswith("s") and t[:-1] in ix.post):
            g = {w for w in (t, t[:-1] if t.endswith("s") else t + "s") if w in ix.post}
            groups.append(g)
            continue
        close = ix.close_words(t, 1)
        if close:
            w = close[0][0]
            fixes[t] = w
            alias = next((a for a in ALIASES if w in a), None)
            groups.append({x for x in alias if x in ix.post} if alias else {w})
    out, seen = [], set()
    for g in groups:
        k = frozenset(g)
        if k not in seen:
            seen.add(k)
            out.append(g)
    return out, fixes, museum


def _docs_of(ix, group, text_of=None):
    phr = [w for w in group if " " in w]
    if phr and text_of is not None:                              # a phrase ('dynasty 18'): the cards whose text says it
        rx = re.compile(r"\bdynasty\s+" + re.escape(phr[0].split()[1]) + r"\b", re.I)
        cand = set(ix.post.get("dynasty", (np.zeros(0, dtype=int),))[0].tolist())
        return {i for i in cand if rx.search(text_of(i) or "")}
    d = set()
    for w in group:
        if w in ix.post:
            d |= set(ix.post[w][0].tolist())
    return d


def find_cards(ix: "R.TextIndex", groups: list, museum: str | None = None, text_of=None) -> tuple[list[int], list[str]]:
    """card positions holding a word of EVERY group (best first), and the groups used, as text. When no card holds all of them, the rarest
    group is dropped until some do."""
    sets = [(g, _docs_of(ix, g, text_of)) for g in groups]
    sets = [x for x in sets if x[1]]
    sets.sort(key=lambda x: len(x[1]))
    label = lambda g: " / ".join(sorted(g))
    while sets:
        docs = set.intersection(*[d for _, d in sets])
        if museum:
            docs = {i for i in docs if ix.museum[i] == museum}
        if docs:
            score = {i: 0.0 for i in docs}
            for g, _ in sets:
                for w in g:
                    if w in ix.post:
                        d, tf = ix.post[w]
                        for i, v in zip(d.tolist(), tf.tolist()):
                            if i in score:
                                score[i] += ix.idf[w] * v
            return sorted(docs, key=lambda i: (-score[i], i)), [label(g) for g, _ in sets]
        if len(sets) == 1:
            break
        sets = sets[1:]
    if museum and not groups:
        return [i for i in range(len(ix.ids)) if ix.museum[i] == museum], []
    return [], []


def counts_by_museum(ix, docs) -> str:
    c = {}
    for i in docs:
        c[ix.museum[i]] = c.get(ix.museum[i], 0) + 1
    return ", ".join(f"{m} {n:,}" for m, n in sorted(c.items(), key=lambda x: -x[1]))


def list_answer(total: int, shown: int, used: list[str], fixes: dict, museum: str | None, ix=None, docs=None, asked: int | None = None) -> str:
    what = " + ".join(f"“{t}”" for t in used) or "your question"
    where = f" in the {museum} records" if museum else " in the records of the Met, Cleveland and the Louvre"
    fix = ""
    if fixes:
        fix = " (I read " + ", ".join(f"“{a}” as “{b}”" for a, b in fixes.items()) + ")"
    if not used and not museum:
        return ("Tell me what the objects should have in common: a ruler (\u201cobjects of Ahmose\u201d), a period (\u201cNew Kingdom objects in the Louvre\u201d), "
                "a material (\u201c5 pieces made of gold\u201d) or a kind of object (\u201cscarabs\u201d). To find objects that look like one you have, attach its photo.")
    if not total:
        return (f"I found no object{where} that matches {what}{fix}. Try another spelling, a shorter question "
                f"(for example a ruler, a period or a material), or attach a photo.")
    by = f" ({counts_by_museum(ix, docs)})" if ix is not None and docs and not museum else ""
    if used in (["all its objects"], ["a date in the record"]):
        head = (f"The{where.replace(' in the', '', 1)} hold {total:,} object{'s' if total != 1 else ''}" +
                (" with a date" if used == ["a date in the record"] else "") + f"{by}.")
    else:
        head = f"I found {total:,} object{'s' if total != 1 else ''}{where} that match{'es' if total == 1 else ''} {what}{fix}{by}."
    if not shown:
        return head + " None of them has a photo in this viewer, so there is nothing to show here; ask about one by its number."
    tail = (f" Here {'is' if shown == 1 else 'are'} {shown} with photos" + (f", as you asked" if asked and shown >= asked else "") +
            ". Click one to open its record and ask about it.")
    return head + tail


# ---------------------------------------------------------------- counting questions ("which ruler has the most objects?")
STATS_RX = re.compile(r"\b(most|biggest|largest|highest|greatest|top|fewest|least|smallest|lowest|rank\w*|common|popular|frequent|distribution|"
                      r"breakdown|statistics|stats|per|each|by)\b", re.I)
DIMENSIONS = {                                                   # what the visitor says -> the card field counted
    "ruler": re.compile(r"\b(rulers?|kings?|pharaohs?|queens?|reigns?)\b", re.I),
    "era": re.compile(r"\b(periods?|eras?|ages?|times?|kingdoms?)\b", re.I),
    "dynasty": re.compile(r"\bdynast(y|ies)\b", re.I),
    "material": re.compile(r"\b(materials?|made of|made from|stones?|metals?)\b", re.I),
    "museum": re.compile(r"\bmuseums?\b", re.I),
    "site": re.compile(r"\b(sites?|places?|findspots?|found|excavat\w*|locations?|cit(y|ies))\b", re.I),
    "kind": re.compile(r"\b(kinds?|types?|categor(y|ies)|object names?)\b", re.I),
}
DIM_NAME = {"ruler": "ruler", "era": "period", "dynasty": "dynasty", "material": "material", "museum": "museum", "site": "find site", "kind": "kind of object"}


def stats_dimension(q: str):
    """the field a counting question is about, or None ('which ruler has the most pieces' -> 'ruler')"""
    q = q or ""
    if not (STATS_RX.search(q) or re.search(r"\bhow many\b.*\b(each|per|every)\b", q, re.I)):
        return None
    if not re.search(r"\b(most|biggest|largest|highest|greatest|top|fewest|least|smallest|lowest|rank\w*|common|popular|frequent|distribution|"
                     r"breakdown|statistics|stats|how many|number|count|compare)\b", q, re.I):
        return None
    found = [(m.start(), dim) for dim, rx in DIMENSIONS.items() for m in [rx.search(q)] if m]
    return min(found)[1] if found else None                     # the first one named: 'what KIND of object is most common in the New Kingdom' 


def _clean(v: str) -> str:
    v = str(v or "")
    if " -> " in v:                                              # 'Lisht North -> Lisht (Q287779), approximate match': the matched name
        v = v.split(" -> ", 1)[1]
    v = re.sub(r"\s*\((from|matched|uncertain|the museum|not matched)\b.*$", "", v)
    v = re.sub(r"\s*\(Q\d+\).*$", "", v)                         # Wikidata id and the note after it
    v = re.sub(r",\s*(named|exact|approximate|matched)\b.*$", "", v)
    v = re.sub(r"\s*\((from|matched|uncertain|the museum)[^)]*\)\s*$", "", v).strip()
    return v.strip(" ;,.")


def card_values(card: dict) -> dict:
    """dimension -> list of values of one card (a card can name two rulers)"""
    f = {x.get("label"): x.get("value") for x in card.get("fields", [])}
    d = {x.get("label"): x.get("value") for x in card.get("derived", [])}
    out = {"museum": [card.get("museum") or ""]}
    r = _clean(d.get("Ruler", ""))
    if r and not r.lower().startswith(("none", "not given", "not ")):
        out["ruler"] = [x.strip() for x in re.split(r";| and (?=[A-Z])", r) if x.strip()]
    elif f.get("Reign"):
        out["ruler"] = [re.sub(r"^(joint )?reigns? of\s+", "", _clean(f["Reign"]), flags=re.I)]
    e = _clean(d.get("Era", ""))
    if e and not e.lower().startswith(("none", "not ")):
        out["era"] = [e]
    dy = re.search(r"Dynasty\s+(\d{1,2})", str(f.get("Dynasty", "")))
    if dy:
        out["dynasty"] = [f"Dynasty {int(dy.group(1))}"]
    if f.get("Material"):
        out["material"] = [_clean(str(f["Material"]).split(",")[0].split(";")[0]).capitalize()]
    s = _clean(str(d.get("Site", "")).split(" = ")[0].split(";")[0])
    if s:
        out["site"] = [s]
    k = f.get("Type") or (str(f.get("Object name", "")).split(",")[0].split(";")[0]) or f.get("Title (English)")
    if k:
        out["kind"] = [_clean(k).capitalize()]
    return {a: [v for v in vs if v] for a, vs in out.items() if vs}


class Stats:
    """counts over every card, built once (about 10 seconds) the first time a counting question is asked"""

    def __init__(self, cards_path):
        import json
        self.by = {}                                             # dim -> value -> [card positions]
        self.vals, self.dates, self.onview = [], [], []          # per card: its values, its (from, to) years, on view or not
        self.site_xy = {}                                        # find site -> '29.85 N, 31.2333 E' where the project matched it
        self.texts = []                                          # (card, museum, title, the museum's own description) for the cards that have one
        self.n = 0
        with open(cards_path, encoding="utf-8") as f:
            for i, line in enumerate(f):
                if not line.strip():
                    continue
                self.n += 1
                c = json.loads(line)
                cv = card_values(c)
                raw_site = next((x.get("value") for x in c.get("derived", []) if x.get("label") == "Site"), "")
                if cv.get("site") and cv["site"][0] not in self.site_xy and site_place(raw_site):
                    self.site_xy[cv["site"][0]] = site_place(raw_site)
                self.vals.append(cv)
                for dim, vals in cv.items():
                    for v in vals:
                        self.by.setdefault(dim, {}).setdefault(v, []).append(i)
                fl = {x.get("label"): x.get("value") for x in c.get("fields", [])}
                txt = " ".join(str(fl.get(k) or "") for k in ("Museum description", "Did you know (museum)", "Description")).strip()
                if txt:
                    self.texts.append((i, c.get("museum") or "", str(fl.get("Title (English)") or fl.get("Title") or ""), txt))
                self.dates.append(parse_date(fl.get("Date (English)") or fl.get("Date") or ""))
                where = str(fl.get("On view") or fl.get("Current location") or fl.get("Location (museum data)") or fl.get("Location (English)") or "")
                self.onview.append(bool(where) and not where.lower().startswith(("not ", "non expos")))

    def in_years(self, docs, rng):
        lo, hi = rng
        return [i for i in docs if self.dates[i] and self.dates[i][0] <= hi and self.dates[i][1] >= lo and
                (self.dates[i][1] <= hi if hi < 99999 else True) and (self.dates[i][0] >= lo if lo > -99999 else True)]

    def find_name(self, dim: str, q: str):
        """a ruler named without his number ('Ahmose' -> 'Ahmose I', the one with the most objects); words of the question, other spellings counted"""
        qt = set(R.tokens(q))
        for a in ALIASES:
            if qt & a:
                qt |= a
        best = None
        for v, docs in self.by.get(dim, {}).items():
            vt = R.tokens(v)
            if vt and vt[0] in qt and len(vt[0]) >= 4 and (best is None or len(docs) > len(self.by[dim][best])):
                best = v
        return best

    def find_all(self, dim: str, q: str) -> list:
        """every value of `dim` the question names, in the order written ('Middle Kingdom and New Kingdom')"""
        fq = " " + re.sub(r"[^a-z0-9 ]+", " ", R.fold(q)) + " "
        hits = []
        for v in self.by.get(dim, {}):
            fv = re.sub(r"[^a-z0-9 ]+", " ", R.fold(v)).strip()
            k = fq.find(f" {fv} ")
            if len(fv) >= 4 and k >= 0:
                hits.append((k, -len(fv), v))
        hits.sort()
        out = []
        for k, _, v in hits:                                     # drop a value inside a longer one found at the same place
            if not any(k >= k2 and k < k2 + len(R.fold(v2)) and v != v2 and R.fold(v) in R.fold(v2) for k2, _, v2 in hits):
                out.append(v)
        return out

    def find_value(self, dim: str, q: str):
        """the value of `dim` the question names ('the New Kingdom' -> 'New Kingdom', 'Amenhotep III'), longest first; None if none"""
        fq = " " + re.sub(r"[^a-z0-9 ]+", " ", R.fold(q)) + " "
        best = None
        for v, docs in self.by.get(dim, {}).items():
            fv = re.sub(r"[^a-z0-9 ]+", " ", R.fold(v)).strip()
            if len(fv) >= 4 and f" {fv} " in fq and (best is None or len(fv) > len(best[1]) or (len(fv) == len(best[1]) and len(docs) > len(self.by[dim][best[0]]))):
                best = (v, fv)
        return best[0] if best else None

    def said_about(self, name: str, n: int = 2) -> list[tuple[str, str, str]]:
        """sentences of the museums' own descriptions that name `name` (a ruler, a site, a period): (sentence, museum, title of the object)"""
        key = R.tokens(name)[:1]
        if not key:
            return []
        rx = re.compile(r"\b" + re.escape(key[0]) + r"\w*", re.I)
        out, seen = [], set()
        for i, mus, title, txt in self.texts:
            if not rx.search(R.fold(txt)):
                continue
            for sent in re.split(r"(?<=[.!?])\s+", txt):
                if rx.search(R.fold(sent)) and 40 <= len(sent) <= 320 and sent not in seen:
                    out.append((sent.strip(), mus, title))
                    seen.add(sent)
                    break
            if len(out) >= n:
                break
        return out

    def profile(self, dim: str, value: str, museum=None, ix=None) -> dict:
        docs = self.by.get(dim, {}).get(value, [])
        if dim == "ruler":                                        # 'Hatshepsut' also counts 'Hatshepsut and Thutmose III'
            rx = re.compile(r"\b" + re.escape(value) + r"\b(?!\s+I)", re.I)
            more = set(docs)
            for v, d in self.by.get("ruler", {}).items():
                if v != value and rx.search(v):
                    more |= set(d)
            docs = sorted(more)
        if dim == "site" and ix is not None:                     # a site is also written in the museums' own place fields ('Thebes')
            toks = [t for t in R.tokens(value) if t in ix.post]
            if toks:
                extra = set.intersection(*[set(ix.post[t][0].tolist()) for t in toks])
                docs = sorted(set(docs) | extra)
        if museum and ix is not None:
            docs = [i for i in docs if ix.museum[i] == museum]
        tab = {}
        for i in docs:
            for d, vs in self.vals[i].items():
                if d == dim:
                    continue
                for v in vs:
                    tab.setdefault(d, {}).setdefault(v, 0)
                    tab[d][v] += 1
        ys = [self.dates[i] for i in docs if self.dates[i]]
        span = None
        if ys:                                                    # 5th to 95th percentile: a modern copy or a typo does not stretch the span
            a = sorted(x for x, _ in ys)
            b = sorted(y for _, y in ys)
            span = (a[int(0.05 * (len(a) - 1))], b[int(0.95 * (len(b) - 1))])
        top = {d: sorted(c.items(), key=lambda x: -x[1])[:5] for d, c in tab.items()}
        return {"docs": docs, "top": top, "span": span, "on_view": sum(1 for i in docs if self.onview[i]),
                "said": self.said_about(value) if dim in ("ruler", "site", "era") else [], "xy": self.site_xy.get(value, "") if dim == "site" else ""}

    def named(self, q: str, skip: str = ""):
        """{dim: value} for every period / ruler / dynasty / site the question names (not `skip`)"""
        out = {}
        for d in ("era", "ruler", "dynasty"):                     # a site stays a word: the museums write places in their own fields too
            if d != skip:
                v = self.find_value(d, q)
                if v:
                    out[d] = v
        return out

    def top(self, dim: str, museum: str | None = None, ix=None, n: int = 5, fewest: bool = False, within=None):
        rows = []
        for v, docs in self.by.get(dim, {}).items():
            if museum and ix is not None:
                docs = [i for i in docs if ix.museum[i] == museum]
            if within is not None:
                docs = [i for i in docs if i in within]
            if docs:
                rows.append((v, docs))
        rows.sort(key=lambda x: (len(x[1]), x[0]) if fewest else (-len(x[1]), x[0]))
        return rows[:n], sum(len(d) for _, d in rows), len(rows)


def stats_answer(dim: str, rows, known: int, n_values: int, museum: str | None, fewest: bool, n_cards: int) -> str:
    name = DIM_NAME[dim]
    where = f" in the {museum} records" if museum else " in the records of the Met, Cleveland and the Louvre"
    if not rows:
        return f"No record{where} gives a {name}, so I cannot count them."
    lead, cnt = rows[0][0], len(rows[0][1])
    word = "fewest" if fewest else "most"
    rest = "; ".join(f"{v} ({len(d):,})" for v, d in rows[1:])
    note = (f" Counted over the {known:,} records that give a {name} ({n_values:,} different values); " +
            (f"the other {n_cards - known:,} records name none." if n_cards - known > 0 and dim != "museum" else "")).rstrip("; ")
    head = f"The {name} with the {word} objects{where} is {lead}: {cnt:,} object{'s' if cnt != 1 else ''}."
    return head + (f" Next: {rest}." if rest else "") + note + " The objects of the first one are shown below; click one to open its record."


# ---------------------------------------------------------------- "a similar object in each of the three museums, and how they differ"
MUSEUMS = ("Met", "Cleveland", "Louvre")
COMPARE_RX = re.compile(r"\b((3|three|all three|all the|each|every|the different|different|other) museums?|each museum|every museum|in all museums|across (the )?museums)\b", re.I)
DIFF_RX = re.compile(r"\b(differen\w*|compare|comparison|versus|vs\.?|contrast|alike|similar|same)\b", re.I)
ALL_RX = re.compile(r"\b(all|every|everything|whole|entire)\b", re.I)


def compare_wanted(q: str) -> bool:
    q = q or ""
    two = sum(1 for rx in R.MUSEUM_WORDS.values() if rx.search(q)) >= 2
    return bool(COMPARE_RX.search(q) or (two and DIFF_RX.search(q) and not re.search(r"\bhow many\b", q, re.I)))   # 'compare Met and Louvre scarabs'


def wants_all(q: str) -> bool:
    return bool(ALL_RX.search(q or ""))


ROWS = (("Title", ("Title (English)", "Title")), ("Object number", ("Object number", "Inventory number", "Accession number")),
        ("Date", ("Date (English)", "Date")), ("Period", ("@Era",)), ("Material", ("Material",)), ("Size", ("Dimensions",)),
        ("Found at", ("Findspot", "@Site", "Place (the museum's wording: \"From\")", "Place (museum)")), ("Ruler", ("@Ruler", "Reign")),
        ("On view", ("Location (English)", "On view")))


def compare_table(cards: list[dict]) -> list[dict]:
    """one row per field: {'field', 'values': [one per card], 'differs'}; a value a record does not give is ''"""
    out = []
    for name, labels in ROWS:
        vals = []
        for c in cards:
            f = {x.get("label"): x.get("value") for x in c.get("fields", [])}
            d = {x.get("label"): x.get("value") for x in c.get("derived", [])}
            v = ""
            for lab in labels:
                v = d.get(lab[1:], "") if lab.startswith("@") else f.get(lab, "")
                v = _clean(v) if lab.startswith("@") else str(v or "").strip()
                if v and not v.lower().startswith(("none", "not given")):
                    break
                v = ""
            if name == "Object number" and not v:
                v = c.get("object_number") or ""
            vals.append(v)
        norm = {re.sub(r"\W+", " ", v.lower()).strip() for v in vals if v}
        out.append({"field": name, "values": vals, "differs": len(norm) > 1})
    return out


def compare_answer(cards: list[dict], table: list[dict], subject: str, missing: list[str]) -> str:
    if not cards:
        return f"I could not find {subject or 'such an object'} in the records of the three museums."
    names = [c.get("museum") for c in cards]
    head = (f"Here is one {subject} from each of {', '.join(names[:-1])} and {names[-1]}" if len(cards) > 1 else f"Only the {names[0]} has {subject}") + \
           " (similar objects, not the same one), side by side from their records."
    diff = [r["field"].lower() for r in table if r["differs"] and r["field"] not in ("Title", "Object number")]
    same = [r["field"].lower() for r in table if not r["differs"] and sum(1 for v in r["values"] if v) >= 2 and r["field"] not in ("Title", "Object number")]
    parts = [head]
    if len(cards) > 1:
        if diff:
            parts.append("They differ in " + ", ".join(diff) + ".")
        if same:
            parts.append("They agree on " + ", ".join(same) + ".")
        parts.append("An empty cell means that museum's record does not give it.")
    if missing:
        parts.append("No similar object found in: " + ", ".join(missing) + ".")
    return " ".join(parts)


# ---------------------------------------------------------------- dates, 'on view', small talk, and objects shown next to a 'not in the records' answer
_ERA = r"(BCE|B\.\s?C\.?|BC|CE|A\.\s?D\.?|AD)"
DATE_SIDE = re.compile(r"(\d{1,4})\s*" + _ERA + "?", re.I)


def parse_date(text: str):
    """'ca. 1850–1700 B.C.' -> (-1850, -1700); '30 BCE–395 CE' -> (-30, 395); '' -> None. Years only; BCE is negative."""
    t = str(text or "")
    t = re.sub(r"\(.*?\)", "", t)
    parts = re.split(r"\s*[–—-]\s*|\s+to\s+", t, maxsplit=1)
    sides = []
    for p in parts:
        m = DATE_SIDE.search(p)
        if m:
            sides.append([int(m.group(1)), (m.group(2) or "").upper().replace(" ", "").replace(".", "")])
    if not sides:
        return None
    eras = [e for _, e in sides if e]
    for s in sides:
        if not s[1]:
            s[1] = eras[-1] if eras else "BCE"
    ys = [(-y if e in ("BCE", "BC") else y) for y, e in sides]
    return (min(ys), max(ys))


WHEN_RX = re.compile(r"\b(before|older than|earlier than|prior to|after|later than|newer than|younger than|since|from|between|dated|around|circa|about|in)\s+(?:the\s+year\s+)?(\d{1,4})\s*" + _ERA + r"?"
                     r"(?:\s*(?:and|to|–|-)\s*(\d{1,4})\s*" + _ERA + r"?)?", re.I)


def date_filter(q: str):
    """(lo, hi) in signed years asked by the question, or None: 'older than 2000 BCE' -> (-99999, -2000); 'between 1500 and 1000 BCE' -> (-1500, -1000)"""
    m = WHEN_RX.search(q or "")
    if not m:
        return None
    if re.match(r"\.\d", q[m.end(2):m.end(2) + 2]):                           # '1991.237.7' is an object number, not the year 1991
        return None
    word, y1, e1, y2, e2 = m.group(1).lower(), int(m.group(2)), (m.group(3) or ""), m.group(4), (m.group(5) or "")
    era1 = (e1 or e2 or ("BCE" if re.search(r"\bB\.?C", q, re.I) else "CE" if re.search(r"\b(CE|AD|A\.D)\b", q) else "BCE")).upper().replace(".", "")
    s1 = -y1 if era1 in ("BCE", "BC") else y1
    if word == "between" and y2:
        era2 = (e2 or e1 or era1).upper().replace(".", "")
        s2 = -int(y2) if era2 in ("BCE", "BC") else int(y2)
        return (min(s1, s2), max(s1, s2))
    if word in ("from", "dated", "around", "circa", "about", "in") and not y2:
        if y1 < 100 and not (e1 or e2):                          # 'in 3 museums' is not a year
            return None
        return (s1 - 100, s1 + 100)                              # 'objects from 1500 BC': dated within a century of it
    if word in ("before", "older than", "earlier than", "prior to"):
        return (-99999, s1)
    if word in ("after", "later than", "newer than", "younger than", "since"):
        return (s1, 99999)
    return None


ONVIEW_RX = re.compile(r"\b(on view|on display|displayed|exhibited|can i see|in the galler(y|ies))\b", re.I)
SMALL = [
    (re.compile(r"^\s*(hi|hello|hey|yo|good (morning|afternoon|evening|night)|salam|marhaba|how are you|how'?s it going)( there| everyone| guide| all| friend)?\b[\s!.?]*$", re.I),
     "Hello! Ask me about any Egyptian object of the Met, the Cleveland Museum of Art or the Louvre: send a photo, an object number or your own words."),
    (re.compile(r"^\s*(thanks?|thx|ty|many thanks|thank you( so much| very much)?|great|ok(ay)?|nice|cool|perfect|awesome|bye|goodbye)\b[\s!.?]*$", re.I),
     "You're welcome. Ask me anything else about the objects."),
    (re.compile(r"\b(who are you|what (can|do) you (do|answer)|what are you|help|how do (i|you) use)\b", re.I),
     "I am a museum guide for the Egyptian collections of the Met, the Cleveland Museum of Art and the Louvre. I answer only from their records. "
     "You can ask: about one object (send a photo or its number: what is it, when, what is it made of, where was it found, which museum, is it on view); "
     "for lists (all objects of Ahmose, New Kingdom objects in the Louvre, 5 pieces made of gold, objects older than 2000 BCE, objects on view in the Met); "
     "for counts (which ruler or period has the most objects); for comparisons (a scarab from each of the three museums and how they differ; "
     "the Middle Kingdom versus the New Kingdom; two objects by number); the timeline of the periods; which rulers or materials belong to a period; "
     "where a site is; a random object; or objects that look like your photo."),
]


def small_talk(q: str):
    for rx, text in SMALL:
        if rx.search(q or ""):
            return text
    return None


REFUSAL_RX = re.compile(r"\b(do(es)? not (have|contain|mention|include|say)|no (record|information)|not in the records|can(no|')t (find|tell)|"
                        r"outside what|unable to)\b", re.I)


def looks_like_refusal(answer: str) -> bool:
    return bool(REFUSAL_RX.search(answer or ""))


def year_text(y: int) -> str:
    return f"{-y} BCE" if y < 0 else f"{y} CE"


PROFILE_RX = re.compile(r"\b(tell me about|talk about|speak about|what about|what (is|was|were)|who (is|was|were)|when (is|was|were)|explain|describe|"
                        r"overview|summary|history of|information|info|about)\b", re.I)


def profile_answer(dim: str, value: str, p: dict, era_years=None, museum=None) -> str:
    """a short summary of a period / ruler / dynasty / site, one fact per line, counted from the records"""
    n = len(p["docs"])
    where = f" in the {museum} records" if museum else " in the records of the Met, Cleveland and the Louvre"
    t = p["top"]
    first = lambda d: t[d][0][0] if t.get(d) else ""
    lines = []
    if dim == "ruler":
        dyn, era = first("dynasty"), first("era")
        lines.append(f"About {value}: the records place this ruler" + (f" in {dyn}" if dyn else "") + (f", in the {era}" if era else "") + ".")
        if p["span"]:
            lines.append(f"Most of these objects are dated between {year_text(p['span'][0])} and {year_text(p['span'][1])}.")
    elif dim == "era":
        lines.append(f"The {value}" + (f" runs from {year_text(era_years[0])} to {year_text(era_years[1])} in the project's era table" if era_years else "") +
                     f"; {n:,} objects{where} belong to it.")
    elif dim == "dynasty":
        lines.append(f"{value}: {n:,} objects{where}" + (f", in the {first('era')}" if first("era") else "") + ".")
        if p["span"]:
            lines.append(f"Most are dated between {year_text(p['span'][0])} and {year_text(p['span'][1])}.")
    else:
        lines.append(f"{value} is the find site of {n:,} objects{where}." + (f" It lies at {p['xy']} (the project's matching of the museums' place names)." if p.get("xy") else ""))
        if p["span"]:
            lines.append(f"Most are dated between {year_text(p['span'][0])} and {year_text(p['span'][1])}.")
    for sent, mus, title in p.get("said", []):
        who = {"Met": "The Met", "Cleveland": "The Cleveland Museum of Art", "Louvre": "The Louvre"}.get(mus, mus)
        lines.append(f"{who} writes (in its record of “{title}”): “{sent}”")
    if dim == "ruler":
        lines.append(f"Objects of this reign: {n:,}{where.replace(' in the records of', ' in')}.")
    if p["on_view"]:
        lines.append(f"On view now: {p['on_view']:,} of them.")

    def few(d, label):
        if t.get(d):
            lines.append(f"{label}: " + ", ".join(f"{v} ({c:,})" for v, c in t[d][:4]) + ".")
    if not museum:
        few("museum", "By museum")
    if dim in ("site", "dynasty"):
        few("era", "Periods")
    if dim in ("era", "site"):
        few("ruler", "Rulers named most often")
    if dim == "era":
        few("dynasty", "Dynasties")
    few("kind", "Most common kinds of object")
    few("material", "Materials")
    if dim != "site":
        few("site", "Found mostly at")
    lines.append("Counted from the museums' records only. The objects are below: click one to open its record and ask about it.")
    return "\n".join(lines)


# ---------------------------------------------------------------- more kinds of question (D83)
TIMELINE_RX = re.compile(r"\b(timeline|chronolog\w*|(list|all|order of|sequence of) (the )?(periods|eras)|what (are|were) the (periods|eras)|"
                         r"periods? (in order|of (ancient )?egypt)|history of (ancient )?egypt)\b", re.I)
VALUES_RX = re.compile(r"\b(which|what|list|name|give me|show me)\b.*\b(rulers|kings|pharaohs|dynasties|sites|places|materials|kinds|types)\b", re.I)
RANDOM_RX = re.compile(r"\b(random|surprise me|any object|pick (one|an object)|something interesting|show me something)\b", re.I)
VS_RX = re.compile(r"\b(?:difference|differences|compare|comparison|versus|vs\.?)\b", re.I)
VALUE_DIM = {"rulers": "ruler", "kings": "ruler", "pharaohs": "ruler", "dynasties": "dynasty", "sites": "site", "places": "site",
             "materials": "material", "kinds": "kind", "types": "kind"}


def timeline_wanted(q: str) -> bool:
    return bool(TIMELINE_RX.search(q or ""))


def values_dim(q: str):
    """'which rulers are in the New Kingdom' -> 'ruler'; None when the question asks for the MOST (that is a count)"""
    m = VALUES_RX.search(q or "")
    if not m or stats_dimension(q):
        return None
    return VALUE_DIM.get(m.group(2).lower())


def site_place(site_value_text: str) -> str:
    """'Saqqara = Saqqara (Q192134), exact match; 29.85 N, 31.2333 E' -> '29.85 N, 31.2333 E'"""
    m = re.search(r"(\d+(?:\.\d+)?\s*[NS],\s*\d+(?:\.\d+)?\s*[EW])", str(site_value_text or ""))
    return m.group(1) if m else ""


def timeline_answer(eras: list, counts: dict) -> str:
    lines = ["The periods of the project's era table, oldest first, with the number of objects in the records of the three museums:"]
    for e in eras:
        lines.append(f"{e['name']}: {year_text(e['start'])} to {year_text(e['end'])} — {counts.get(e['name'], 0):,} objects")
    lines.append("Ask about any of them (for example: tell me about the Middle Kingdom), or for its objects.")
    return "\n".join(lines)


def values_answer(dim: str, rows: list, within: str, total_values: int) -> str:
    name = {"ruler": "rulers", "dynasty": "dynasties", "site": "find sites", "material": "materials", "kind": "kinds of object"}[dim]
    head = f"The {name} named in the records" + (f" of the {within}" if within else "") + f" ({total_values:,} in all), by number of objects:"
    return "\n".join([head] + [f"{v} — {len(d):,}" for v, d in rows] + ["Ask about any of them, or for its objects."])


def two_profiles_table(dim: str, names: list, profs: list, years: dict) -> list:
    """side by side: two periods / rulers / sites"""
    rows = []
    def row(field, vals):
        norm = {str(v).lower() for v in vals if v}
        rows.append({"field": field, "values": [str(v) for v in vals], "differs": len(norm) > 1})
    if dim == "era":
        row("Years", [f"{year_text(years[n][0])} to {year_text(years[n][1])}" if n in years else "" for n in names])
    else:
        row("Dated mostly", [f"{year_text(p['span'][0])} to {year_text(p['span'][1])}" if p["span"] else "" for p in profs])
    row("Objects", [f"{len(p['docs']):,}" for p in profs])
    row("On view", [f"{p['on_view']:,}" for p in profs])
    for d, label in (("museum", "Museum with most"), ("ruler", "Ruler named most"), ("dynasty", "Dynasty"), ("kind", "Most common kind"),
                     ("material", "Most common material"), ("site", "Found mostly at")):
        if d != dim:
            row(label, [(f"{p['top'][d][0][0]} ({p['top'][d][0][1]:,})" if p["top"].get(d) else "") for p in profs])
    return rows


# ---------------------------------------------------------------- questions asked while an object is open ("like this", "material", "date?")
FIELD_FOLLOWUPS = [                                              # a bare word or short phrase about the open object -> a full question
    (r"materials?|made (of|from|out of)|what is it made of", "What is this object made of?"),
    (r"dates?|when|age|how old|period|era", "When is this object dated?"),
    (r"museums?|where (is it|now)|location|on view|collection", "Which museum holds this object, and is it on view?"),
    (r"sites?|findspots?|found|provenance|provenience|where (was it )?found|excavat\w*|origin", "Where was this object found?"),
    (r"rulers?|kings?|pharaohs?|reign|dynasty", "Which ruler or dynasty is this object linked to?"),
    (r"sizes?|dimensions?|measurements?|how (big|large|tall|long)|height|width|length", "What are the dimensions of this object?"),
    (r"titles?|names?|what is (it|this)|what('s| is) this object|kinds?|types?", "What is this object?"),
    (r"inscriptions?|texts?|hieroglyph\w*|writing", "Does this object carry an inscription?"),
    (r"descriptions?|describe( it)?|details?|tell me more|more( info\w*)?", "Describe this object from its record."),
    (r"numbers?|accession|object number|id", "What is the object number of this object?"),
]


def expand_followup(q: str):
    """'material', 'and the date?', 'where found' asked with an object open: the full question about that object, or None"""
    t = re.sub(r"[^a-z' ]+", " ", (q or "").lower()).strip()
    t = re.sub(r"^(and|so|ok|okay|then|what about|how about|what|the|its|it's|his|her|please|tell me|give me|show me|about|any|some)\s+", "", t)
    t = re.sub(r"^(and|so|ok|okay|then|what about|how about|the|its|it's|please)\s+", "", t).strip()
    if not t or len(t.split()) > 4:
        return None
    for rx, full in FIELD_FOLLOWUPS:
        if re.fullmatch(rf"(the )?({rx})( of (it|this|that)( object| piece)?)?", t):
            return full
    return None


def like_this_list(q: str, card: dict | None):
    """a question about OTHER objects while one is open ('give 5 pieces like this', 'other pieces from the same museum', 'objects from the same period'):
    the words that find them, taken from the open object's own card; None when the question names its own subject or is not about other objects"""
    q = q or ""
    if not card or not re.search(r"\b(similar|like (this|it|that)|resembl\w*|same|alike|related|(more|other|another)\s+(objects?|pieces?|items?|things|ones|like|from|of|artifacts?|works?|examples?))\b", q, re.I):
        return None
    cv = card_values(card)
    ask = [d for d, rx in (("era", r"\b(period|era|age|time|kingdom)\b"), ("material", r"\b(material|made)\b"), ("museum", r"\bmuseum\b|\bcollection\b"),
                           ("ruler", r"\b(ruler|king|pharaoh|reign)\b"), ("site", r"\b(site|place|findspot|found)\b"), ("dynasty", r"\bdynasty\b"),
                           ("kind", r"\b(kind|type|sort)\b")) if re.search(rx, q, re.I)]
    if not ask:
        ask = ["kind", "material"]
    terms = []
    for d in ask:
        v = (cv.get(d) or [""])[0]
        if d == "kind":
            v = re.split(r"[,;]", v)[0].strip()
        if v and v not in terms:
            terms.append(v)
    return terms or None


# ---------------------------------------------------------------- slips in the words of the question itself ("objcts", "waht", "abuot")
CONTROL_WORDS = ("objects object pieces piece items artifacts artefacts show give list find search which what where when who whom why how tell about made "
                 "material materials period periods museum museums dynasty dynasties kingdom kingdoms similar between found difference differences compare comparison "
                 "display displayed gallery describe statues statue amulets amulet bowls vases jewellery jewelry there these those please three each every "
                 "oldest newest earliest latest older newer before after dated around circa than fewest least most biggest largest highest greatest smallest lowest "
                 "common popular frequent distribution statistics ruler rulers site sites timeline timelines random surprise something interesting museum louvre cleveland "
                 "metropolitan hello thanks thank good morning afternoon evening night goodbye great perfect awesome okay total number count many much both "
                 "photo photos picture pictures image images made make look looks looking like same other another more material famous important notable popular known").split()
_PROTECT = {"famous", "important", "notable", "popular", "known", "fewest", "least", "most", "largest", "biggest", "highest", "lowest", "smallest", "greatest", "common", "fewer", "other", "older", "newer",
            "oldest", "newest", "earliest", "latest", "there", "these", "those", "whose", "shows", "gives", "lists"}
_QWORDS = {"what", "who", "whom", "where", "when", "why", "how", "which", "is", "are", "was", "were", "does", "did", "can", "could", "tell", "describe", "compare"}


def fix_control_words(ix, q: str) -> str:
    """a word the cards never use that is one slip (a swap, a missing or extra letter) away from a word the question grammar needs is read as that word"""
    from retrieval import TextIndex

    def fix(m):
        w = m.group(0)
        lw = w.lower()
        if len(lw) < 4 or lw in CONTROL_WORDS or lw in _PROTECT or lw in ix.post:
            return w
        name_like = w[0].isupper() and (m.start() > 0 or len(re.findall(r"[A-Za-z]+", q)) <= 2) and not w.isupper()   # 'Thebse', 'Lihst': a capital inside the sentence is a name
        best = []
        for c in CONTROL_WORDS:
            if not (len(c) >= 5 or len(c) == len(lw)):
                continue
            cap = 2 if len(lw) >= 7 else 1
            d = TextIndex._dl(lw, c, cap) if abs(len(c) - len(lw)) <= cap else cap + 1
            if d <= cap and not (name_like and c not in ("louvre", "cleveland", "metropolitan", "period", "periods", "kingdom", "kingdoms", "dynasty", "dynasties", "museum", "museums")):
                best.append((d, c[0] != lw[0], c[-1] != lw[-1], c))
        return min(best)[3] if best else w
    return re.sub(r"[A-Za-z]+", fix, q or "")


def bare_plural(q: str) -> bool:
    """'faience bowls', 'scarabs please': a plain kind-of-object phrase (two words or more, or a word plus 'please') is a request for those objects"""
    t = re.sub(r"[^a-z' ]+", " ", (q or "").lower()).strip()
    polite = bool(re.search(r"\b(please|pls|thanks)$", t))
    t = re.sub(r"\b(please|pls|thanks)$", "", t).strip()
    w = t.split()
    if not w or len(w) > 4 or (len(w) < 2 and not polite) or w[0] in _QWORDS or " of " in f" {t} " or THIS_RX.search(t):
        return False
    return len(w[-1]) >= 4 and w[-1].endswith("s") and not w[-1].endswith(("ss", "us", "is"))


STATS_WORDS = set("most biggest largest highest greatest top fewest least smallest lowest common popular frequent distribution breakdown statistics stats "
                  "rank ranking ranked count counts number per each by".split())


def stats_subject_groups(groups: list) -> list:
    """the subject words of a counting question ('which museum has the most SCARABS'): the groups that are not the counting words or the field counted"""
    return [g for g in groups if not any(w in STATS_WORDS or any(rx.search(w) for rx in DIMENSIONS.values()) for w in g)]


_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12, "xiii": 13, "xiv": 14, "xv": 15, "xvi": 16,
          "xvii": 17, "xviii": 18, "xix": 19, "xx": 20, "xxi": 21, "xxii": 22, "xxiii": 23, "xxiv": 24, "xxv": 25, "xxvi": 26, "xxvii": 27, "xxviii": 28, "xxix": 29,
          "xxx": 30, "xxxi": 31}


def normalize_question(q: str) -> str:
    """'18th dynasty', 'XVIII dynasty' -> 'dynasty 18'; stray spaces removed"""
    q = re.sub(r"\s+", " ", q or "").strip()
    q = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\s+dynasty\b", r"dynasty \1", q, flags=re.I)
    q = re.sub(r"\b(?:the\s+)?([ivx]{1,6})\s+dynasty\b", lambda m: f"dynasty {_ROMAN[m.group(1).lower()]}" if m.group(1).lower() in _ROMAN else m.group(0), q, flags=re.I)
    return q


def bare_phrase(q: str) -> bool:
    """a plain noun phrase with no question in it ('scarab', 'gold jewelry in the Met please'): the visitor names a kind of object, so show those objects"""
    t = re.sub(r"[^a-z' ]+", " ", (q or "").lower()).strip()
    t = re.sub(r"\b(please|pls|thanks)\b", " ", t).strip()
    w = t.split()
    if not w or len(w) > 9 or w[0] in _QWORDS or THIS_RX.search(t) or R.number_candidates(q or ""):
        return False
    return not any(x in {"is", "are", "was", "were", "do", "does", "did", "have", "has", "can", "could", "would", "will", "tell", "show", "give", "about"} for x in w)


# ---------------------------------------------------------------- several kings with one name ("Thutmose": the first, second, third or fourth?)
_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12,
        "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5, "6th": 6, "7th": 7, "8th": 8, "9th": 9, "10th": 10, "11th": 11, "12th": 12}
NUMBER_ONLY_RX = re.compile(r"^\s*(?:the\s+)?([ivx]{1,5}|\d{1,2}(?:st|nd|rd|th)?|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth)"
                            r"(?:\s+one)?\s*[?.!]*\s*$", re.I)


def numeral_of(word: str):
    w = (word or "").lower().strip(".,;:?!")
    if w in _ORD:
        return _ORD[w]
    if w in _ROMAN:
        return _ROMAN[w]
    return int(w) if w.isdigit() and 1 <= int(w) <= 31 else None


def ruler_choices(st) -> dict:
    """base name -> {number: (value, objects)} for the kings the records give with a number ('Thutmose III' -> thutmose: {3: ...}); one-king names are left out"""
    c = getattr(st, "_ruler_choices", None)
    if c is None:
        c = {}
        for v, docs in st.by.get("ruler", {}).items():
            m = re.match(r"^([A-Za-z]+)\s+([IVX]{1,5})\b(?!\s*(?:–|-|to\b|and\b))", v)
            if m and "–" not in v and " to " not in v and " and " not in v and m.group(2).lower() in _ROMAN:
                base = m.group(1).lower()
                for a in ALIASES:
                    if base in a:
                        base = min(a)                            # one key for 'Ramses' / 'Rameses' / 'Ramesses'
                        break
                num = _ROMAN[m.group(2).lower()]
                if num not in c.setdefault(base, {}) or c[base][num][1] < len(docs):      # 'Senwosret I' and 'Senusret I' are one king: the spelling most records use
                    c[base][num] = (v, len(docs))
        st._ruler_choices = {b: d for b, d in c.items() if len(d) >= 2}
        c = st._ruler_choices
    return c


def ruler_choice(st, q: str):
    """('resolved', question with every king that carries a number written in full) | ('ask', base name, [(value, objects), ...]) when a king with a shared
    name comes without a number | None when no such name is in the question"""
    ch = ruler_choices(st)
    words = re.findall(r"[A-Za-z0-9]+", q or "")
    new, ask = q or "", None
    for i, w in enumerate(words):
        base = w.lower()
        for a in ALIASES:
            if base in a:
                base = min(a)
                break
        if base not in ch:
            continue
        j = i + 1
        if j < len(words) and words[j].lower() == "the":
            j += 1
        n = numeral_of(words[j]) if j < len(words) else None
        if n is not None and n in ch[base]:
            span = re.compile(r"\b" + re.escape(w) + r"\s+(?:the\s+)?" + re.escape(words[j]) + r"\b", re.I)
            new = span.sub(ch[base][n][0], new, count=1)
        elif ask is None:
            ask = ("ask", base, [ch[base][k] for k in sorted(ch[base])])
    if ask:
        return ask
    return ("resolved", new) if new != (q or "") else None


def base_name(word: str) -> str:
    """'Ramesses' -> the key of its spellings ('rameses'), as ruler_choices() keys them"""
    w = (word or "").lower().strip()
    for a in ALIASES:
        if w in a:
            return min(a)
    return w


# ---------------------------------------------------------------- 'the most famous rulers of this period' while one object is open
FAME_RX = re.compile(r"\b(famous|important|notable|well[- ]known|greatest|mightiest|best[- ]known|popular)\b", re.I)
_THIS_ERA_RX = re.compile(r"\b(?:(of|in|during|from)\s+)?(?:this|that|its|the same)\s+(?:period|era|age|time|kingdom)\b", re.I)
_THIS_DYN_RX = re.compile(r"\b(?:(of|in|during|from)\s+)?(?:this|that|its|the same)\s+dynasty\b", re.I)


def resolve_this_period(q: str, card: dict | None) -> str:
    """'the rulers of this period' while an object is open: 'this period' is written out as that object's own era ('this dynasty' as its dynasty)"""
    if not card or not re.search(r"\b(ruler|rulers|king|kings|pharaoh|pharaohs|reign\w*)\b", q or "", re.I):
        return q
    cv = card_values(card)
    era, dyn = (cv.get("era") or [""])[0], (cv.get("dynasty") or [""])[0]
    if era and _THIS_ERA_RX.search(q):
        return _THIS_ERA_RX.sub(lambda m: f"{m.group(1) or 'of'} the " + re.sub(r"^the\s+", "", era), q, count=1)
    if dyn and _THIS_DYN_RX.search(q):
        return _THIS_DYN_RX.sub(lambda m: f"{m.group(1) or 'of'} " + dyn, q, count=1)
    return q


# ---------------------------------------------------------------- one short question about the object that is open: answered straight from its card
_FIELD_Q = [
    ("site", r"\bwhere (was|were) (it|this|that)\b.*\b(found|from|excavated)\b|\bwhere (is|was) (it|this|that) from\b|\bfind ?spot\b|\bexcavat\w*|\bcame from\b|\bwhere found\b"),
    ("museum", r"\bwhich museum\b|\bwhere is (it|this|that)( now| kept| held)?\b|\bon (view|display)\b|\bgallery\b|\bwhat museum\b"),
    ("era", r"\b(which|what) (period|era|kingdom)\b|\b(period|era|kingdom)\b"),
    ("date", r"\bwhen\b|\bdate[ds]?\b|\bhow old\b|\bwhat year\b|\bage\b"),
    ("material", r"\bmade (of|from|out of)\b|\bmaterials?\b"),
    ("size", r"\bhow (big|large|tall|long|wide|heavy|small)\b|\bsize\b|\bdimensions?\b|\bmeasure\w*"),
    ("ruler", r"\b(which|what|who) (king|ruler|pharaoh)\b|\bwho ruled\b|\bdynasty\b|\breign\b"),
    ("credit", r"\bcredit\b|\bwho (gave|donated)\b|\bdonat\w*|\bacquired\b|\bgift\b"),
    ("name", r"\bwhat (is|was) (it|this|that)\b|\bwhat('s| is) this (object|piece|thing)\b|\btitle\b|\bwhat (kind|type)\b"),
]
_NOT_FIELD = re.compile(r"\b(most|many|count|common|oldest|newest|average|every|all|list|show|compare|other|another|more|similar|same|like|objects|pieces|examples)\b", re.I)


def field_question(q: str):
    """'from which period', 'how big is it', 'when is this from': the field of the open object asked about, or None"""
    t = re.sub(r"[^a-z' ]+", " ", (q or "").lower()).strip()
    if not t or len(t.split()) > 9 or _NOT_FIELD.search(t):
        return None
    if re.match(r"(tell|describe|explain)\b", t):
        return None
    for key, rx in _FIELD_Q:
        if re.search(rx, t):
            return key
    return None


def _museum_who(m: str) -> str:
    return {"Met": "The Met's", "Cleveland": "The Cleveland Museum of Art's", "Louvre": "The Louvre's"}.get(m, "The museum's")


def direct_answer(card: dict, key: str) -> str:
    """one or two plain sentences from one card; says so when the record does not hold it"""
    f = {x.get("label"): x.get("value") for x in card.get("fields", [])}
    d = {x.get("label"): x.get("value") for x in card.get("derived", [])}
    place = next((v for k, v in f.items() if str(k).startswith("Place") and v), "")
    place = re.sub(r"^\"[^\"]*\"\)?:?\s*", "", place)
    place = re.sub(r"^Place of discovery\s*:\s*", "", place)
    title = (f.get("Title (English)") or f.get("Title") or "This object").strip()
    mus, num = card.get("museum") or "", card.get("object_number") or ""
    who = _museum_who(mus)
    no = lambda what: f"{who} record does not give {what} for this object."
    low = lambda s: s[:1].lower() + s[1:] if s and not s[:2].isupper() else s
    if key == "era":
        per, era = f.get("Period"), _clean(d.get("Era", ""))
        era = "" if era.lower().startswith(("none", "not ")) else era
        if per and era and era.lower() not in per.lower() and per.lower() not in era.lower():
            return f"{who} record gives the period as {per}. The project's era table reads it as {era}."
        if per or era:
            return f"It is from the {per or era}" + (f" ({f['Date']})" if f.get("Date") else "") + "."
        return no("a period")
    if key == "date":
        if f.get("Date"):
            per = f.get("Period")
            return f"It is dated {f['Date']}" + (f", {per}" if per else "") + "."
        return no("a date")
    if key == "material":
        return f"It is made of {low(f['Material'])}." if f.get("Material") else no("the material")
    if key == "size":
        return f"Its size is {f['Dimensions']}." if f.get("Dimensions") else no("dimensions")
    if key == "museum":
        v = f.get("On view") or f.get("Gallery")
        return f"It is in {who[0].lower() + who[1:]} collection ({num})" + (f"; on view: {v}." if v else "; the record does not say that it is on view.")
    if key == "site":
        s = _clean(str(d.get("Site", "")).split(" = ")[0])
        if place or s:
            return f"{who} record says it is from {place or s}" + (f". The excavation: {f['Excavation']}" if f.get("Excavation") else "") + "."
        return no("where it was found")
    if key == "ruler":
        r = _clean(d.get("Ruler", ""))
        r = "" if r.lower().startswith(("none", "not ")) else r
        rg = f.get("Reign") if not (r and f.get("Reign") and r.lower() in f["Reign"].lower()) else ""
        bits = [x for x in (r, rg, f.get("Dynasty")) if x]
        return ("It is linked to " + "; ".join(bits) + ".") if bits else f"{who} record names no ruler for this object."
    if key == "credit":
        return f"Credit line: {f['Credit line']}." if f.get("Credit line") else no("a credit line")
    if key == "name":
        on = f.get("Object name")
        art = "a " if title[:1].islower() else ""
        return (f"It is recorded as {on}." if on and on.lower() != title.lower() else f"It is {art}{title}.")
    return ""
