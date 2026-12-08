"""retrieval.py - Phase 2: finding the record(s) a visitor is asking about.

The assistant answers only from records it is shown (examplelib.format_user_turn). This file decides WHICH records to show.

  TextIndex     a BM25 index over all cards (title and object name count more) plus an exact lookup of object numbers
                ("MG 14826", "E 29800", "2021.41.1"): a number written in the question finds its card directly.
                search(question, k) -> [Hit(card_id, score, number_hit)]
  decide(...)   the records to show for a question: the best k hits, or [] only when nothing in the question matches any card.
                It does NOT refuse on a low score: short real questions ("What is a shabti?") score lower than out-of-scope ones
                ("the British Museum's Egyptian rooms"), so a score cut-off would refuse good questions (measured, D67). Saying that the
                shown records do not answer is the model's job; it is trained on "nomatch" examples for exactly this.
  Photos        the Viewer already finds the nearest collection objects of a photo (CLIP / DINOv2 fingerprints, EgyptGate for
                non-Egyptian pictures). The assistant takes those object keys and turns them into card ids (card_for_object);
                there is no second photo index here.

Nothing here needs a GPU. numpy only.
"""
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

WORD = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")
DIGIT_CHUNK = re.compile(r"\d[0-9A-Za-z.\-/\u2013\u2014]*")
STOP = set("a an the of in on at to is are was were be been it its this that these those for and or by with from as what which who whom how "
           "when where why do does did can could would should tell me about please i you we my your there here any some more one "
           "object piece item record records museum made".split())
WEIGHT = {"Title": 3.0, "Object name": 2.0}


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower().replace("’", "'")


def tokens(s: str) -> list[str]:
    out = []
    for w in WORD.findall(fold(s)):
        parts = re.split(r"[.\-/]", w)
        if len(parts) > 1:
            out.append(w)
        out += [p for p in parts if p and (p.isdigit() or len(p) >= 2)]
    return [t for t in out if t not in STOP]


MUSEUM_WORDS = {"Met": re.compile(r"\bMet\b|\bMET\b|Metropolitan|(?i:\b(?:in|at|from|of|by|the)\s+met\b)"), "Cleveland": re.compile(r"cleveland", re.I), "Louvre": re.compile(r"louvre", re.I)}


def museum_mentioned(question: str) -> str | None:
    """the museum the question names, when it names exactly one"""
    found = [m for m, rx in MUSEUM_WORDS.items() if rx.search(question)]
    return found[0] if len(found) == 1 else None


def numkey(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", fold(s))


def number_candidates(question: str) -> set[str]:
    """the keys an object number written in the question could have: '26.2.167', 'MG 14826', 'Salt n°1907', '33.1.185a, g' ..."""
    out = set()
    for m in DIGIT_CHUNK.finditer(question):
        chunk = m.group(0).rstrip(".-/\u2013\u2014")
        if not chunk:
            continue
        variants = [chunk]
        pre_words = re.findall(r"[A-Za-z]+(?:\s*[\u00b0\u00ba])?", question[max(0, m.start() - 16):m.start()])
        for j in (1, 2):
            if len(pre_words) >= j:
                variants.append("".join(pre_words[-j:]) + chunk)
        after = question[m.end():m.end() + 9]
        for pat in (r",\s?[A-Za-z]\b", r"\s[A-Za-z]{1,2}\b", r"\s\d{1,2}(?:\s[A-Za-z]{1,2}\b)?"):   # '33.1.185a, g' | 'N 2128 A' | 'N 394 4 B'
            tail = re.match(pat, after)
            if tail:
                variants += [v + tail.group(0) for v in list(variants)]
        out.update(numkey(v) for v in variants)
    return {k for k in out if len(k) >= 3}


@dataclass
class Hit:
    card_id: str
    score: float
    number_hit: bool = False


class TextIndex:
    K1, B = 1.2, 0.75
    MUSEUM_BOOST = 1.3

    def __init__(self):
        self.ids: list[str] = []
        self.museum: list[str] = []
        self.post: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self.dl: np.ndarray = np.zeros(0)
        self.idf: dict[str, float] = {}
        self.numbers: dict[str, list[int]] = {}
        self.avgdl = 1.0

    # ---- building
    @classmethod
    def build(cls, cards_path) -> "TextIndex":
        ix = cls()
        tmp: dict[str, tuple[list[int], list[float]]] = {}
        dl = []
        with open(cards_path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                c = json.loads(line)
                i = len(ix.ids)
                ix.ids.append(c["card_id"])
                ix.museum.append(c["museum"])
                tf: dict[str, float] = {}
                for fld in c.get("fields", []):
                    lab = fld.get("label", "")
                    if lab in ("Object number",):
                        continue
                    w = WEIGHT.get(lab, 1.0)
                    for t in tokens(str(fld.get("value", ""))):
                        tf[t] = tf.get(t, 0.0) + w
                for part in re.split(r"[;|]", c.get("object_number") or ""):
                    keys = {numkey(part), numkey(part.split(",")[0])}   # '33.1.185a, g' is also found as '33.1.185a'
                    for k in keys:
                        if len(k) >= 3 and i not in ix.numbers.get(k, ()):
                            ix.numbers.setdefault(k, []).append(i)
                dl.append(sum(tf.values()))
                for t, v in tf.items():
                    a = tmp.setdefault(t, ([], []))
                    a[0].append(i)
                    a[1].append(v)
        n = len(ix.ids)
        ix.dl = np.asarray(dl, dtype=np.float32)
        ix.avgdl = float(ix.dl.mean()) if n else 1.0
        for t, (d, v) in tmp.items():
            ix.post[t] = (np.asarray(d, dtype=np.int32), np.asarray(v, dtype=np.float32))
            df = len(d)
            ix.idf[t] = math.log(1 + (n - df + 0.5) / (df + 0.5))
        return ix

    # ---- searching
    # ---- spelling: a word that is not in any card is matched to the closest card words ('ahmos' -> 'ahmose', 'tutankamun' -> 'tutankhamun')
    FUZZY_MIN = 0.8

    def _buckets(self) -> dict:
        b = getattr(self, "_fz", None)
        if b is None:
            b = {}
            for t in self.post:
                if len(t) >= 4 and t.isalpha():
                    b.setdefault(t[0], []).append(t)
            self._fz = b
        return b

    def close_words(self, word: str, n: int = 2) -> list[tuple[str, float]]:
        """card words that look like `word` (a misspelling), best first, with a similarity 0-1; [] for a word the cards use, a number or a short word"""
        if word in self.post or len(word) < 4 or not word.isalpha():
            return []
        import difflib
        sm = difflib.SequenceMatcher(None, "", word, autojunk=False)
        out = []
        for t in self._buckets().get(word[0], ()):
            if abs(len(t) - len(word)) > 3:
                continue
            sm.set_seq1(t)
            if sm.real_quick_ratio() < self.FUZZY_MIN or sm.quick_ratio() < self.FUZZY_MIN:
                continue
            r = sm.ratio()
            if (t.startswith(word) or word.startswith(t)) and abs(len(t) - len(word)) <= 1:
                r = max(r, 0.9)
            if r >= self.FUZZY_MIN:
                out.append((t, r))
        if len(word) >= 5:                                        # a wrong FIRST letter or swapped letters ('lovry' -> 'ivory', 'samses' -> 'ramses'): any word within 2 edits
            have = {t for t, _ in out}
            near = [(t, r) for t, r in self._edit_close(word, 1 if out else 2) if t not in have]
            out = out + near
        out.sort(key=lambda x: (-x[1], -len(self.post[x[0]][0])))
        return out[:n]

    @staticmethod
    def _dl(a: str, b: str, cap: int = 2) -> int:
        """Damerau-Levenshtein distance (a swap of two neighbouring letters costs 1), cap+1 when it exceeds `cap`"""
        if abs(len(a) - len(b)) > cap:
            return cap + 1
        prev2, prev = None, list(range(len(b) + 1))
        for i in range(1, len(a) + 1):
            cur = [i] + [0] * len(b)
            for j in range(1, len(b) + 1):
                cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
                if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                    cur[j] = min(cur[j], prev2[j - 2] + 1)
            if min(cur) > cap:
                return cap + 1
            prev2, prev = prev, cur
        return prev[-1]

    def _edit_close(self, word: str, cap: int = 2) -> list[tuple[str, float]]:
        out = []
        for bucket in self._buckets().values():
            for t in bucket:
                if abs(len(t) - len(word)) <= cap and len(self.post[t][0]) >= 2:    # a word at least two cards use: not another typo
                    d = self._dl(word, t, cap)
                    if d <= cap:
                        out.append((t, (0.88 if len(t) == len(word) else 0.85) - 0.05 * (d - 1)))
        return out

    def search(self, question: str, k: int = 5, museum: str | None = None) -> list[Hit]:
        n = len(self.ids)
        scores = np.zeros(n, dtype=np.float32)
        terms: dict[str, float] = {}
        self.last_fixes = {}
        for t in set(tokens(question)):
            if t in self.post:
                terms[t] = max(terms.get(t, 0.0), 1.0)
                continue
            fixes = self.close_words(t)
            if fixes:
                self.last_fixes[t] = [w for w, _ in fixes]
            for w, r in fixes:
                terms[w] = max(terms.get(w, 0.0), r)
        for t, weight in terms.items():
            d, tf = self.post[t]
            norm = tf * (self.K1 + 1) / (tf + self.K1 * (1 - self.B + self.B * self.dl[d] / self.avgdl))
            scores[d] += weight * self.idf[t] * norm
        mus = museum_mentioned(question)
        if mus:   # a named museum is a hint, not a filter (a visitor can name the wrong one)
            scores[np.asarray([m == mus for m in self.museum])] *= self.MUSEUM_BOOST
        by_number = set()
        for key in number_candidates(question):
            by_number.update(self.numbers.get(key, ()))
        for i in by_number:
            scores[i] += 1000.0
        if museum:
            scores[np.asarray([m != museum for m in self.museum])] = 0.0
        top = np.argpartition(-scores, min(k, n - 1))[:k]
        top = top[np.argsort(-scores[top])]
        return [Hit(self.ids[i], float(scores[i]), i in by_number) for i in top if scores[i] > 0]


QUESTION_MARK = "\nQUESTION\n"


def question_of(example: dict) -> str:
    """the visitor's last question, cut out of the example's last user turn"""
    last_user = [m for m in example["messages"] if m["role"] == "user"][-1]["content"]
    return last_user.split(QUESTION_MARK)[-1].strip()


def first_question_of(example: dict) -> str:
    first_user = [m for m in example["messages"] if m["role"] == "user"][0]["content"]
    return first_user.split(QUESTION_MARK)[-1].strip()


def decide(index: "TextIndex", question: str, k: int = 3, museum: str | None = None, photo_card_ids: list[str] | None = None) -> list[str]:
    """card ids to show for this question (best first). A photo's nearest cards come first when the visitor sent one."""
    out: list[str] = []
    for cid in photo_card_ids or []:
        if cid not in out:
            out.append(cid)
    for h in index.search(question, k=k, museum=museum):
        if h.card_id not in out:
            out.append(h.card_id)
    return out[:k]


def cards_for_numbers(index: "TextIndex", objects: list[tuple[str, str]]) -> list[str]:
    """card ids of collection objects given as (museum, object number), the way the Viewer lists the neighbours of a photo.
    The museum may be the short name (Met, Cleveland, Louvre) or the long one ("The Metropolitan Museum of Art"); order is kept."""
    out: list[str] = []
    for museum, number in objects:
        short = next((m for m, rx in MUSEUM_WORDS.items() if rx.search(museum or "")), None)
        for key in {numkey(number), numkey(str(number).split(",")[0])}:
            for i in index.numbers.get(key, ()):
                if (short is None or index.museum[i] == short) and index.ids[i] not in out:
                    out.append(index.ids[i])
    return out


def card_for_object(museum: str, object_key: str) -> str:
    """card id of a collection object (cards are named '<museum>:<object_key>', museum in lower case: met, cleveland, louvre)"""
    return f"{museum.lower()}:{object_key}"
