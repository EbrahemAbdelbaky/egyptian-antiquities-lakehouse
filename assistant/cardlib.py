"""cardlib.py - turns one museum object into one "record card".

Phase 1, step 1.6 of the visitor-assistant plan.

What a card is
--------------
The text the assistant is allowed to answer from. It has three blocks:
  1. THE MUSEUM'S RECORD  - the museum's own words, unchanged (Bronze files).
                            A "-> English" line under a field is a project translation.
  2. DERIVED BY THE PROJECT - things we worked out (era, ruler, site). Only shown when
                            the match is safe; always labelled as ours.
  3. WHAT IS MISSING      - "not in this dataset" (the source has no such column)
                            kept apart from "not recorded for this object" (empty).

Nothing here calls a model, and nothing here writes credit lines or photos:
those are added later by the app's code.
"""
from __future__ import annotations

import math
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from glossary import LOUVRE_PERIOD, LOUVRE_PERIOD_PREFIX, LOUVRE_ROOM_THEME

MUSEUM_KEY = {"Met": 1, "Cleveland": 2, "Louvre": 3}
MUSEUM_FULL = {
    "Met": "The Metropolitan Museum of Art, New York (United States)",
    "Cleveland": "Cleveland Museum of Art (United States)",
    "Louvre": "Musée du Louvre, Paris (France)",
}
CARD_PREFIX = {"Met": "met", "Cleveland": "cleveland", "Louvre": "louvre"}

# Wikidata site matches that are safe to show with coordinates, and ones that are only
# "approximately this place" (the museum names a part or a variant of the site).
SITE_EXACT = {"exact", "exact (accent-free)", "manual (spelling corrected by hand)"}
SITE_APPROX = {
    "manual (approximate area)",
    "base name (north/south removed)",
    "before the comma (main site)",
    "name in parentheses",
}
RULER_BAD_MATCH = {"no match", "several rulers fit (not linked)", "ambiguous (first taken)"}

# What a visitor may ask about, and which source columns hold it (per museum).
# A field with no column, or whose column is empty for every object, is "not in this dataset".
CANON = {
    "Met": {
        "material": ["Medium"], "dimensions": ["Dimensions"], "description": [],
        "provenance": [], "credit line": ["Credit Line"], "culture": ["Culture"],
        "inscriptions": [], "creator": ["Artist Display Name"], "date": ["Object Date"],
        "place": ["Country", "Region", "Subregion", "Locale"], "on view": ["Gallery Number"],
    },
    "Cleveland": {
        "material": ["technique"], "dimensions": ["measurements"], "description": ["description"],
        "provenance": ["provenance"], "credit line": ["creditline"], "culture": ["culture"],
        "inscriptions": ["inscriptions"], "creator": ["creators"], "date": ["creation_date"],
        "place": ["find_spot", "culture"], "on view": ["current_location"],
    },
    "Louvre": {
        "material": [], "dimensions": [], "description": [], "provenance": [],
        "credit line": [], "culture": [], "inscriptions": [], "creator": ["Author"],
        "date": ["Date"], "place": ["Geographic references / Places"], "on view": ["Location"],
    },
}


# ----------------------------------------------------------------------------- data model
@dataclass
class Field:
    label: str
    value: str
    kind: str = "museum"          # museum | translation | note | derived
    src: tuple = ()               # the one source column it is copied from; () = composed from several


@dataclass
class Card:
    card_id: str
    museum: str
    object_key: str
    object_number: str
    museum_fields: list = field(default_factory=list)
    derived: list = field(default_factory=list)
    not_in_dataset: list = field(default_factory=list)
    not_recorded: list = field(default_factory=list)
    cleaning: list = field(default_factory=list)      # dicts: field, before, after, rule
    left_out: list = field(default_factory=list)      # strings
    source: dict = field(default_factory=dict)

    # ---- text the model sees
    def text(self) -> str:
        return _render(self, review=False)

    # ---- text a person reviews (adds the cleaning log, left-out fields and the source line)
    def review_text(self) -> str:
        return _render(self, review=True)

    def to_json(self) -> dict:
        return {
            "card_id": self.card_id, "museum": self.museum, "object_key": self.object_key,
            "object_number": self.object_number, "text": self.text(),
            "fields": [vars(f) | {"src": list(f.src)} for f in self.museum_fields],
            "derived": [vars(f) | {"src": list(f.src)} for f in self.derived],
            "not_in_dataset": self.not_in_dataset, "not_recorded": self.not_recorded,
            "left_out": self.left_out, "source": self.source,
        }


def _render(card: Card, review: bool) -> str:
    out = [f"[RECORD {card.card_id}]", f"Museum: {MUSEUM_FULL[card.museum]}"]
    for f in card.museum_fields:
        if f.kind == "translation":
            out.append(f"  -> English: {f.value}   [project translation, not the museum's text]")
        else:
            out.append(f"{f.label}: {f.value}")
    out += ["", "DERIVED BY THE PROJECT (not the museum's words)"]
    out += [f"{f.label}: {f.value}" for f in card.derived] or ["(nothing derived)"]
    out += [""]
    out.append("NOT IN THIS DATASET: " + (", ".join(card.not_in_dataset) or "nothing at the field level"))
    out.append("NOT RECORDED FOR THIS OBJECT: " + (", ".join(card.not_recorded) or "nothing"))
    if review:
        if card.cleaning:
            out.append("CLEANING LOG: " + "; ".join(f'{c["field"]}: {c["rule"]}' for c in card.cleaning))
        if card.left_out:
            out.append("LEFT OUT ON PURPOSE: " + "; ".join(card.left_out))
        s = card.source
        out.append(f'SOURCE: {s.get("url", "")} | {s.get("licence", "")}')
    return "\n".join(out)


# ----------------------------------------------------------------------------- cleaning
_WS = re.compile(r"\s+")


def _isnull(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))


class Cleaner:
    """Cleans one raw value and writes down every change that is not just whitespace."""

    def __init__(self, card: Card):
        self.card = card

    def __call__(self, value, field_name: str):
        if _isnull(value):
            return None
        raw = str(value)
        s = _WS.sub(" ", raw.replace(" ", " ")).strip()
        if s == "[]":
            self.card.cleaning.append({"field": field_name, "before": raw, "after": "",
                                       "rule": "empty-list marker '[]' treated as empty"})
            return None
        if s.lower() in {"", "nan", "none", "null"}:
            return None
        return s


# ----------------------------------------------------------------------------- Louvre renderers
_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50}


def roman_to_int(s: str) -> int:
    total, prev = 0, 0
    for ch in reversed(s):
        v = _ROMAN[ch]
        total += -v if v < prev else v
        prev = max(prev, v)
    return total


def _year(y: int) -> str:
    return f"{-y} BCE" if y < 0 else f"{y} CE"


def _range(a: int, b: int) -> str:
    if a < 0 and b < 0:
        return f"{-a}–{-b} BCE"
    if a > 0 and b > 0:
        return f"{a}–{b} CE"
    return f"{_year(a)}–{_year(b)}"


def _period_item(item: str):
    """'début XVIIIe dynastie' -> 'early Dynasty 18'. None when a word is unknown."""
    item = item.strip()
    unsure = item.endswith("[?]")
    if unsure:
        item = item[:-3].strip()
    prefix = ""
    first, _, rest = item.partition(" ")
    if first.lower() in LOUVRE_PERIOD_PREFIX and rest:
        prefix, item = LOUVRE_PERIOD_PREFIX[first.lower()] + " ", rest.strip()
    m = re.fullmatch(r"([IVXL]+)(?:e|er|ère)\s+dyn(?:astie|\.)?", item)
    if m:
        out = f"Dynasty {roman_to_int(m.group(1))}"
    elif item.lower() in LOUVRE_PERIOD:
        out = LOUVRE_PERIOD[item.lower()]
    else:
        return None
    out = prefix + out
    return out + " (?)" if unsure else out


_DATE_PAIR = re.compile(r"^\s*(-?\d+)\s*/\s*(-?\d+)\s*(\(\?\))?\s*(?:\((.*)\))?\s*$")
_DATE_ONE = re.compile(r"^\s*(-?\d+)\s*(\(\?\))?\s*(?:\((.*)\))?\s*$")


def render_louvre_date(text: str):
    """English rendering of the Louvre 'Date' text, or None. Numbers are the museum's own."""
    m = _DATE_PAIR.match(text)
    if m:
        a, b, q, paren = int(m[1]), int(m[2]), m[3], m[4]
        base = _range(a, b)
    else:
        m = _DATE_ONE.match(text)
        if not m:
            return None
        a, q, paren = int(m[1]), m[2], m[3]
        base = _year(a)
    extra = []
    if q:
        extra.append("uncertain")
    if paren:
        items = [_period_item(p) for p in paren.split(";")]
        if all(items):                       # one unknown word -> no translation of the bracket
            extra.append("; ".join(items))
    return base + (f" ({'; '.join(extra)})" if extra else "")


_LOC = re.compile(
    r"^(?P<wing>[^,]+), \[(?P<dept>[A-Z]+)\] Salle (?P<room>\w+)(?: - (?P<theme>[^,]+))?"
    r"(?P<study>, Galerie d'étude)?(?:, Vitrine (?P<case>.+))?$"
)


def render_louvre_location(text: str):
    if text.strip().lower() == "non exposé":
        return "Not on display"
    m = _LOC.match(text)
    if not m:
        return None
    parts = [f"{m['wing']} wing", f"room {m['room']}"]
    theme = LOUVRE_ROOM_THEME.get(m["theme"]) if m["theme"] else None
    if theme:
        parts[-1] += f" ({theme})"
    if m["study"]:
        parts.append("study gallery")
    if m["case"]:
        parts.append(f"case {m['case']}")
    return ", ".join(parts)


# ----------------------------------------------------------------------------- loading
class Sources:
    """All the files the cards are built from, loaded once."""

    def __init__(self, cfg: dict):
        p = cfg["paths"]
        self.flat = pd.read_csv(p["gold_flat"], low_memory=False, dtype={"source_key": str})
        mp = pd.read_csv(p["map_reign"])
        self.reign_map = {(int(r.museum_key), str(r.reign_text)): r for r in mp.itertuples()}
        keys = {m: set(self.flat.loc[self.flat.museum_name == m, "source_key"]) for m in MUSEUM_KEY}

        met = pd.read_csv(p["met_raw"], sep="\t", low_memory=False)
        met["_key"] = met["Object ID"].astype("Int64").astype(str)
        self.met = met[met["_key"].isin(keys["Met"])].set_index("_key")
        del met

        cle = pd.read_csv(p["cleveland_raw"], low_memory=False)
        cle["_key"] = cle["id"].astype("Int64").astype(str)
        self.cle = cle[cle["_key"].isin(keys["Cleveland"])].set_index("_key")
        del cle

        lou = pd.read_csv(p["louvre_raw"], low_memory=False)
        self.lou = lou[lou["ARK"].isin(keys["Louvre"])].set_index("ARK")

        t = pd.read_csv(p["louvre_titles"])
        self.title_en = dict(zip(t["title_fr"].astype(str).str.strip(), t["title_en"].astype(str).str.strip()))

        raw = {"Met": self.met, "Cleveland": self.cle, "Louvre": self.lou}
        self.fill = {}      # museum -> canonical field -> share of objects with a value
        for m, spec in CANON.items():
            df = raw[m]
            self.fill[m] = {}
            for canon, cols in spec.items():
                cols = [c for c in cols if c in df.columns]
                if not cols:
                    self.fill[m][canon] = 0.0
                    continue
                has = pd.Series(False, index=df.index)
                for c in cols:
                    s = df[c].astype(str).str.strip()
                    has |= df[c].notna() & ~s.isin(["", "[]", "nan"])
                self.fill[m][canon] = float(has.mean())
        self.data_loaded = cfg.get("louvre", {}).get("data_loaded", "")


def load_config(path: str | Path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


# ----------------------------------------------------------------------------- derived block
def _derived(flat, museum: str, src: Sources, card: Card) -> None:
    d = card.derived
    # era
    era = flat.era_name
    if _isnull(era) or era == "Undated":
        d.append(Field("Era", "not assigned (no usable date or period in the record)", "derived"))
    else:
        d.append(Field("Era", f"{era} (from the museum's date or period, matched to the project's era table)", "derived"))

    # ruler: only when one ruler is safely identified
    text_key = flat.period_text if museum == "Louvre" else flat.reign_text
    row = src.reign_map.get((MUSEUM_KEY[museum], str(text_key))) if not _isnull(text_key) else None
    if flat.ruler_is_unspecified == 1 or _isnull(flat.ruler_name):
        d.append(Field("Ruler", "none identified in the museum's text", "derived"))
    elif row is None:
        d.append(Field("Ruler", "none identified in the museum's text", "derived"))
    elif row.is_multi_ruler == 1:
        d.append(Field("Ruler", "not given as one ruler (the museum's text names more than one)", "derived"))
    elif row.match_type in RULER_BAD_MATCH:
        d.append(Field("Ruler", "none identified in the museum's text", "derived"))
    else:
        label = flat.ruler_wikidata_label if not _isnull(flat.ruler_wikidata_label) else flat.ruler_name
        q = f" ({flat.ruler_wikidata_qid})" if not _isnull(flat.ruler_wikidata_qid) else ""
        d.append(Field("Ruler", f"{label}{q}, named in the museum's text", "derived"))

    # site
    st = flat.site_match_type
    site = flat.site_text
    if _isnull(site) or site == "(no site recorded)" or st == "no site recorded":
        return
    wd = flat.site_wikidata_label if not _isnull(flat.site_wikidata_label) else None
    q = f" ({flat.site_wikidata_qid})" if not _isnull(flat.site_wikidata_qid) else ""
    if st in SITE_EXACT and wd:
        coords = ""
        if not _isnull(flat.latitude) and not _isnull(flat.longitude):
            coords = f"; {flat.latitude:g} N, {flat.longitude:g} E"
        d.append(Field("Site", f"{site} = {wd}{q}, exact match{coords}", "derived"))
    elif st in SITE_APPROX and wd:
        d.append(Field("Site", f"{site} -> {wd}{q}, approximate match (the museum names a part or variant); no coordinates given", "derived"))
    else:
        d.append(Field("Site", f"{site} (not matched to a known ancient site)", "derived"))


def _missing(card: Card, museum: str, src: Sources, recorded: set) -> None:
    for canon in CANON[museum]:
        if src.fill[museum][canon] == 0.0:
            card.not_in_dataset.append(canon)
        elif canon not in recorded:
            card.not_recorded.append(canon)


# ----------------------------------------------------------------------------- per museum
def _met(flat, src: Sources) -> Card:
    r = src.met.loc[flat.source_key]
    card = Card(f"met:{flat.source_key}", "Met", flat.source_key, str(r["Object Number"]))
    c, mf, rec = Cleaner(card), card.museum_fields, set()

    def add(label, value, canon=None, col=()):
        if value is None:
            return
        mf.append(Field(label, value, "museum", tuple(col)))
        if canon:
            rec.add(canon)

    add("Object number", c(r["Object Number"], "Object Number"), col=["Object Number"])
    add("Title", c(r["Title"], "Title"), col=["Title"])
    name = c(r["Object Name"], "Object Name")
    if name and name != c(r["Title"], "Title"):
        add("Object name", name, col=["Object Name"])
    add("Department", c(r["Department"], "Department"), col=["Department"])
    for col in ("Culture",):
        add("Culture", c(r[col], col), "culture", [col])
    tags = c(r["Tags"], "Tags")
    add("Material", c(r["Medium"], "Medium"), "material", ["Medium"])
    add("Dimensions", c(r["Dimensions"], "Dimensions"), "dimensions", ["Dimensions"])
    add("Date", c(r["Object Date"], "Object Date"), "date", ["Object Date"])
    add("Period", c(r["Period"], "Period"), col=["Period"])
    add("Dynasty", c(r["Dynasty"], "Dynasty"), col=["Dynasty"])
    add("Reign", c(r["Reign"], "Reign"), col=["Reign"])
    # place: the Met says how sure it is ("From", "Probably from", ...) in Geography Type
    parts = [c(r[k], k) for k in ("Country", "Region", "Subregion")]
    parts = [p for p in parts if p]
    wording = c(r["Geography Type"], "Geography Type")
    if parts:
        add(f'Place (the museum\'s wording: "{wording.replace("|", " / ")}")' if wording else "Place",
            "; ".join(parts), "place", ["Country", "Region", "Subregion"])
    add("Findspot", c(r["Locale"], "Locale"), "place", ["Locale"])
    add("Locus", c(r["Locus"], "Locus"), col=["Locus"])
    add("Excavation", c(r["Excavation"], "Excavation"), col=["Excavation"])
    if tags:
        card.cleaning.append({"field": "Tags", "before": tags, "after": tags.replace("|", "; "),
                              "rule": "tag separator '|' shown as '; '"})
        add("Subject tags (museum)", tags.replace("|", "; "), col=[])
    maker = c(r["Artist Display Name"], "Artist Display Name")
    if maker:
        role = c(r["Artist Role"], "Artist Role") or "Artist"
        bio = c(r["Artist Display Bio"], "Artist Display Bio")
        add(role, maker + (f" ({bio})" if bio else ""), "creator", [])   # composed
    gal = c(r["Gallery Number"], "Gallery Number")
    if gal:
        when = pd.to_datetime(c(r["Metadata Date"], "Metadata Date"), format="%m/%d/%Y %I:%M:%S %p", errors="coerce")
        stamp = f" (Met data dated {when.day} {when:%b %Y})" if not pd.isna(when) else ""
        add("On view", f"Gallery {gal}{stamp}", "on view", [])      # composed, so not a plain copy
    acc = r["AccessionYear"]
    if not _isnull(acc):
        add("Acquired", str(int(acc)), col=["AccessionYear"])
    add("Credit line", c(r["Credit Line"], "Credit Line"), "credit line", ["Credit Line"])

    _derived(flat, "Met", src, card)
    _missing(card, "Met", src, rec)
    card.source = {"url": flat.source_url, "licence": "data CC0; image public domain",
                   "credit": "The Metropolitan Museum of Art, Open Access"}
    return card


def _cle(flat, src: Sources) -> Card:
    r = src.cle.loc[flat.source_key]
    card = Card(f"cleveland:{flat.source_key}", "Cleveland", flat.source_key, str(r["accession_number"]))
    c, mf, rec = Cleaner(card), card.museum_fields, set()

    def add(label, value, canon=None, col=()):
        if value is None:
            return
        mf.append(Field(label, value, "museum", tuple(col)))
        if canon:
            rec.add(canon)

    add("Accession number", c(r["accession_number"], "accession_number"), col=["accession_number"])
    add("Title", c(r["title"], "title"), col=["title"])
    add("Type", c(r["type"], "type"), col=["type"])
    add("Collection", c(r["collection"], "collection"), col=["collection"])
    add("Department", c(r["department"], "department"), col=["department"])
    mat = c(r["technique"], "technique")
    sup = c(r["support_materials"], "support_materials")
    if _isnull(flat.medium) is False and str(flat.medium).endswith("; []"):
        card.cleaning.append({"field": "medium", "before": str(flat.medium), "after": mat or "",
                              "rule": "Gold medium had a '; []' leftover; rebuilt from the raw technique field"})
    add("Material", mat if not sup else f"{mat}; {sup}", "material", ["technique"] if not sup else [])
    add("Dimensions", c(r["measurements"], "measurements"), "dimensions", ["measurements"])
    add("Date", c(r["creation_date"], "creation_date"), "date", ["creation_date"])
    add("Culture (the museum's own combined field)", c(r["culture"], "culture"), "culture", ["culture"])
    add("Find spot", c(r["find_spot"], "find_spot"), "place", ["find_spot"])
    if c(r["culture"], "culture"):
        rec.add("place")                      # the combined field names the place
    add("Museum description", c(r["description"], "description"), "description", ["description"])
    add("Did you know (museum)", c(r["did_you_know"], "did_you_know"), col=["did_you_know"])
    add("Provenance", c(r["provenance"], "provenance"), "provenance", ["provenance"])
    add("Inscriptions", c(r["inscriptions"], "inscriptions"), "inscriptions", ["inscriptions"])
    add("Creator", c(r["creators"], "creators"), "creator", ["creators"])
    add("Current location", c(r["current_location"], "current_location"), "on view", ["current_location"])
    add("Credit line", c(r["creditline"], "creditline"), "credit line", ["creditline"])
    if c(r["exhibitions"], "exhibitions"):
        card.left_out.append("exhibitions (the museum marks old shows 'CURRENT')")

    _derived(flat, "Cleveland", src, card)
    _missing(card, "Cleveland", src, rec)
    card.source = {"url": flat.source_url, "licence": "data CC0; image CC0",
                   "credit": "Cleveland Museum of Art, Open Access"}
    return card


def _lou(flat, src: Sources) -> Card:
    r = src.lou.loc[flat.source_key]
    card = Card(f"louvre:{flat.source_key}", "Louvre", flat.source_key, str(r["Inventory number"]))
    c, mf, rec = Cleaner(card), card.museum_fields, set()

    def add(label, value, canon=None, col=(), kind="museum"):
        if value is None:
            return
        mf.append(Field(label, value, kind, tuple(col)))
        if canon:
            rec.add(canon)

    add("Inventory number", c(r["Inventory number"], "Inventory number"), col=["Inventory number"])
    add("Department", c(r["Collection"], "Collection"), col=["Collection"])
    title = c(r["Object name/Title"], "Object name/Title")
    add("Title (museum, French)", title, col=["Object name/Title"])
    en = src.title_en.get(title) if title else None
    if en and en != title:
        add("Title (English)", en, kind="translation")
    date = c(r["Date"], "Date")
    add("Date (museum's text)", date, "date", ["Date"])
    if date:
        rendered = render_louvre_date(date)
        if rendered:
            add("Date (English)", rendered, kind="translation")
    add("Author", c(r["Author"], "Author"), "creator", ["Author"])
    add("Place (museum)", c(r["Geographic references / Places"], "Geographic references / Places"),
        "place", ["Geographic references / Places"])
    loc = c(r["Location"], "Location")
    add("Location (museum data)", loc, "on view", ["Location"])
    if loc:
        rendered = render_louvre_location(loc)
        if rendered:
            add("Location (English)", rendered, kind="translation")
        if src.data_loaded:
            add("Location data loaded", src.data_loaded, kind="note")

    _derived(flat, "Louvre", src, card)
    _missing(card, "Louvre", src, rec)
    card.source = {"url": flat.source_url, "licence": "Etalab Open Licence (texts)",
                   "credit": f"Musée du Louvre, collections.louvre.fr, data loaded {src.data_loaded}"}
    return card


BUILDERS = {"Met": _met, "Cleveland": _cle, "Louvre": _lou}


def build_card(flat_row, src: Sources) -> Card:
    return BUILDERS[flat_row.museum_name](flat_row, src)
