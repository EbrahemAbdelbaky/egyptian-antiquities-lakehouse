"""claimlib.py - Phase 1, step 1.9: the claim checker.

WHAT IT IS
  A function that takes an ANSWER (text) and the CARD(S) the answer was written from, and says
  whether every checkable claim in the answer is on the card. It does not call a model and it does
  not guess: it is plain rules, so it gives the same verdict every time and you can read why.

WHAT IT CHECKS (the claims it recognises)
  numbers   every number: years (with BCE/CE), dynasty numbers, centuries, "N years old",
            dimensions, gallery and room numbers, accession numbers, coordinates.
            Allowed derivations only: a century computed from a card year, an age computed from
            a card year ("about 3,500 years old"), a rounded figure after "about" ("about 8 cm"
            for 7.5 cm), a year inside a range the card gives ("around 1470 BCE" for 1473-1458 BCE).
  words     materials, places, rulers/gods/people, periods: each one the answer uses must be on the
            card (spelling variants and French forms are folded together; "stone" is allowed when
            the card says limestone, "limestone" is not allowed when the card only says stone).
  names     any other capitalised name in the middle of a sentence must be on the card.
  topics    talking about provenance, a donor, inscriptions, a workshop, "culture", or size when the
            card has no such field, unless the answer says the record does not give it.
  display   "on display" / "in storage" must agree with the card's location data.
  hedges    (warning, not rejection) a card that says "probably" or "ca." and an answer that
            states the same fact without any hedge.
  joint     "the reign of X alone / sole / only" when the card says the reign was shared.
  evaluate  "famous", "unique", "rare", "the finest", "masterpiece" ... unless the card says so.
  domain    ordinary-word claims about use, role and setting (funerary, ritual, tomb, temple,
            priest, royal, belonged to ...) unless the card has the word or a word of its family
            (a coffin is funerary). Switchable: Checker(domain="warn") reports without rejecting.
  visual    words that describe a photo (wearing, crown, seated, blue ...): a WARNING by default,
            because the photo may show them; a draft written from the card alone, without the photo,
            should use Checker(visual="error").

WHAT IT DOES NOT CHECK (said plainly, so nobody trusts it too much)
  - It does not know whether a sentence is TRUE in the world; it only knows whether the CARD says it.
    That is the design: the assistant answers from the card, not from what it remembers.
  - It cannot compare a sentence with the pixels of a photo; "visual" words are only flagged.
  - Claims made of ordinary words outside the lists (domain, evaluative, visual) have no recogniser;
    such a sentence is counted as "unchecked" and reported. The LLM judge (Phase 5) and the 200
    hand-reviewed examples are the second and third nets.
  - Words missing from the word lists are not recognised (extend claimwords.py, or rebuild the
    lexicon from the cards: build_claim_lexicon.py).

THREE USES
  1. Phase 1: every training answer drafted by the larger model must pass, or it is thrown away.
  2. Phase 4: the live assistant runs it on its own answer and re-asks / declines on a failure.
  3. Phase 5: "automatic hallucination rate" in the evaluation = answers that fail / all answers.

HOW A VERDICT IS BUILT
  answer -> sentences -> clauses (cut at ';', 'but', 'however', 'probably' ...)
  a clause that says the record does not give something ("the record does not say ...", "you
  mentioned ...") states no fact of its own and is not checked; a name that is negated ("not
  limestone") is not checked; everything else is checked against the EVIDENCE built from the card
  (the values of its fields and derived lines, its id, its source link; never the field labels).
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import claimwords as W

CURRENT_YEAR = 2026

# ----------------------------------------------------------------------------- text folding


def fold(s: str) -> str:
    """lower case, no accents, one kind of dash and apostrophe"""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    for a, b in (("–", "-"), ("—", "-"), ("−", "-"), ("’", "'"), ("‘", "'"),
                 ("“", '"'), ("”", '"'), ("×", " x ")):
        s = s.replace(a, b)
    return s


_TOKEN = re.compile(r"[^\W_]+(?:['’][^\W_]+)?", re.UNICODE)


def norm_token(raw: str) -> str:
    t = fold(raw)
    if t.endswith("'s"):
        t = t[:-2]
    if t in W.ALIASES:
        return W.ALIASES[t]
    if len(t) > 4 and t.endswith("s") and not t.endswith(("ss", "us", "is", "os", "as")):
        t = t[:-1]
        if t in W.ALIASES:
            return W.ALIASES[t]
    return t


@dataclass
class Tok:
    raw: str
    norm: str
    start: int
    end: int


def tokenize(text: str) -> list[Tok]:
    return [Tok(m.group(0), norm_token(m.group(0)), m.start(), m.end()) for m in _TOKEN.finditer(text)]


def phrase(text: str) -> tuple:
    return tuple(t.norm for t in tokenize(text))


def stem2(t: str) -> str:
    """cruder than norm_token: 'offering', 'offers', 'offered' all become 'offer' (used for ordinary-word claims)"""
    for suf in ("ing", "ed", "es", "s"):
        if len(t) > len(suf) + 3 and t.endswith(suf):
            return t[: -len(suf)]
    return t


STOP = {norm_token(w) for w in W.STOPWORDS}
_PLACE_BLACK = {norm_token(w) for w in W.PLACE_BLACKLIST}
_MAT_OK = {norm_token(w) for w in W.DATA_MATERIAL_OK} | {norm_token(w) for w in W.MATERIALS}
SAFE = {norm_token(w) for w in W.SAFE_CAPS}

# ----------------------------------------------------------------------------- findings


@dataclass
class Finding:
    kind: str       # number year century age dynasty id material place person period name topic display hedge url
    text: str       # what the answer said
    why: str        # why it is rejected / warned
    sentence: str = ""
    level: str = "error"

    def line(self) -> str:
        tag = "REJECT" if self.level == "error" else "warn"
        return f"[{tag}] {self.kind}: '{self.text}' - {self.why}"


@dataclass
class Verdict:
    ok: bool
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    n_claims: int = 0           # claims that were recognised and checked
    n_sentences: int = 0
    n_unchecked: int = 0        # sentences with no recognised claim at all

    def reasons(self) -> list[str]:
        return [f.line() for f in self.errors + self.warnings]

    def to_dict(self) -> dict:
        return {"ok": self.ok, "n_claims": self.n_claims, "n_sentences": self.n_sentences,
                "n_unchecked": self.n_unchecked,
                "errors": [f.__dict__ for f in self.errors],
                "warnings": [f.__dict__ for f in self.warnings]}


# ----------------------------------------------------------------------------- lexicon


class Lexicon:
    """phrase (tuple of normalised tokens) -> category"""

    UNIVERSAL = {("egypt",), ("egyptian",)}

    def __init__(self):
        self.index: dict[tuple, str] = {}
        self.maxlen = 1

    def add(self, cat: str, text: str) -> None:
        ph = phrase(text)
        if not ph or ph in self.UNIVERSAL or all(t.isdigit() for t in ph):
            return
        if len(ph) == 1 and (ph[0] in STOP or len(ph[0]) < 2):
            return
        if cat == "place" and len(ph) == 1 and ph[0] in _PLACE_BLACK:
            return
        if any(ch.isdigit() for t in ph for ch in t):
            return
        if len(ph) > 5:
            return
        self.index.setdefault(ph, cat)
        self.maxlen = max(self.maxlen, len(ph))

    @classmethod
    def base(cls) -> "Lexicon":
        lx = cls()
        for cat, words in (("material", W.MATERIALS), ("period", W.PERIODS), ("person", W.DEITIES),
                           ("person", W.RULERS), ("place", W.PLACES)):
            for w in words:
                lx.add(cat, w)
        for gen in W.HYPERNYMS:
            lx.add("material", gen)
        return lx

    @classmethod
    def load(cls, path: str | Path | None) -> "Lexicon":
        lx = cls.base()
        if path and Path(path).exists():
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            for cat, items in data.items():
                if cat.startswith("_"):
                    continue
                for it in items:
                    lx.add(cat, it if isinstance(it, str) else it[0])
        return lx


# tokens of the Material fields that are not materials (colours, joining words, adjectives)
_NOT_MATERIAL = set("""and or on with over in of a the mostly remains originally traces modern plain bright dark
light pale low human animal plant organic marine ornament material ground supplementary precious cast fired
blue green red black white yellow brown grey gray pink whitish egyptian nile colour color partly probably
possibly perhaps from other various several some same one two three four five six seven eight nine ten
mounted set fragment fragments object objects piece pieces decorated decoration covered coated surface
coloured colored top bottom side sides back front inner outer upper lower large small thin thick""".split())


def lexicon_from_cards(cards_iter, min_material: int = 5) -> dict:
    """Words that really occur in the data: material words, place names, rulers.
    Returned as {category: [[phrase, count], ...]} so it can be saved and read by a person."""
    from collections import Counter
    mat, plc, rul = Counter(), Counter(), Counter()
    for c in cards_iter:
        for fl in c.get("fields", []):
            lab, val = fold(fl.get("label", "")), str(fl.get("value", ""))
            if lab.startswith("material"):
                for t in tokenize(val):
                    if len(t.norm) > 2 and not t.norm.isdigit() and t.norm not in _NOT_MATERIAL and t.norm not in STOP:
                        mat[t.norm] += 1
            if lab.startswith("place"):
                val = re.sub(r"^[^:]*:\s*", "", val) if c.get("museum") == "Louvre" else val
                for comp in re.split(r"[;,|()]", val):
                    comp = comp.strip()
                    if comp and phrase(comp):
                        plc[comp] += 1
        for fl in c.get("derived", []):
            lab, val = fold(fl.get("label", "")), str(fl.get("value", ""))
            if lab == "ruler":
                m = re.match(r"(.+?) \(Q\d+\)", val)
                if m:
                    rul[m.group(1)] += 1
            if lab == "site":
                for m in re.finditer(r"(?:^|= |-> )([^=>(]+?) \(Q\d+\)", val):
                    plc[m.group(1).strip()] += 1
                head = re.split(r" = | -> | \(not matched", val)[0].strip()
                if head:
                    plc[head] += 1
    out = {"material": [[w, n] for w, n in mat.most_common() if n >= min_material and w in _MAT_OK],
           "_material_not_used": [[w, n] for w, n in mat.most_common() if n >= min_material and w not in _MAT_OK],
           "place": [[w, n] for w, n in plc.most_common()],
           "person": [[w, n] for w, n in rul.most_common()]}
    return out


_HYPER = {phrase(k): [phrase(m) for m in v] for k, v in W.HYPERNYMS.items()}

# ----------------------------------------------------------------------------- regexes

_ERA = r"(?:B\.C\.E\.|B\.C\.E|B\.C\.|B\.C|BCE|BC|C\.E\.|C\.E|CE|A\.D\.|A\.D|AD)(?![A-Za-z])"
_YR = r"(\d{1,3}(?:,\d{3})+|\d{1,6})"
RE_YEAR_RANGE = re.compile(rf"{_YR}\s*(?:-|\u2013|\u2014|to)\s*{_YR}\s*({_ERA})")
RE_YEAR_ERA = re.compile(rf"(?<![\d.,/]){_YR}\s*({_ERA})")
RE_ERA_YEAR = re.compile(r"\b(AD|A\.D\.)\s*(\d{1,4})\b")
RE_NEG_YEAR = re.compile(r"(?<![\w.])-\s?(\d{1,4})(?!\d)")
RE_CENTURY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)\s+(century|millennium)(?:\s+({_ERA}))?", re.I)
_ORD = "|".join(sorted(W.ORDINAL_WORDS, key=len, reverse=True))
RE_CENTURY_W = re.compile(rf"\b({_ORD})\s+(century|millennium)(?:\s+({_ERA}))?", re.I)
RE_DYN_N = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\s+dynast(?:y|ies)\b", re.I)
RE_DYN_W = re.compile(rf"\b({_ORD})\s+dynast(?:y|ies)\b", re.I)
RE_DYN = re.compile(r"\bdynast(?:y|ies)\s+(\d{1,2})(?:\s*(?:-|–|,|/|and|or|to)\s*(\d{1,2}))?", re.I)
RE_DYN_R = re.compile(r"\b(?i:dynast(?:y|ies))\s+([IVXL]{1,6})\b")
RE_DYN_FR = re.compile(r"\b([IVXL]{1,6})(?:e|er|eme)?\s+dynastie", re.I)
RE_AGE = re.compile(r"(?:(about|around|roughly|approximately|nearly|almost|over|more than|at least|"
                    r"under|less than|some|circa|close to)\s+)?(\d[\d,]*)(?:\s+years?\s+(?:old|ago|of age)|-year-old)",
                    re.I)
RE_IDENT = re.compile(r"(?<![\w.])(?:[A-Z]{1,3}\s?)?\d+(?:\.\d+){2,}(?!\w)(?!\.\d)")
RE_TOKEN_ID = re.compile(r"\b[A-Za-z]{1,4}\d{2,}[A-Za-z0-9]*\b")
RE_CARD_ID = re.compile(r"\b(?:met|cleveland|louvre):[A-Za-z0-9]+", re.I)
RE_URL = re.compile(r"https?://[^\s)\]>]+", re.I)
RE_NUM = re.compile(r"(?<![\w./])(\d+(?:,\d{3})*(?:\.\d+)?(?:/\d+)?)")
RE_NUM_EV = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?(?:/\d+)?")
RE_APPROX = re.compile(W.APPROX, re.I)
RE_HEDGE = re.compile(W.HEDGES, re.I)
RE_HEDGE_MARK = re.compile(r"\(\?\)|\[\?\]|\?\)")
RE_ABSTAIN = re.compile(W.ABSTAIN, re.I)
RE_BREAK = re.compile(W.CLAUSE_BREAK, re.I)
RE_DISPLAY_POS = re.compile(r"\b(?:on (?:public )?(?:display|view)|(?:is|are|currently|now|be) (?:displayed|exhibited)|"
                            r"(?:can|could) be (?:seen|viewed|visited)|you can (?:see|visit|view) (?:it|this)|"
                            r"visitors can (?:see|view) (?:it|this))\b", re.I)
RE_DISPLAY_NEG = re.compile(r"\b(?:in storage|in the (?:museum's )?(?:storage|storerooms?|reserves?)|"
                            r"not (?:currently )?on (?:public )?(?:display|view)|off (?:display|view)|"
                            r"not (?:currently )?(?:displayed|exhibited))\b", re.I)
RE_ALONE = re.compile(W.ALONE, re.I)
_EVAL = {norm_token(w) for w in W.EVALUATIVE}
_DOMAIN = {norm_token(k): {stem2(norm_token(m)) for m in v} | {stem2(norm_token(k))} for k, v in W.DOMAIN.items()}
_VISUAL = {norm_token(w) for w in W.VISUAL}
_TOPIC_RE = {k: re.compile(v["trigger"], re.I) for k, v in W.TOPICS.items()}

UNITS = {"cm", "mm", "m", "in", "kg", "g", "year", "years", "ft", "feet", "bce", "ce", "bc", "ad"}
CTX_BEFORE = {"gallery", "room", "case", "dynasty", "no", "number", "wing", "floor", "hall", "vitrine", "salle"}
NEG_TOKENS = {"not", "no", "never", "neither", "nor", "without", "unlike", "isn't", "aren't", "wasn't",
              "weren't", "doesn't", "didn't", "don't"}


NEG_PREPS = {"from", "in", "at", "by", "to", "of", "for", "under", "with", "on", "into", "within"}


def _num_val(s: str) -> float | None:
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _roman(r: str) -> int | None:
    vals = {"I": 1, "V": 5, "X": 10, "L": 50}
    total = 0
    prev = 0
    for ch in reversed(r.upper()):
        v = vals.get(ch)
        if v is None:
            return None
        total += -v if v < prev else v
        prev = max(prev, v)
    return total or None


def _era(e: str) -> str:
    return "BCE" if e.upper().replace(".", "").startswith("B") else "CE"


# ----------------------------------------------------------------------------- evidence


class Evidence:
    """Everything a card allows an answer to say. Built from the values of the fields and the
    derived lines, the card id, the source link and any extra text (for example a photo credit).
    Field LABELS are not evidence: the label 'Material' does not say what the material is."""

    def __init__(self, cards, extra=()):
        if isinstance(cards, dict):
            cards = [cards]
        self.cards = list(cards)
        values, labels = [], []
        self.hedged_places: set = set()
        self.hedged_nums: set = set()
        num_hedged: set = set()   # numbers seen in a hedged value ("ca. 1473", "Probably Thebes ... 1391-1353")
        num_plain: set = set()    # numbers seen in a value with no hedge: a firm statement of the same number elsewhere on the card
        self.display: set = set()
        self.not_listed: set = set()
        for c in self.cards:
            for fl in list(c.get("fields", [])) + list(c.get("derived", [])):
                v = str(fl.get("value", ""))
                values.append(v)
                labels.append(fold(fl.get("label", "")))
                lab = fold(fl.get("label", ""))
                if lab.startswith("place") and re.search(r"probabl|possibl|presum|said to|formerly|perhaps", lab):
                    for comp in re.split(r"[;,|()]", v):
                        if phrase(comp):
                            self.hedged_places.add(phrase(comp))
                is_hedged = bool(re.search(r"uncertain|\(\?\)|\[\?\]|or later|or earlier|possibly|probably|perhaps|attributed|"
                                           r"\bca\.|\bcirca\b|\babout\b", fold(v)))
                for m in RE_NUM_EV.finditer(v):
                    n = _num_val(m.group(0))
                    if n is not None:
                        (num_hedged if is_hedged else num_plain).add(n)
                # display
                if lab.startswith("on view") or lab.startswith("current location"):
                    self.display.add("on")
                if lab.startswith("location (english)") and "not on display" in fold(v):
                    self.display.add("off")
                if lab.startswith("location (museum data)"):
                    self.display.add("off" if "non expose" in fold(v) else "on")
            for k in ("card_id", "object_number"):
                if c.get(k):
                    values.append(str(c[k]))
            m = re.search(r"^Museum: (.+)$", c.get("text", ""), re.M)   # the museum's name is on the card, in its header
            if m:
                values.append(m.group(1))
            src = c.get("source") or {}
            if src.get("url"):
                values.append(src["url"])
            self.not_listed |= {fold(x) for x in c.get("not_in_dataset", []) + c.get("not_recorded", [])}
        self.hedged_nums = num_hedged - num_plain   # hedged everywhere it appears
        values += [str(x) for x in extra]
        self.values = values
        self.labels = labels
        acq_vals = []
        for card in self.cards:
            for fl in card.get("fields", []):
                lab = fold(fl.get("label", ""))
                if lab.startswith(("credit line", "provenance", "acquired")):
                    acq_vals.append(str(fl.get("value", "")))
        self.acq_tokens = {t.norm for v_ in acq_vals for t in tokenize(v_)}
        self.label_tokens = {t.norm for l in labels for t in tokenize(l)}
        self.text_fold = fold(" | ".join(values))
        toks = [[t.norm for t in tokenize(v)] for v in values]
        # French material/place words are folded by ALIASES; add a few two-word French phrases
        self.padded = " | " + " | ".join(" ".join(t) for t in toks) + " | "
        self.token_set = {t for ts in toks for t in ts}
        # numbers
        self.floats: set = set()
        self.fractions: set = set()
        for v in values:
            for m in RE_NUM_EV.finditer(v):
                s = m.group(0)
                if "/" in s:
                    self.fractions.add(s)
                else:
                    self.floats.add(float(s.replace(",", "")))
        # years with era, ranges, dynasties
        self.year_pairs: set = set()
        self.year_ranges: list = []
        self.dynasties: set = set()
        for v in values:
            for m in RE_YEAR_RANGE.finditer(v):
                era = _era(m.group(3))
                a, b = int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))
                self.year_pairs |= {(a, era), (b, era)}
                self.year_ranges.append((era, min(a, b), max(a, b)))
            for m in RE_YEAR_ERA.finditer(v):
                self.year_pairs.add((int(m.group(1).replace(",", "")), _era(m.group(2))))
            for m in RE_ERA_YEAR.finditer(v):
                self.year_pairs.add((int(m.group(2)), _era(m.group(1))))
            for m in RE_NEG_YEAR.finditer(v):
                self.year_pairs.add((int(m.group(1)), "BCE"))
            for m in RE_DYN.finditer(v):
                a = int(m.group(1))
                b = int(m.group(2)) if m.group(2) else a
                self.dynasties |= set(range(min(a, b), max(a, b) + 1))
            for m in RE_DYN_N.finditer(v):
                self.dynasties.add(int(m.group(1)))
            for m in RE_DYN_W.finditer(v):
                self.dynasties.add(W.ORDINAL_WORDS[m.group(1).lower()])
            for m in RE_DYN_R.finditer(v):
                r = _roman(m.group(1))
                if r:
                    self.dynasties.add(r)
            for m in RE_DYN_FR.finditer(v):
                r = _roman(m.group(1))
                if r:
                    self.dynasties.add(r)
        self.centuries: set = {(math.ceil(n / 100), e) for n, e in self.year_pairs if n > 0}
        self.millennia: set = {(math.ceil(n / 1000), e) for n, e in self.year_pairs if n > 0}
        # a century or millennium the museum itself writes ("4th century CE")
        for v in values:
            for rx in (RE_CENTURY, RE_CENTURY_W):
                for m in rx.finditer(v):
                    n = int(m.group(1)) if m.group(1).isdigit() else W.ORDINAL_WORDS[m.group(1).lower()]
                    pool = self.centuries if m.group(2).lower() == "century" else self.millennia
                    for e in ([_era(m.group(3))] if m.group(3) else ["BCE", "CE"]):
                        pool.add((n, e))
        self.ages = [CURRENT_YEAR + n if e == "BCE" else CURRENT_YEAR - n for n, e in self.year_pairs]
        # which topics exist on the card
        self.joint = any(re.search(r"\bjoint\b|co-?regen|more than one|not given as one ruler", fold(v)) for v in values)
        self.stems = {stem2(t) for t in self.token_set | self.label_tokens}
        self.has_topic = {}
        for k, spec in W.TOPICS.items():
            keys = spec["label_keys"]
            present = any(any(l.startswith(key) for key in keys) for l in labels)
            self.has_topic[k] = present

    def has(self, ph: tuple) -> bool:
        return (" " + " ".join(ph) + " ") in self.padded

    def supports_material(self, ph: tuple) -> bool:
        if self.has(ph):
            return True
        return any(self.has(m) for m in _HYPER.get(ph, []))

    def supports_event(self, kind: str) -> bool:
        # gifts and purchases are only supported by the credit line / provenance / acquisition fields,
        # never by free text ("the god's gift of life" does not mean the object was a gift)
        pool = (self.token_set | self.label_tokens) if kind == "find" else self.acq_tokens
        return any(norm_token(w) in pool for w in W.EVENT_SUPPORT[kind])

    def has_float(self, n: float) -> bool:
        return any(abs(n - e) < 1e-9 for e in self.floats)


# ----------------------------------------------------------------------------- sentences and clauses

_ABBREV = re.compile(r"(?:\bca|\bc|\bapprox|\bSt|\bDr|\bMr|\bMrs|\bMs|\bNo|\bvs|\be\.g|\bi\.e|\betc|\bcf|"
                     r"\bB\.C|\bA\.D|\bB\.C\.E|\bC\.E|\bfig)\.$")


@dataclass
class Clause:
    text: str
    first: bool          # first clause of its sentence
    sentence: str
    abstain: bool = False


def split_sentences(text: str) -> list[str]:
    out: list[str] = []
    for block in re.split(r"[\r\n]+|(?:^|\s)[-*•]\s+", text):
        block = block.strip()
        if not block:
            continue
        parts = re.split(r"(?<=[.!?])\s+", block)
        for p in parts:
            if out and _ABBREV.search(out[-1]) and not out[-1].endswith(("...",)):
                out[-1] += " " + p
            else:
                out.append(p)
    return [s for s in (x.strip() for x in out) if s]


def split_clauses(sentence: str) -> list[Clause]:
    pieces, last = [], 0
    for m in RE_BREAK.finditer(sentence):
        if m.start() > last:
            pieces.append(sentence[last:m.start()])
        last = m.start() if m.group(0)[0].isalpha() else m.end()
    pieces.append(sentence[last:])
    out = []
    for i, p in enumerate(pieces):
        if p.strip(" ,:;-"):
            out.append(Clause(p, i == 0, sentence, bool(RE_ABSTAIN.search(fold(p)))))
    return out or [Clause(sentence, True, sentence, False)]


# ----------------------------------------------------------------------------- the checker


class Checker:
    def __init__(self, lexicon: Lexicon | None = None, domain: str = "error", visual: str = "warn",
                 evaluative: str = "error"):
        """domain    - ordinary-word claims about use, role and setting (funerary, ritual, tomb, priest ...)
        visual    - words that describe what a photo shows (wearing, crown, blue ...)
        evaluative- "famous", "unique", "the finest" ...
        Each can be "error" (the answer is rejected), "warn" (reported, not rejected) or "off".
        A draft written from the card alone, without the photo, should use visual="error"."""
        self.lex = lexicon or Lexicon.base()
        self.mode = {"domain": domain, "visual": visual, "evaluative": evaluative}

    # -- public ------------------------------------------------------------------------------
    def check(self, answer: str, cards, extra_evidence=()) -> Verdict:
        cards = [] if cards is None else cards
        return self.check_ev(answer, Evidence(cards, extra_evidence))

    def check_ev(self, answer: str, ev: "Evidence") -> Verdict:
        """same as check(), for an Evidence you built once and reuse (many answers, one card)"""
        v = Verdict(ok=True)
        # links and card ids: must be the card's own
        text = answer or ""
        for m in RE_URL.finditer(text):
            u = m.group(0).rstrip(".,;")
            v.n_claims += 1
            if fold(u) not in ev.text_fold:
                v.errors.append(Finding("url", u, "this link is not the card's source link", text))
        text = RE_URL.sub(" ", text)
        sentences = split_sentences(text)
        v.n_sentences = len(sentences)
        for s in sentences:
            claims_before = v.n_claims
            for cl in split_clauses(s):
                if cl.abstain:
                    continue
                self._clause(cl, ev, v)
            if v.n_claims == claims_before:
                v.n_unchecked += 1
        seen, uniq = set(), []
        for f in v.warnings:
            key = (f.kind, f.text)
            if key not in seen:
                seen.add(key)
                uniq.append(f)
        v.warnings = uniq
        seen, uniq = set(), []
        for f in v.errors:
            key = (f.kind, f.text)
            if key not in seen:
                seen.add(key)
                uniq.append(f)
        v.errors = uniq
        v.ok = not v.errors
        return v

    # -- one clause ----------------------------------------------------------------------------
    def _clause(self, cl: Clause, ev: Evidence, v: Verdict) -> None:
        s = cl.text
        used = [False] * len(s)

        def take(m):
            for i in range(m.start(), m.end()):
                used[i] = True

        def free(m) -> bool:
            return not any(used[m.start():m.end()])

        def negated_before(pos: int) -> bool:
            before = fold(s[max(0, pos - 32):pos]).split()
            if not before:
                return False
            if before[-1] in NEG_TOKENS or (len(before) > 1 and before[-2] in NEG_TOKENS) \
                    or (len(before) > 1 and " ".join(before[-2:]) in ("rather than", "instead of")):
                return True
            # "not from the Louvre", "not in the Met": a negation, then a preposition and an article, then the name
            i = len(before) - 1
            while i >= 0 and before[i] in ("the", "a", "an"):
                i -= 1
            if i >= 0 and before[i] in NEG_PREPS:
                i -= 1
                return i >= 0 and before[i] in NEG_TOKENS
            return False

        def approx_before(pos: int) -> bool:
            return bool(RE_APPROX.search(s[max(0, pos - 28):pos]))

        def hedge_in_clause() -> bool:
            # a hedge anywhere in the same sentence counts ("... 332 BCE–395 CE (Ptolemaic period (?); Roman period)")
            return bool(RE_HEDGE.search(s) or RE_HEDGE_MARK.search(s) or RE_HEDGE.search(cl.sentence) or RE_HEDGE_MARK.search(cl.sentence))

        def err(kind, text, why):
            v.errors.append(Finding(kind, text, why, cl.sentence))

        def warn(kind, text, why):
            v.warnings.append(Finding(kind, text, why, cl.sentence, "warning"))

        # 1. card ids and identifiers -------------------------------------------------------
        for m in RE_CARD_ID.finditer(s):
            take(m)
            v.n_claims += 1
            if fold(m.group(0)) not in ev.text_fold:
                err("id", m.group(0), "this record id is not the card's")
        for m in list(RE_IDENT.finditer(s)) + list(RE_TOKEN_ID.finditer(s)):
            if not free(m):
                continue
            take(m)
            v.n_claims += 1
            if negated_before(m.start()):
                continue
            if fold(m.group(0)) not in ev.text_fold and fold(m.group(0).replace(" ", "")) not in ev.text_fold.replace(" ", ""):
                err("id", m.group(0), "this number/identifier is not on the card")

        # 2. years with an era ------------------------------------------------------------------
        for m in RE_YEAR_RANGE.finditer(s):
            if not free(m):
                continue
            take(m)
            era = _era(m.group(3))
            a, b = int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))
            ap = approx_before(m.start())
            for n in (a, b):
                self._year(n, era, ap, ev, v, cl, m.group(0), negated_before(m.start()), hedge_in_clause())
        for m in list(RE_YEAR_ERA.finditer(s)) + list(RE_ERA_YEAR.finditer(s)):
            if not free(m):
                continue
            take(m)
            if m.re is RE_ERA_YEAR:
                n, era = int(m.group(2)), _era(m.group(1))
            else:
                n, era = int(m.group(1).replace(",", "")), _era(m.group(2))
            self._year(n, era, approx_before(m.start()), ev, v, cl, m.group(0), negated_before(m.start()),
                       hedge_in_clause())

        # 3. centuries and millennia -------------------------------------------------------------
        for rx in (RE_CENTURY, RE_CENTURY_W):
            for m in rx.finditer(s):
                if not free(m):
                    continue
                take(m)
                v.n_claims += 1
                n = int(m.group(1)) if m.group(1).isdigit() else W.ORDINAL_WORDS[m.group(1).lower()]
                kind = m.group(2).lower()
                era = _era(m.group(3)) if m.group(3) else None
                pool = ev.centuries if kind == "century" else ev.millennia
                ok = ((n, era) in pool) if era else any(c == n for c, _ in pool)
                if not ok and not negated_before(m.start()):
                    err("century", m.group(0), f"no year on the card falls in this {kind}")

        # 4. dynasties ---------------------------------------------------------------------------
        def dyn(n: int, text: str, pos: int):
            v.n_claims += 1
            if n not in ev.dynasties and not negated_before(pos):
                err("dynasty", text, f"the card does not give Dynasty {n}")

        for m in RE_DYN_N.finditer(s):
            take(m); dyn(int(m.group(1)), m.group(0), m.start())
        for m in RE_DYN_W.finditer(s):
            take(m); dyn(W.ORDINAL_WORDS[m.group(1).lower()], m.group(0), m.start())
        for m in RE_DYN.finditer(s):
            if not free(m):
                continue
            take(m)
            a = int(m.group(1))
            b = int(m.group(2)) if m.group(2) else a
            for n in sorted({a, b}):
                dyn(n, m.group(0), m.start())
        for rx in (RE_DYN_R, RE_DYN_FR):
            for m in rx.finditer(s):
                if free(m) and _roman(m.group(1)):
                    take(m); dyn(_roman(m.group(1)), m.group(0), m.start())

        # 5. ages ("about 3,500 years old") ------------------------------------------------------
        for m in RE_AGE.finditer(s):
            if not free(m):
                continue
            take(m)
            v.n_claims += 1
            val = _num_val(m.group(2))
            if val is None or negated_before(m.start()):
                continue
            if fold(m.group(0)) in ev.text_fold:
                continue  # the museum's own words ("nearly 50 years old" in a Cleveland description)
            q = (m.group(1) or "").lower()
            if not ev.ages:
                err("age", m.group(0), "the card gives no dated year, so no age can be worked out")
                continue
            lo, hi = min(ev.ages), max(ev.ages)
            tol = max(150.0, 0.06 * hi)
            if q in ("over", "more than", "at least"):
                ok = val <= hi + tol
            elif q in ("under", "less than"):
                ok = val >= lo - tol
            else:
                ok = lo - tol <= val <= hi + tol
            if not ok:
                err("age", m.group(0), f"the card's dates make it about {lo:,}-{hi:,} years old")

        # 6. every other number ------------------------------------------------------------------
        toks_all = tokenize(s)
        for m in RE_NUM.finditer(s):
            if not free(m):
                continue
            take(m)
            raw = m.group(1)
            nxt = next((t.norm for t in toks_all if t.start >= m.end()), "")
            prv = [t.norm for t in toks_all if t.end <= m.start()]
            prv = prv[-1] if prv else ""
            ctx = nxt in UNITS or prv in CTX_BEFORE
            if "/" in raw:
                v.n_claims += 1
                if raw not in ev.fractions and raw not in ev.text_fold and not negated_before(m.start()):
                    err("number", raw, "this fraction is not on the card")
                continue
            val = _num_val(raw)
            if val is None:
                continue
            if val == int(val) and val <= 10 and not ctx and "." not in raw:
                continue  # a small count ("2 photos") is not a fact about the object
            v.n_claims += 1
            if negated_before(m.start()):
                continue
            if ev.has_float(val):
                if val in ev.hedged_nums and not hedge_in_clause() and ev.has_float(val):
                    pass
                continue
            if ctx and approx_before(m.start()) and any(abs(val - e) <= 0.5 for e in ev.floats):
                continue
            err("number", raw, "this number is not on the card")

        # 7. words from the lexicon ----------------------------------------------------------------
        toks = tokenize(s)
        covered = [False] * len(toks)
        flagged = [False] * len(toks)
        person_hit = False
        i = 0
        while i < len(toks):
            hit = None
            for n in range(min(self.lex.maxlen, len(toks) - i), 0, -1):
                ph = tuple(t.norm for t in toks[i:i + n])
                cat = self.lex.index.get(ph)
                if cat:
                    hit = (n, ph, cat)
                    break
            if not hit:
                i += 1
                continue
            n, ph, cat = hit
            person_hit = person_hit or cat == "person"
            for j in range(i, i + n):
                covered[j] = True
            text = s[toks[i].start:toks[i + n - 1].end]
            pos = toks[i].start
            i += n
            if any(used[toks[j].start] for j in range(i - n, i)):
                continue  # inside a number pattern already handled
            v.n_claims += 1
            if negated_before(pos):
                continue
            ok = ev.supports_material(ph) if cat == "material" else ev.has(ph)
            if not ok:
                for j in range(i - n, i):
                    flagged[j] = True
                err(cat, text, f"'{text}' is not on the card")
            elif cat == "place" and ph in ev.hedged_places and not hedge_in_clause():
                warn("hedge", text, "the museum words this place with a hedge (probably / possibly ...); the answer states it flatly")

        # 7b. what happened to the object: found / given / bought ------------------------------------
        for k, t in enumerate(toks):
            kind = W.EVENT_WORDS.get(t.norm)
            if not kind or used[t.start] or negated_before(t.start):
                continue
            if k > 0 and toks[k - 1].norm in ("i", "we", "you", "be", "can", "could", "may", "will", "would", "might"):
                continue  # "I found a record", "can be found in Gallery 116": not a claim about the object's discovery
            v.n_claims += 1
            if t.norm not in ev.token_set and not ev.supports_event(kind):
                err("event", t.raw, f"the card does not say it was {t.raw} (no word of that kind on the card)")

        # 7c. a shared reign described as one ruler's alone ---------------------------------------------
        alone = [m for m in RE_ALONE.finditer(s)
                 if fold(m.group(0)) not in ev.text_fold
                 and not (set(fold(s[:m.start()]).split()) & NEG_TOKENS)]   # not the museum's own word, not "no single ruler"
        if ev.joint and alone and (person_hit or re.search(r"\b(?:reign|ruler|king|queen|pharaoh|ruled)\b", fold(s))):
            v.n_claims += 1
            err("joint", alone[0].group(0), "the card says the reign was shared (joint / more than one ruler)")

        # 7d. evaluative words, ordinary-word claims about use and setting, words about what a photo shows ------
        for k, t in enumerate(toks):
            if used[t.start] or negated_before(t.start):
                continue
            if t.norm in _EVAL:
                kind, fam = "evaluative", {stem2(t.norm)}
            elif t.norm in _DOMAIN:
                kind, fam = "domain", _DOMAIN[t.norm]
            elif t.norm in _VISUAL:
                kind, fam = "visual", {stem2(t.norm)}
            else:
                continue
            mode = self.mode[kind]
            if mode == "off":
                continue
            v.n_claims += 1
            if fam & ev.stems:
                continue
            if mode == "error":
                err(kind, t.raw, f"'{t.raw}' is not something the card says")
            else:
                warn(kind, t.raw, f"'{t.raw}' is not something the card says (a photo may show it)" if kind == "visual"
                     else f"'{t.raw}' is not something the card says")

        # 8. other capitalised names ------------------------------------------------------------------
        def negated_chain(k: int) -> bool:
            """'not from the Cleveland Museum of Art': the negation stands before the first word of the name"""
            j = k
            while j > 0:
                p = toks[j - 1]
                if p.raw[:1].isupper() and p.norm not in STOP:
                    j -= 1
                elif p.norm in ("of", "de", "du", "des", "la", "le") and j > 1 and toks[j - 2].raw[:1].isupper():
                    j -= 2
                else:
                    break
            return j != k and negated_before(toks[j].start)

        bad: list[Tok] = []
        for k, t in enumerate(toks):
            if covered[k] or used[t.start] or t.raw.isdigit():
                continue
            raw = t.raw
            if not (raw[0].isupper() and len(raw) > 1):
                continue
            if raw == "I" or re.fullmatch(r"I['’](?:ll|d|m|ve)", raw) or t.norm in STOP or t.norm in SAFE:
                continue
            if k > 0 and flagged[k - 1] and re.fullmatch(r"[IVXL]{1,6}", raw):
                continue  # the numeral of a ruler already rejected
            before = s[:t.start].rstrip()
            if before == "":
                initial = cl.first
            else:
                initial = before[-1] in ":;-–—•*([\"'“‘>!?." and not _ABBREV.search(before)
            if initial and not raw.isupper():
                continue
            if raw.isupper() and len(raw) > 3 and not initial and all(c.isalpha() for c in raw) and t.norm in ev.token_set:
                continue
            if t.norm in ev.token_set or t.norm in ev.label_tokens:
                continue
            if negated_before(t.start) or negated_chain(k):
                continue
            bad.append(t)
        # group neighbours into one finding
        groups: list[list[Tok]] = []
        for t in bad:
            if groups and s[groups[-1][-1].end:t.start].strip() == "":
                groups[-1].append(t)
            else:
                groups.append([t])
        for g in groups:
            text = s[g[0].start:g[-1].end]
            v.n_claims += 1
            err("name", text, "this name is not on the card")

        # 9. topics the card has no field for -----------------------------------------------------------
        for topic, rx in _TOPIC_RE.items():
            if ev.has_topic.get(topic):
                continue
            for m in rx.finditer(fold(s)):
                if (" " + m.group(0) + " ") in ev.padded or m.group(0) in ev.text_fold:
                    continue
                if negated_before(m.start()):
                    continue
                v.n_claims += 1
                err("topic", m.group(0), f"the card has no '{topic}' field, so the answer cannot say this")
                break

        # 10. display -------------------------------------------------------------------------------------
        fs = s
        pos = RE_DISPLAY_POS.search(fs)
        neg = RE_DISPLAY_NEG.search(fs)
        # a long phrase the museum itself wrote ("can be seen") is the museum's claim, not ours;
        # but "on display"/"on view" are the fields' own wording and are checked against the field
        plain = {"on display", "on view", "on public display", "on public view", "not on display", "not on view"}
        if neg and fold(neg.group(0)) in ev.text_fold and fold(neg.group(0)) not in plain:
            neg = None
        if pos and fold(pos.group(0)) in ev.text_fold and fold(pos.group(0)) not in plain:
            pos = None
        if neg:
            v.n_claims += 1
            if "off" not in ev.display:
                err("display", neg.group(0), "the card does not say the object is off display"
                    if not ev.display else "the card says the object is on display")
        elif pos and not negated_before(pos.start()):
            v.n_claims += 1
            if "on" not in ev.display:
                err("display", pos.group(0), "the card does not say the object is on display"
                    if not ev.display else "the card says the object is not on display")

    # -- one year -------------------------------------------------------------------------------
    def _year(self, n: int, era: str, approx: bool, ev: Evidence, v: Verdict, cl: Clause, text: str,
              negated: bool, hedged: bool) -> None:
        v.n_claims += 1
        if negated:
            return
        if (n, era) in ev.year_pairs:
            if float(n) in ev.hedged_nums and not hedged:
                v.warnings.append(Finding("hedge", text, "the museum words this date with a hedge (ca. / uncertain / ?); "
                                          "the answer states it flatly", cl.sentence, "warning"))
            return
        if approx and any(e == era and lo <= n <= hi for e, lo, hi in ev.year_ranges):
            return
        other = "CE" if era == "BCE" else "BCE"
        if (n, other) in ev.year_pairs:
            v.errors.append(Finding("year", text, f"the card gives {n} {other}, not {era}", cl.sentence))
        else:
            v.errors.append(Finding("year", text, "this year is not on the card", cl.sentence))


# ----------------------------------------------------------------------------- convenience

_DEFAULT: Checker | None = None


def check(answer: str, cards, extra_evidence=(), lexicon_path: str | Path | None = None) -> Verdict:
    """one-call form; builds the default checker once"""
    global _DEFAULT
    if lexicon_path is not None or _DEFAULT is None:
        _DEFAULT = Checker(Lexicon.load(lexicon_path))
    return _DEFAULT.check(answer, cards, extra_evidence)
