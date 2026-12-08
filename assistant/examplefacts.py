"""examplefacts.py - what the example generator knows how to say about one card (Phase 1, step 1.10).

Three jobs, all plain code (no model):
  1. Facts      reads one card (the JSON in cards.jsonl) into named values: title, date, material, place ...
  2. answers    writes the guide's answer for a topic, from those values only, with the museum's own words
                kept inside the sentence (dates keep their "ca.", materials keep their "(?)").
  3. refusals   the "the record does not give this" and "that is not what the record says" answers.

Why templates: an answer built from the card's own values can only say what the card says, and every
sentence still goes through the claim checker (claimlib) before it is kept. The checker is the net;
the templates are the first line of defence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import examplewords as W
from cardlib import MUSEUM_FULL

SHORT = {"Met": "the Met", "Cleveland": "the Cleveland Museum of Art", "Louvre": "the Louvre"}
SHORT_BARE = {"Met": "Met", "Cleveland": "Cleveland", "Louvre": "Louvre"}
POSS = {"Met": "the Met's", "Cleveland": "the Cleveland Museum of Art's", "Louvre": "the Louvre's"}
MFULL_PHRASE = {
    "Met": "the Metropolitan Museum of Art, New York (United States)",
    "Cleveland": "the Cleveland Museum of Art (United States)",
    "Louvre": "the Musée du Louvre, Paris (France)",
}
NUMLABEL = {"Met": "object number", "Cleveland": "accession number", "Louvre": "inventory number"}
ATTR = {
    "Met": [("The Met's record", "the Met's record"), ("The Met's data", "the Met's data")],
    "Cleveland": [("The Cleveland Museum of Art's record", "the Cleveland Museum of Art's record"),
                  ("Cleveland's record", "Cleveland's record")],
    "Louvre": [("The Louvre's record", "the Louvre's record"), ("The Louvre's data", "the Louvre's data")],
}
_Q = re.compile(r"[\"“”]")


def q(s: str) -> str:
    """curly quotes around a museum string (quotes inside are straightened so the text stays one piece)"""
    return "“" + _Q.sub("'", s) + "”"


def tidy(t: str) -> str:
    """'B.C..' -> 'B.C.' : a museum value that ends with a full stop, followed by the sentence's own"""
    return re.sub(r"(?<![.])\.\.(?![.])", ".", t)


def lc1(s: str) -> str:
    return s[:1].lower() + s[1:] if s else s


def uc1(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def clean_end(s: str) -> str:
    return s.rstrip(" .;,")


def join_list(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " or " + items[-1]


def join_and(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


RE_UNSURE = re.compile(r"\(\?\)|\?")
RE_COORD = re.compile(r"[\d.]+ [NS], [\d.]+ [EW]")
RE_HEDGE_WORDING = re.compile(r"probably originally from|probably from|possibly from|presumably from|said to be from", re.I)


def parse_site(v: str | None):
    """'Saqqara-Nord -> Saqqara (Q192134), approximate match (...); no coordinates given' -> dict, or None"""
    if not v:
        return None
    m = re.match(r"^(?:(?P<src>.+?) (?:->|=) )?(?P<name>.+?) \((?P<q>Q\d+)\), (?P<match>[^;(]+?)(?: \([^)]*\))?(?:; (?P<tail>.*))?$", v)
    if m:
        tail = m.group("tail") or ""
        c = RE_COORD.search(tail)
        return {"name": m.group("name"), "q": m.group("q"), "match": m.group("match").strip(), "coords": c.group(0) if c else None}
    m = re.match(r"^(?P<name>.+?) \(not matched to a known ancient site\)$", v)
    if m:
        return {"name": m.group("name"), "q": None, "match": None, "coords": None}
    return None


# ----------------------------------------------------------------------------- Facts
class Facts:
    """one card, read into named values (None when the card does not have it)"""

    def __init__(self, card: dict):
        self.card = card
        self.id = card["card_id"]
        self.museum = card["museum"]
        m = self.museum
        L: dict[str, str] = {}
        for fl in card["fields"]:
            L.setdefault(fl["label"], fl["value"])
        self.L = L
        D = {fl["label"]: fl["value"] for fl in card["derived"]}
        self.nid = list(card.get("not_in_dataset", []))
        self.nr = list(card.get("not_recorded", []))

        self.number_all = L.get("Object number") or L.get("Accession number") or L.get("Inventory number") or ""
        self.number = self.number_all.split(";")[0].strip()
        if m == "Louvre":
            self.title_en = L.get("Title (English)")
            self.title_fr = L.get("Title (museum, French)")
            self.title = self.title_en or self.title_fr or ""
            self.date = L.get("Date (English)")
            self.date_fr = L.get("Date (museum's text)")
            self.location = L.get("Location (English)")
            self.location_fr = L.get("Location (museum data)")
            self.loc_date = L.get("Location data loaded")
            self.onview_raw = None
        else:
            self.title_en = L.get("Title")
            self.title_fr = None
            self.title = L.get("Title", "")
            self.date = L.get("Date")
            self.date_fr = None
            self.location = L.get("Current location") if m == "Cleveland" else None
            self.location_fr = None
            self.loc_date = None
            self.onview_raw = L.get("On view")
        self.object_name = L.get("Object name")
        self.type = L.get("Type")
        self.department = L.get("Department")
        self.material = L.get("Material")
        self.dims = L.get("Dimensions")
        self.period = L.get("Period")
        self.dynasty = L.get("Dynasty")
        self.reign = L.get("Reign")
        self.culture = L.get("Culture (the museum's own combined field)")
        self.acquired = L.get("Acquired")
        self.credit = L.get("Credit line")
        self.provenance = L.get("Provenance")
        self.description = L.get("Museum description")
        self.dyk = L.get("Did you know (museum)")
        self.inscriptions = L.get("Inscriptions")
        self.creator = L.get("Creator") or L.get("Artist") or L.get("Author")
        self.excavation = L.get("Excavation")
        self.locus = L.get("Locus")
        self.findspot = L.get("Findspot") or L.get("Find spot")
        self.place = None
        self.place_wording = ""
        self.place_hedge = ""
        self.place_kind = ""
        for lab, v in L.items():
            if lab.startswith("Place (the museum's wording"):
                self.place = v
                w = re.search(r'wording: "(.*?)"\)', lab)
                self.place_wording = w.group(1) if w else ""
                h = RE_HEDGE_WORDING.search(self.place_wording)
                self.place_hedge = h.group(0).lower() if h else ""
                self.place_kind = "from"
            elif lab == "Place (museum)":
                self.place = v
                self.place_kind = "discovery" if "discovery" in v.lower() else ("origin" if "origin" in v.lower() else "place")
        # derived by the project
        era = D.get("Era", "")
        self.era = None if (not era or era.startswith("not assigned")) else era.split(" (from ")[0].strip()
        ruler = D.get("Ruler", "")
        if "named in the museum's text" in ruler:
            self.ruler, self.ruler_state = ruler.split(" (Q")[0].strip(), "named"
        elif ruler.startswith("not given as one ruler"):
            self.ruler, self.ruler_state = None, "several"
        else:
            self.ruler, self.ruler_state = None, "none"
        self.site = parse_site(D.get("Site"))
        self.site_raw = D.get("Site")

    # ---- small helpers used by the answers
    @property
    def mfull(self) -> str:
        return MUSEUM_FULL[self.museum]

    @property
    def mshort(self) -> str:
        return SHORT[self.museum]

    @property
    def met_gallery(self):
        """('Gallery 116', '31 Jul 2026') from 'Gallery 116 (Met data dated 31 Jul 2026)'"""
        if not self.onview_raw:
            return None
        m = re.match(r"^(?P<g>.+?)\s*\(Met data dated (?P<d>[^)]+)\)\s*$", self.onview_raw)
        return (m.group("g"), m.group("d")) if m else (self.onview_raw, None)

    def ref_title(self) -> str:
        return q(self.title) if self.title else ""

    def ident(self) -> str:
        """“Bowl of Grapes” (27.3.506) - the way an answer names the object"""
        if self.title:
            return f"{q(self.title)} ({self.number})"
        return f"{NUMLABEL[self.museum]} {self.number}"

    def hedged(self, v: str | None) -> bool:
        return bool(v and RE_UNSURE.search(v))


@dataclass
class At:
    """how this answer refers to the museum: 'The Met's record' / 'the Met's record'"""
    A: str
    a: str


def pick_at(f: Facts, r) -> At:
    A, a = r.choice(ATTR[f.museum])
    return At(A, a)


def unsure_note(v: str | None) -> str:
    return " The question mark is the museum's own, so treat it as uncertain." if v and RE_UNSURE.search(v) else ""


# ----------------------------------------------------------------------------- topic availability
# topic -> function(f) -> True when the card has what the answer needs
def has_topic(f: Facts, t: str) -> bool:
    if t == "material":
        return bool(f.material)
    if t == "dimensions":
        return bool(f.dims)
    if t == "date":
        return bool(f.date)
    if t == "era":
        return bool(f.era)
    if t == "dynasty":
        return bool(f.dynasty)
    if t == "place":
        return bool(f.place or f.findspot)
    if t == "site":
        return bool(f.site and f.site.get("coords"))
    if t == "excavation":
        return bool(f.excavation)
    if t == "ruler":
        return bool(f.reign or f.ruler)
    if t == "onview":
        return bool(f.onview_raw or f.location)
    if t == "credit":
        return bool(f.credit)
    if t == "museum":
        return True
    if t == "name":
        return bool(f.title)
    if t == "number":
        return bool(f.number)
    if t == "description":
        return bool(f.description) and len(f.description) >= 40
    if t == "provenance":
        return bool(f.provenance) and len(f.provenance) <= 520
    if t == "inscriptions":
        return bool(f.inscriptions) and len(f.inscriptions) <= 400
    return False


FACT_TOPICS = ["material", "dimensions", "date", "era", "dynasty", "place", "site", "excavation", "ruler",
               "onview", "credit", "museum", "name", "number", "description", "provenance", "inscriptions"]
TOPIC_WEIGHT = {"material": 3.0, "dimensions": 2.0, "date": 3.2, "era": 2.2, "dynasty": 1.0, "place": 2.6, "site": 0.6,
                "excavation": 1.0, "ruler": 1.6, "onview": 2.2, "credit": 1.6, "museum": 1.0, "name": 0.6,
                "number": 0.3, "description": 1.4, "provenance": 1.0, "inscriptions": 0.8}


def available_topics(f: Facts) -> list[str]:
    return [t for t in FACT_TOPICS if has_topic(f, t)]


# ----------------------------------------------------------------------------- the topic answers
def quote_text(s: str, limit: int) -> str | None:
    """the first sentences of a museum text, cut at a sentence end, at most `limit` characters; None when
    even the first sentence is longer than the limit"""
    s = re.sub(r"\s+", " ", s).strip()
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z“\"])", s)
    out = ""
    for p in parts:
        if out and len(out) + 1 + len(p) > limit:
            break
        out = (out + " " + p).strip()
        if len(out) >= limit * 0.55:
            break
    if not out or len(out) > limit:
        return None
    return out


def era_np(era: str) -> str:
    """'the New Kingdom', 'the Prehistoric and Predynastic era'"""
    return f"the {era}" if re.search(r"(Period|Kingdom|later)$", era) else f"the {era} era"


def _era_sentence(f: Facts, r) -> str | None:
    if not f.era:
        return None
    return r.choice([
        f"The project's era table places it in {era_np(f.era)}.",
        f"The project, working from the museum's date or period, puts it in {era_np(f.era)}.",
    ])


def a_material(f, r, at):
    v = f.material
    low = lc1(v) if v and v[:1].isupper() and not re.match(r"[A-Z]{2}", v) else v
    s = r.choice([
        f"{at.A} gives the material as {low}.",
        f"According to {at.a}, it is made of {low}.",
        f"{at.A} lists the material as {low}; it does not go into more detail.",
    ])
    return s + unsure_note(v)


def a_dimensions(f, r, at):
    v = f.dims
    return r.choice([
        f"{at.A} gives its dimensions as {v}.",
        f"According to {at.a}, its measurements are {v}.",
        f"{at.A} lists the size like this: {v}.",
    ]) + unsure_note(v)


def a_date(f, r, at):
    v = f.date
    if f.museum == "Louvre":
        s = r.choice([
            f"{at.A} gives a date in French; the project's English translation is {v}.",
            f"The date in {at.a} is, in the project's English translation, {v}.",
        ])
    else:
        s = r.choice([
            f"{at.A} dates it to {v}.",
            f"According to {at.a}, the date is {v}.",
            f"{at.A} gives the date as {v}.",
        ])
    if r.random() < 0.4:
        e = _era_sentence(f, r)
        if e:
            s += " " + e
    return s + unsure_note(v)


def a_era(f, r, at):
    parts = []
    if f.period:
        parts.append(f"{at.A} gives the period as {f.period}" + (f", {f.dynasty}" if f.dynasty else "") + ".")
    elif f.date:
        parts.append(f"{at.A} gives the date as {f.date}.")
    if f.era:
        parts.append(_era_sentence(f, r))
    return " ".join(p for p in parts if p)


def a_dynasty(f, r, at):
    return r.choice([
        f"{at.A} places it in {f.dynasty}" + (f" ({f.period})." if f.period else "."),
        f"According to {at.a}, it belongs to {f.dynasty}" + (f", in the {f.period}." if f.period else "."),
    ]) + unsure_note(f.dynasty)


def _place_phrase(f: Facts) -> str:
    v = f.place
    if f.museum == "Louvre":
        return f"{q(v)}"
    v = " › ".join(p.strip() for p in v.split(";")) if ";" in v else v
    if f.place_hedge:
        return f"{f.place_hedge} {v}"
    return f"from {v}"


def a_place(f, r, at):
    out = []
    if f.place:
        if f.museum == "Louvre":
            out.append(r.choice([f"{at.A} says: {q(f.place)}.", f"{at.A} gives the place as {q(f.place)}."]))
        else:
            ph = _place_phrase(f)
            out.append(r.choice([f"{at.A} says it is {ph}.", f"According to {at.a}, it is {ph}."]))
    if f.findspot:
        extra = f", with the excavation given as {q(f.excavation)}" if f.excavation else ""
        out.append(f"The findspot is given as {q(f.findspot)}{extra}.")
    if not out:
        return None
    return " ".join(out)


def a_place_found(f, r, at):
    """'where was it found?' - only says 'found' when the card has a find-spot or 'place of discovery'"""
    if f.findspot or f.excavation or f.place_kind == "discovery":
        return a_place(f, r, at)
    if f.place:
        ph = _place_phrase(f) if f.museum != "Louvre" else q(f.place)
        return (f"{at.A} does not say where it was found. It gives only the place as {ph}"
                + ("." if f.museum != "Louvre" else "."))
    return None


def a_site(f, r, at):
    s = f.site
    if not s or not s.get("coords"):
        return None
    if f.place_hedge:   # the link inherits the museum's doubt about the place
        return (f"The museum words the place as {q(f.place_wording)}, and the project links it to {s['name']} "
                f"({s['match']}), at {s['coords']}.")
    return r.choice([
        f"The project links the place to {s['name']} ({s['match']}), at {s['coords']}.",
        f"The project matches the place to the site {s['name']} ({s['match']}); its coordinates are {s['coords']}.",
    ])


def a_excavation(f, r, at):
    parts = [f"{at.A} gives the excavation as {q(f.excavation)}"]
    if f.findspot:
        parts.append(f"and the findspot as {q(f.findspot)}")
    if f.locus:
        parts.append(f"with the locus {q(f.locus)}")
    return " ".join(parts) + "."


def a_ruler(f, r, at):
    out = []
    if f.reign:
        out.append(f"{at.A} gives the reign as {q(f.reign)}.")
    if f.ruler:
        if f.reign:
            out.append(f"The project reads {f.ruler} as the ruler named in the museum's text.")
        else:
            out.append(f"The museum's text names {f.ruler}, and the project links the object to that ruler.")
    elif f.ruler_state == "several" and f.reign:
        out.append("The text names more than one ruler, so the project does not link it to a single ruler.")
    return " ".join(out) or None


def a_onview(f, r, at):
    if f.museum == "Met":
        g = f.met_gallery
        if not g:
            return None
        if g[1]:
            return r.choice([
                f"According to the Met's data, dated {g[1]}, it is on view in {g[0]}.",
                f"The Met's data, dated {g[1]}, lists it as on view in {g[0]}.",
            ])
        return f"The Met's data lists it as on view in {g[0]}."
    if f.museum == "Cleveland":
        return r.choice([
            f"{at.A} gives its current location as {f.location}.",
            f"According to {at.a}, its current location is {f.location}.",
        ])
    loc = f.location
    d = f" (location data loaded {f.loc_date})" if f.loc_date else ""
    if loc.lower().startswith("not on display"):
        return r.choice([
            f"The Louvre's data{d} lists it as not on display.",
            f"According to the Louvre's data{d}, it is not on display.",
        ])
    return r.choice([
        f"The Louvre's data{d} gives its location as: {loc}. The location text is the project's translation of the French.",
        f"According to the Louvre's data{d}, it is at: {loc}. That is the project's translation of the French location text.",
    ])


def a_credit(f, r, at):
    s = f"{at.A} gives the credit line as {q(f.credit)}."
    if f.acquired:
        s += f" It lists the year of acquisition as {f.acquired}."
    return s


def a_museum(f, r, at):
    return r.choice([
        f"The record comes from {MFULL_PHRASE[f.museum]}.",
        f"This is the record of {MFULL_PHRASE[f.museum]}.",
    ]) + f" Its {NUMLABEL[f.museum]} is {f.number_all}."


def a_name(f, r, at):
    if f.museum == "Louvre":
        if f.title_en and f.title_fr:
            return (f"The Louvre's title is {q(f.title_fr)}, in French; the project's English translation is {q(f.title_en)}.")
        if f.title_fr:
            return f"The Louvre's title is {q(f.title_fr)}, in French. The project has no English translation of it."
        return None
    s = f"{at.A} gives the title as {q(f.title)}."
    if f.object_name and f.object_name.lower() != f.title.lower() and len(f.object_name) <= 60:
        s += f" Its object name is {q(f.object_name)}."
    return s


def a_number(f, r, at):
    return f"{at.A} gives the {NUMLABEL[f.museum]} as {f.number_all}."


def a_description(f, r, at):
    t = quote_text(f.description, 420)
    if not t:
        return None
    return f"{at.A} describes it like this: {q(t)}"


def a_provenance(f, r, at):
    return f"{at.A} lists this provenance: {q(f.provenance)}"


def a_inscriptions(f, r, at):
    return f"{at.A} records this inscription: {q(f.inscriptions)}"


ANSWER_FN = {
    "material": a_material, "dimensions": a_dimensions, "date": a_date, "era": a_era, "dynasty": a_dynasty,
    "place": a_place, "site": a_site, "excavation": a_excavation, "ruler": a_ruler, "onview": a_onview,
    "credit": a_credit, "museum": a_museum, "name": a_name, "number": a_number, "description": a_description,
    "provenance": a_provenance, "inscriptions": a_inscriptions,
}


def fact_answer(f: Facts, topic: str, r, ask_found: bool = False) -> str | None:
    at = pick_at(f, r)
    if topic == "place" and ask_found:
        s = a_place_found(f, r, at)
    else:
        s = ANSWER_FN[topic](f, r, at)
    return s


# ----------------------------------------------------------------------------- short clauses ("what it does give")
def _mat(f: Facts) -> str:
    m = f.material
    return lc1(m) if m and m[:1].isupper() and not re.match(r"[A-Z]{2}", m) else m


def clause(f: Facts, topic: str) -> str | None:
    """a short piece of what the record does give, for the end of a refusal: 'its date (ca. 1473–1458 BCE)'"""
    if topic == "date" and f.date:
        return f"its date ({f.date})"
    if topic == "era" and f.era:
        return f"the project's era ({f.era})"
    if topic == "material" and f.material:
        return f"its material ({_mat(f)})"
    if topic == "place" and f.place:
        return f"a place ({q(f.place) if f.museum == 'Louvre' else _place_phrase(f)})"
    if topic == "onview":
        if f.museum == "Louvre" and f.location:
            return f"its location ({lc1(f.location) if f.location.lower().startswith('not on display') else f.location})"
        if f.museum == "Met" and f.met_gallery:
            return f"its gallery ({f.met_gallery[0]})"
        if f.museum == "Cleveland" and f.location:
            return f"its location ({f.location})"
    if topic == "dimensions" and f.dims:
        return f"its dimensions ({f.dims})"
    if topic == "name" and f.title:
        return f"its title ({q(f.title)})"
    return None


def what_it_gives(f: Facts, r, avoid: str = "") -> str:
    """' It does give its date (ca. 1473–1458 BCE) and the project's era (New Kingdom).' or ''"""
    cands = [t for t in ("date", "era", "material", "place", "onview", "dimensions", "name") if t != avoid]
    r.shuffle(cands)
    got = [c for c in (clause(f, t) for t in cands) if c][:2]
    if not got:
        return ""
    return " It does give " + join_and(got) + "."


# ----------------------------------------------------------------------------- "the record does not give this"
CANON_FROM_QTOPIC = {v: k for k, v in W.MISSING_QTOPIC.items()}


def missing_topics(f: Facts) -> list[tuple[str, str]]:
    """[(canonical field, 'nid'|'nr')] for the fields this card cannot answer, restricted to ones a visitor asks about"""
    out = []
    for c in f.nid:
        if c in W.MISSING_PHRASES:
            out.append((c, "nid"))
    for c in f.nr:
        if c in W.MISSING_PHRASES:
            out.append((c, "nr"))
    return out


def missing_answer(f: Facts, canon: str, state: str, r) -> str:
    """state: 'nid' (the dataset has no such field) or 'nr' (this object's record leaves it empty)"""
    fld, thing = W.MISSING_PHRASES[canon]
    M = f.mshort
    if state == "nid":
        s = r.choice([
            f"The {SHORT_BARE[f.museum]} data I work from has no {fld} field at all, so I can't tell you {thing}.",
            f"There is no {fld} field in the {SHORT_BARE[f.museum]} data I work from, so I can't say {thing}.",
            f"{uc1(M)}'s data, as I have it, does not include any {fld} field, so I can't tell you {thing}.",
        ])
    else:
        if canon == "on view":
            s = r.choice([
                "The record gives no gallery for this object, so I can't say whether it is on display.",
                "This object's record does not list a gallery, so I can't tell you whether it is on display.",
            ])
        else:
            s = r.choice([
                f"This object's record leaves the {fld} empty, so I can't tell you {thing}.",
                f"The {fld} is not recorded for this object, so I can't say {thing}.",
                f"{uc1(M)} has not recorded the {fld} for this object, so I can't tell you {thing}.",
            ])
    topic = W.MISSING_QTOPIC.get(canon, "")
    return s + what_it_gives(f, r, avoid=topic)


def generic_missing_answer(f: Facts, key: str, r) -> str:
    thing = W.GENERIC_MISSING[key]
    s = r.choice([
        f"Nothing in the record covers it, so I can't tell you {thing}.",
        f"The record has no information on this, so I can't say {thing}.",
        f"None of the record's fields covers it, so I can't tell you {thing}.",
    ])
    return s + what_it_gives(f, r)


# ----------------------------------------------------------------------------- explain
def e_ident(f: Facts, r, at) -> str:
    if f.museum == "Met":
        t = r.choice([f"{at.A} lists this as {q(f.title)} ({f.number})",
                      f"This is {q(f.title)} ({f.number}), according to {at.a}",
                      f"{at.A} knows this object as {q(f.title)} ({f.number})"])
        if f.object_name and f.object_name.lower() != f.title.lower() and len(f.object_name) <= 50 and r.random() < 0.6:
            t += f", with the object name {q(f.object_name)}"
        return t + "."
    if f.museum == "Cleveland":
        t = r.choice([f"{at.A} lists this as {q(f.title)} ({f.number})",
                      f"This is {q(f.title)} ({f.number}), according to {at.a}"])
        if f.type and r.random() < 0.6:
            t += f", filed under {q(f.type)}"
        return t + "."
    if f.title_en and f.title_fr:
        return (f"{at.A} lists this under inventory number {f.number}, with the French title {q(f.title_fr)}; "
                f"the project translates that as {q(f.title_en)}.")
    if f.title_fr:
        return f"{at.A} lists this under inventory number {f.number}, with the French title {q(f.title_fr)}."
    return f"{at.A} lists this under inventory number {f.number}."


def e_what(f: Facts, r, at) -> str | None:
    mat = _mat(f)
    if mat and f.date:
        s = r.choice([f"The material is {mat}, and the date is {f.date}.", f"It is made of {mat} and dated {f.date}."])
        return s + unsure_note(f.material)
    if mat:
        return r.choice([f"The material is {mat}.", f"It is made of {mat}."]) + unsure_note(f.material)
    if f.date:
        return r.choice([f"The date is {f.date}.", f"It is dated {f.date}."])
    return None


def e_era(f: Facts, r, at) -> str | None:
    if f.period:
        s = f"The museum places it in the {f.period}" + (f", {f.dynasty}" if f.dynasty else "")
        if f.reign and r.random() < 0.5:
            s += f", with the reign given as {q(f.reign)}"
        return s + "."
    if f.culture and len(f.culture) <= 230 and r.random() < 0.6:
        return f"Its culture field reads {q(f.culture)}."
    if f.era:
        return _era_sentence(f, r)
    return None


def e_place(f: Facts, r, at) -> str | None:
    if not f.place and not f.findspot:
        return None
    if f.place:
        if f.museum == "Louvre":
            s = f"The Louvre's data says: {q(f.place)}"
        else:
            s = r.choice([f"According to {at.a}, it is {_place_phrase(f)}", f"{at.A} says it is {_place_phrase(f)}"])
        if f.findspot and r.random() < 0.7:
            s += f", and the findspot is given as {q(f.findspot)}"
        return s + "."
    return f"The findspot is given as {q(f.findspot)}" + (f", with the excavation given as {q(f.excavation)}." if f.excavation else ".")


def e_holding(f: Facts, r, at) -> str | None:
    loc = a_onview(f, r, at) if (f.onview_raw or f.location) else None
    cred = None
    if f.credit:
        cred = f"The credit line reads {q(f.credit)}" + (f", and the acquisition year is {f.acquired}." if f.acquired and r.random() < 0.5 else ".")
    opts = [x for x in (loc, cred) if x]
    return r.choice(opts) if opts else None


def e_limits(f: Facts, r) -> str | None:
    miss = [c for c, _ in missing_topics(f) if c in ("material", "dimensions", "description", "provenance", "inscriptions", "creator", "culture", "date", "place")]
    if not miss:
        return None
    r.shuffle(miss)
    words = [W.MISSING_PHRASES[c][0] for c in miss[:3]]
    words = [w + "s" if w == "inscription" else w for w in words]
    return r.choice([
        f"The record does not give its {join_list(words)}.",
        f"I can't add its {join_list(words)}, because the record does not have it.",
    ])


def explain_answer(f: Facts, r, short: bool = False, with_ident: bool = True):
    """-> (answer, set of topics it covered) or (None, set())"""
    at = pick_at(f, r)
    comps = {"what": e_what(f, r, at), "era": e_era(f, r, at), "place": e_place(f, r, at), "holding": e_holding(f, r, at)}
    comps = {k: v for k, v in comps.items() if v}
    if f.description and quote_text(f.description, 300) and r.random() < 0.6:
        comps["description"] = f"The museum's description begins: {q(quote_text(f.description, 300))}"
    if not comps:
        return None, set()
    keys = list(comps)
    r.shuffle(keys)
    n = 1 if short else r.choice([2, 2, 3, 3, 4])
    keys = keys[:n]
    order = {"what": 0, "era": 1, "place": 2, "holding": 3, "description": 4}
    keys.sort(key=lambda k: order[k])
    parts = ([e_ident(f, r, at)] if with_ident else []) + [comps[k] for k in keys]
    lim = e_limits(f, r)
    if lim and not short and r.random() < 0.45:
        parts.append(lim)
    used = set()
    for k in keys:
        used |= {"what": {"material", "date"}, "era": {"era", "dynasty", "ruler"}, "place": {"place"},
                 "holding": {"onview", "credit"}, "description": {"description"}}[k]
    if with_ident:
        used.add("name")
    return " ".join(parts), used


# ----------------------------------------------------------------------------- wrong premise
FAMILIES = {
    "stone": {"stone", "limestone", "sandstone", "granite", "granodiorite", "basalt", "alabaster", "marble", "calcite", "quartzite", "diorite",
              "schist", "slate", "travertine", "gneiss", "steatite", "serpentine", "greywacke", "siltstone", "obsidian", "flint", "chert", "gypsum"},
    "metal": {"metal", "bronze", "silver", "iron", "gold", "copper", "electrum", "lead", "tin", "brass"},
    "wood": {"wood", "cedar", "ebony", "acacia", "sycamore", "wooden", "tamarisk"},
    "faience": {"faience", "glaze", "glazed", "frit"},
    "glass": {"glass"},
    "organic": {"ivory", "bone", "horn", "shell", "leather"},
    "clay": {"pottery", "clay", "ceramic", "terracotta", "earthenware", "ware"},
    "textile": {"linen", "textile", "cloth", "wool", "fabric", "cotton", "silk"},
    "plant": {"papyrus", "reed", "palm", "straw", "basketry"},
}
WORD_FAMILY = {w: fam for fam, ws in FAMILIES.items() for w in ws}
RE_WORD = re.compile(r"[A-Za-zÀ-ÿ]+")


def material_families(text: str) -> set[str]:
    return {WORD_FAMILY[w] for w in (x.lower() for x in RE_WORD.findall(text)) if w in WORD_FAMILY}


def card_words(f: Facts) -> set[str]:
    return {w.lower() for w in RE_WORD.findall(f.card["text"])}


RE_BCE = re.compile(r"(\d{1,4})(?:\s*[–-]\s*(\d{1,4}))?\s*(?:BCE|B\.C\.?E?\.?|BC)\b", re.I)


def card_bce_range(f: Facts):
    """(older, younger) BCE years from the card's date, or None; only dates that are fully BCE"""
    if not f.date:
        return None
    m = RE_BCE.search(f.date)
    if not m or re.search(r"\bCE\b|A\.D\.", f.date.replace("BCE", "")):
        return None
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else a
    return (max(a, b), min(a, b))


def dynasty_numbers(f: Facts) -> set[int]:
    nums = set()
    for text in (f.dynasty, f.date, f.culture):
        for m in re.finditer(r"[Dd]ynast(?:y|ies)\s*(\d+)(?:\s*[–-]\s*(\d+))?", text or ""):
            a = int(m.group(1))
            b = int(m.group(2)) if m.group(2) else a
            nums |= set(range(min(a, b), max(a, b) + 1))
    return nums


PREMISE_KINDS = ["museum", "material", "date", "dynasty", "ruler", "place"]


def premise_options(f: Facts) -> list[str]:
    out = ["museum"]
    if f.material and material_families(f.material):
        out.append("material")
    if card_bce_range(f):
        out.append("date")
    if dynasty_numbers(f):
        out.append("dynasty")
    if f.reign or f.ruler:
        out.append("ruler")
    if (f.place or f.findspot) and f.site and f.site.get("q"):
        out.append("place")
    return out


def premise(f: Facts, kind: str, r):
    """-> (wrong value text for the question, answer) or None. The wrong value is never on the card."""
    words = card_words(f)
    at = pick_at(f, r)
    if kind == "museum":
        others = [m for m in ("Met", "Cleveland", "Louvre") if m != f.museum]
        w = r.choice(others)
        wrong = SHORT[w]
        s = r.choice([
            f"Not quite: this record comes from {MFULL_PHRASE[f.museum]}, not from {wrong}.",
            f"No, the record for {f.ident()} is from {MFULL_PHRASE[f.museum]}, not {wrong}.",
        ])
        topic = r.choice([t for t in ("date", "material", "era", "onview") if has_topic(f, t)] or ["name"])
        more = fact_answer(f, topic, r) if has_topic(f, topic) else None
        return wrong, s + (" " + more if more else "")
    if kind == "material":
        fams = material_families(f.material or "")
        cands = [w for w in W.WRONG_MATERIALS if w not in words and WORD_FAMILY.get(w) not in fams]
        if not fams or not cands:
            return None
        wrong = r.choice(cands)
        mat = lc1(f.material) if f.material[:1].isupper() and not re.match(r"[A-Z]{2}", f.material) else f.material
        s = r.choice([
            f"Not quite: {at.a} gives the material as {mat}.",
            f"It isn't {wrong}: {at.a} lists the material as {mat}.",
            f"I'd correct that: the material is given as {mat}, not {wrong}.",
        ])
        return wrong, s + unsure_note(f.material)
    if kind == "date":
        rng_ = card_bce_range(f)
        if not rng_:
            return None
        old, young = rng_
        mid = (old + young) // 2
        for _ in range(12):
            w = mid + r.choice([-1, 1]) * r.randrange(500, 1400, 50)
            if w > 30 and abs(w - old) > 300 and abs(w - young) > 300 and str(w) not in f.card["text"]:
                break
        else:
            return None
        wrong = f"{w} BCE"
        s = r.choice([
            f"Not quite: {at.a} dates it to {f.date}.",
            f"That doesn't match the record: it gives the date as {f.date}.",
            f"The date isn't {wrong}; {at.a} gives {f.date}.",
        ])
        return wrong, s + unsure_note(f.date)
    if kind == "dynasty":
        have = dynasty_numbers(f)
        if not have:
            return None
        cands = [n for n in range(1, 31) if n not in have and abs(n - min(have)) >= 3 and f"Dynasty {n}" not in f.card["text"]]
        if not cands:
            return None
        n = r.choice(cands)
        wrong = f"Dynasty {n}"
        src = f.dynasty or f.date or f.culture
        if f.dynasty:
            s = f"Not quite: {at.a} places it in {f.dynasty}" + (f" ({f.period})." if f.period else ".")
        elif f.museum == "Louvre":
            s = f"Not quite: the date in the Louvre's record, in the project's English translation, is {f.date}."
        else:
            s = f"Not quite: its culture field reads {q(f.culture)}."
        return wrong, s
    if kind == "ruler":
        have = dynasty_numbers(f)
        if not have and f.era in W.ERA_DYNASTIES:
            lo, hi = W.ERA_DYNASTIES[f.era]
            have = set(range(lo, hi + 1))
        if not have or not (f.reign or f.ruler):
            return None
        low = f.card["text"].lower()
        cands = [w for w, d in W.WRONG_RULERS.items() if w.lower() not in low and all(abs(d - h) >= 3 for h in have)]
        if not cands:
            return None
        wrong = r.choice(cands)
        if f.reign:
            s = f"Not quite: {at.a} gives the reign as {q(f.reign)}."
        else:
            s = f"Not quite: the museum's text names {f.ruler}."
        return wrong, s
    if kind == "place":
        if not (f.site and f.site.get("q")):
            return None
        low = f.card["text"].lower()
        here = {reg for reg, names in W.PLACE_REGIONS.items() if any(n in low for n in names)}
        cands = [w for w in W.WRONG_PLACES if w.lower() not in low and W.WRONG_PLACE_REGION[w] not in here]
        if not cands or not here:
            return None
        wrong = r.choice(cands)
        if f.place:
            ph = q(f.place) if f.museum == "Louvre" else _place_phrase(f)
            s = f"Not quite: {at.a} says it is {ph}." if f.museum != "Louvre" else f"Not quite: {at.a} says {ph}."
        else:
            s = f"Not quite: the findspot is given as {q(f.findspot)}."
        return wrong, s
    return None
