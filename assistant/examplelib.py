"""examplelib.py - the example generator (Phase 1, step 1.10 of the visitor-assistant plan).

What it makes
  Training / validation / test examples for the museum-visitor assistant. One example = one conversation:
  a system prompt, a user turn (the RECORDS the assistant would be given, an optional photo, the question)
  and the assistant's answer. The RECORDS block is the same card text the assistant sees at run time.

Seven kinds of example (the plan's mix, set in config.toml [examples]):
  fact 30%      one question about one thing on the card (material, date, place ...)
  explain 25%   "tell me about this object": a short guide's answer built only from the card
  photo 25%     a museum photo plus a question; the right card sits among near-miss cards
  missing 7%    the card cannot answer: "the record does not give this" (not in dataset / not recorded)
  premise 4%    the visitor states something the card contradicts: correct it politely
  nomatch 4%    nothing fits: off-topic, an object we hold no record of, a photo with no card,
                a blurred / cropped / dark photo
  followup 5%   a second question about the same object
  (missing + premise + nomatch = 15% boundary cases)

Rules the generator keeps (each one is checked again at the end and reported)
  - every card shown in an example belongs to the example's own split (no test card in a train example);
  - the answer of an example is written from its gold card(s) only, and has passed claimlib (the claim checker);
  - a draft written by a larger model is used only if it passes the same checker; otherwise the template answer stays;
  - nothing from the test split is ever exported for a larger model to see.

Everything is deterministic: the same config and seed give byte-identical files.
"""
from __future__ import annotations

import csv
import hashlib
import html as _html
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import claimlib as C
import examplefacts as X
import examplewords as W

# ----------------------------------------------------------------------------- defaults
DEFAULTS = {
    "seed": 7,
    "counts": {"train": 12000, "validation": 1500, "test": 2000},
    "mix": {"fact": 0.25, "explain": 0.22, "photo": 0.25, "missing": 0.07, "premise": 0.04, "nomatch": 0.12, "followup": 0.05},
    "museum_weights": {"Met": 0.45, "Louvre": 0.40, "Cleveland": 0.15},
    "context_sizes_text": {"1": 0.30, "2": 0.20, "3": 0.35, "4": 0.15},
    "context_sizes_photo": {"2": 0.10, "3": 0.50, "4": 0.40},
    "photo_main_share": 0.6,
    "nomatch_mix": {"offtopic": 0.10, "general": 0.05, "elsewhere": 0.10, "nomatch_photo": 0.10, "blurry": 0.10, "outside_photo": 0.55},
    "outside_photos_dir": "",
    "drafts_file": "",
    "neighbours_file": "",
    "system_prompt_file": "",
}
SPLITS = ("train", "validation", "test")
TYPES = ("fact", "explain", "photo", "missing", "premise", "nomatch", "followup")
BOUNDARY = {"missing", "premise", "nomatch"}


def merged_config(user: dict | None) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    for k, v in (user or {}).items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def largest_remainder(total: int, shares: dict[str, float]) -> dict[str, int]:
    s = sum(shares.values())
    raw = {k: total * v / s for k, v in shares.items()}
    out = {k: int(math.floor(x)) for k, x in raw.items()}
    left = total - sum(out.values())
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[:left]:
        out[k] += 1
    return out


def weighted(r: random.Random, weights: dict) -> str:
    keys = list(weights)
    return r.choices(keys, weights=[weights[k] for k in keys])[0]


# ----------------------------------------------------------------------------- the user turn (same format at run time)
def format_user_turn(card_texts: list[str], question: str, n_images: int = 0, none_text: str | None = None) -> str:
    """RECORDS block + QUESTION. Phase 4 builds the live prompt with this same function."""
    head = "<image>\n" * n_images
    body = "\n\n".join(card_texts) if card_texts else (none_text or W.NO_RECORDS_TEXT)
    return f"{head}RECORDS\n{body}\n\nQUESTION\n{question}"


# ----------------------------------------------------------------------------- data access
_NORM = re.compile(r"[^a-z0-9]+")


def title_key(museum: str, title: str) -> str:
    return museum + "|" + _NORM.sub(" ", C.fold(title or "")).strip()


_TAG_RX = re.compile(r"</?[A-Za-z][^<>]{0,40}>")


def unhtml(o):
    """'&lt;em&gt;Wedjat&lt;/em&gt; eye' -> 'Wedjat eye': the museum's text sometimes carries escaped markup"""
    if isinstance(o, str):
        if "&" in o or "<" in o:
            o = _TAG_RX.sub("", _html.unescape(o))
        return o
    if isinstance(o, list):
        return [unhtml(x) for x in o]
    if isinstance(o, dict):
        return {k: unhtml(v) for k, v in o.items()}
    return o


class CardStore:
    """cards.jsonl kept as text lines (cheap), parsed on demand; plus a small index for finding similar cards"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lines: dict[str, str] = {}
        self.museum: dict[str, str] = {}
        self.tkey: dict[str, str] = {}
        self.tokens: dict[str, tuple] = {}
        self._cache: dict[str, dict] = {}
        self.title_count: Counter = Counter()
        with open(self.path, encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                cid = d["card_id"]
                self.lines[cid] = line
                fa = X.Facts(d)
                self.museum[cid] = d["museum"]
                tk = title_key(d["museum"], fa.title)
                self.tkey[cid] = tk
                self.title_count[tk] += 1
                toks = set()
                for s in (fa.title, fa.object_name, fa.type, fa.material, fa.era, fa.period):
                    if s:
                        toks.update(w for w in _NORM.sub(" ", C.fold(s)).split() if len(w) > 2 and w not in _STOP)
                toks.add("@" + d["museum"])
                self.tokens[cid] = tuple(sorted(toks))
        self.ids = sorted(self.lines)

    def get(self, cid: str) -> dict:
        d = self._cache.get(cid)
        if d is None:
            if len(self._cache) > 4000:
                self._cache.clear()
            d = self._cache[cid] = unhtml(json.loads(self.lines[cid]))
        return d

    def facts(self, cid: str) -> X.Facts:
        return X.Facts(self.get(cid))

    def unique_title(self, cid: str) -> bool:
        return self.title_count[self.tkey[cid]] == 1 and bool(self.tkey[cid].split("|", 1)[1])


_STOP = set("the and of for with from this that are was were has have not its his her their one two three small large".split())


def load_splits(path: Path) -> dict[str, str]:
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            out[row["card_id"]] = row["split"]
    return out


def load_images(path: Path) -> dict[str, list[dict]]:
    """the photos the project may show (manifest column show = True), per card, ordered by view number"""
    out: dict[str, list[dict]] = defaultdict(list)
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if str(row.get("show", "")).strip().lower() not in ("true", "1", "yes"):
                continue
            p = row["path"]
            rel = "/".join(re.split(r"[\\/]", p)[-2:])
            out[row["card_id"]].append({
                "card_id": row["card_id"], "view_no": int(row["view_no"] or 1), "kind": row.get("kind", ""),
                "path": p, "rel": rel, "md5": row.get("md5", ""), "credit": row.get("credit", ""),
                "permalink": row.get("permalink", ""),
            })
    for v in out.values():
        v.sort(key=lambda x: x["view_no"])
    return out


# ----------------------------------------------------------------------------- finding other cards to show
class Neighbours:
    """other cards of the SAME split that look like a given card (shared rare words in title / material / era).
    Phase 2 can replace this with true nearest neighbours from the photo embeddings (neighbours_file)."""

    def __init__(self, store: CardStore, split_of: dict[str, str], df_cap: int = 250, external: dict | None = None):
        self.store, self.split_of, self.df_cap = store, split_of, df_cap
        self.external = external or {}
        self.idx: dict[str, dict[str, list[str]]] = {s: defaultdict(list) for s in SPLITS}
        self.n: Counter = Counter()
        self.by_split: dict[str, list[str]] = {s: [] for s in SPLITS}
        for cid in store.ids:
            s = split_of.get(cid)
            if s not in self.idx:
                continue
            self.n[s] += 1
            self.by_split[s].append(cid)
            for t in store.tokens[cid]:
                self.idx[s][t].append(cid)

    def near(self, cid: str, split: str, k: int, r: random.Random, avoid_titles: set[str] = frozenset()) -> list[str]:
        if k <= 0:
            return []
        pool: list[str] = []
        ext = [c for c in self.external.get(cid, []) if self.split_of.get(c) == split and c != cid]
        pool += ext[:12]
        scores: Counter = Counter()
        N = max(self.n[split], 2)
        for t in self.store.tokens[cid]:
            post = self.idx[split].get(t, [])
            n = len(post)
            if n < 2 or n > self.df_cap:
                continue
            w = math.log(N / n)
            for c in post:
                if c != cid:
                    scores[c] += w
        for c, _ in scores.most_common(24):
            if c not in pool:
                pool.append(c)
        pool = [c for c in pool if self.store.tkey[c] not in avoid_titles]
        if len(pool) > k:
            top = pool[:max(k * 3, 8)]
            return r.sample(top, k)
        out = list(pool)
        while len(out) < k:
            c = r.choice(self.by_split[split])
            if c != cid and c not in out and self.store.tkey[c] not in avoid_titles:
                out.append(c)
        return out

    def far(self, cid: str, split: str, k: int, r: random.Random) -> list[str]:
        """cards that share no word with the gold card (a different kind of object)"""
        mine = set(self.store.tokens[cid]) - {t for t in self.store.tokens[cid] if t.startswith("@")}
        out: list[str] = []
        tries = 0
        while len(out) < k and tries < 200:
            tries += 1
            c = r.choice(self.by_split[split])
            if c == cid or c in out:
                continue
            if mine & set(self.store.tokens[c]):
                continue
            out.append(c)
        return out

    def by_words(self, words: list[str], split: str, k: int, r: random.Random) -> list[str]:
        scores: Counter = Counter()
        N = max(self.n[split], 2)
        for t in words:
            post = self.idx[split].get(t, [])
            n = len(post)
            if n < 1 or n > self.df_cap * 3:
                continue
            w = math.log(N / n)
            for c in post:
                scores[c] += w
        pool = [c for c, _ in scores.most_common(12)]
        return r.sample(pool, min(k, len(pool))) if pool else []


# ----------------------------------------------------------------------------- photo degrading (applied by the data loader)
def augment_spec(kind: str, r: random.Random) -> dict:
    """a recipe, not a new file: the training data loader applies it to the museum photo (apply_augment)"""
    if kind == "blur":
        return {"type": "blur", "radius_frac": round(r.uniform(0.04, 0.07), 3)}
    if kind == "crop":
        w, h = r.uniform(0.12, 0.22), r.uniform(0.12, 0.22)
        x0, y0 = r.uniform(0, 1 - w), r.uniform(0, 1 - h)
        return {"type": "crop", "box": [round(x0, 3), round(y0, 3), round(x0 + w, 3), round(y0 + h, 3)]}
    if kind == "dark":
        return {"type": "dark", "factor": round(r.uniform(0.04, 0.09), 3)}
    raise ValueError(kind)


def apply_augment(img, spec: dict):
    """img: a PIL image. Returns a new PIL image degraded as the recipe says."""
    from PIL import Image, ImageEnhance, ImageFilter
    t = spec["type"]
    w, h = img.size
    if t == "blur":
        return img.filter(ImageFilter.GaussianBlur(radius=max(2.0, spec["radius_frac"] * min(w, h))))
    if t == "crop":
        x0, y0, x1, y1 = spec["box"]
        box = (int(x0 * w), int(y0 * h), max(int(x0 * w) + 8, int(x1 * w)), max(int(y0 * h) + 8, int(y1 * h)))
        return img.crop(box).resize((w, h), Image.BICUBIC)
    if t == "dark":
        return ImageEnhance.Brightness(img).enhance(spec["factor"])
    raise ValueError(t)


# ----------------------------------------------------------------------------- the generator
class Generator:
    def __init__(self, store: CardStore, split_of: dict[str, str], images: dict[str, list[dict]], cfg: dict,
                 checker_text: C.Checker, checker_photo: C.Checker, system_prompt: str,
                 drafts: dict | None = None, outside_images: list[str] | None = None, external_neighbours: dict | None = None):
        self.store, self.split_of, self.images, self.cfg = store, split_of, images, cfg
        self.ck_text, self.ck_photo = checker_text, checker_photo
        self.system = system_prompt
        self.drafts = drafts or {}
        self.outside = outside_images or []
        self.nb = Neighbours(store, split_of, external=external_neighbours)
        self.seed = cfg["seed"]
        self.pool: dict[tuple, list[str]] = defaultdict(list)
        self.photo_pool: dict[tuple, list[str]] = defaultdict(list)
        for cid in store.ids:
            s = split_of.get(cid)
            if s in SPLITS:
                self.pool[(s, store.museum[cid])].append(cid)
                if cid in images:
                    self.photo_pool[(s, store.museum[cid])].append(cid)
        for key, lst in list(self.pool.items()) + list(self.photo_pool.items()):
            random.Random(f"{self.seed}|pool|{key}").shuffle(lst)
        self.cursor: Counter = Counter()
        self.elsewhere = self._usable_elsewhere()
        self.draft_stats: Counter = Counter()

    # ---- helpers
    def _usable_elsewhere(self) -> list[str]:
        """names of objects held elsewhere that really are absent from every card"""
        big = "\n".join(self.store.lines.values()).lower()
        out = []
        for name in W.ELSEWHERE:
            key = re.sub(r"^the\s+", "", name.lower())
            if key not in big:
                out.append(name)
        return out

    def next_card(self, split: str, museum: str, photo: bool = False) -> str | None:
        key = (split, museum)
        lst = (self.photo_pool if photo else self.pool).get(key)
        if not lst:
            return None
        ck = (photo, key)
        i = self.cursor[ck]
        self.cursor[ck] += 1
        return lst[i % len(lst)]

    def pick_museum(self, r: random.Random, split: str, photo: bool = False) -> str:
        w = {m: v for m, v in self.cfg["museum_weights"].items() if (self.photo_pool if photo else self.pool).get((split, m))}
        return weighted(r, w)

    def card_texts(self, cids: list[str]) -> list[str]:
        return [self.store.get(c)["text"] for c in cids]

    def text_context(self, r: random.Random, split: str, cid: str, k: int) -> list[str]:
        """for text questions: when the title is common (Scarab, tablet ...), sometimes keep other cards with the
        same title in the context, so the model must pick the card by the number in the question"""
        allow_dup = (not self.store.unique_title(cid)) and r.random() < 0.3
        return self.make_context(r, split, [cid], k, avoid_same_title=not allow_dup)

    def make_context(self, r: random.Random, split: str, gold: list[str], k: int, avoid_same_title: bool = True) -> list[str]:
        """gold card(s) plus near-miss cards, in a random order"""
        g = gold[0]
        avoid = {self.store.tkey[c] for c in gold} if avoid_same_title else set()
        extra = self.nb.near(g, split, max(0, k - len(gold)), r, avoid_titles=avoid)
        ids = list(gold) + [c for c in extra if c not in gold]
        r.shuffle(ids)
        return ids

    def ref(self, r: random.Random, f: X.Facts, force_number: bool, no_title: bool = False, no_number: bool = False,
            no_museum: bool = False) -> str | None:
        """how the visitor points at the object; the flags keep the question from giving away the answer
        (asking for the title while quoting it, asking for the museum while naming it ...)"""
        t, n = f.title, f.number
        mn = X.SHORT[f.museum]
        uniq = self.store.unique_title(f.id) and not force_number and bool(t)
        base = {"t": 0.40, "tm": 0.15, "tn": 0.15, "n": 0.15, "nm": 0.15} if uniq else (
            {"tn": 0.30, "tnm": 0.20, "n": 0.25, "nm": 0.25} if t else {"n": 0.5, "nm": 0.5})
        uses = {"t": ("title",), "tm": ("title", "museum"), "tn": ("title", "number"), "tnm": ("title", "number", "museum"),
                "n": ("number",), "nm": ("number", "museum")}
        flags = {"title": no_title, "number": no_number, "museum": no_museum}
        if no_number and not uniq:
            return None
        ok = {k: w for k, w in base.items() if not any(flags[u] for u in uses[k])}
        if not ok:
            return None
        kind = weighted(r, ok)
        if kind == "t":
            return f"the {X.q(t)}"
        if kind == "tm":
            return f"the {X.q(t)} at {mn}"
        if kind == "tn":
            return f"the {X.q(t)} ({n})"
        if kind == "tnm":
            return f"the {X.q(t)} ({n}) at {mn}"
        if kind == "nm":
            return f"{X.SHORT_BARE[f.museum]} object {n}"
        return f"object {n}"

    def question(self, r, topic: str, obj: str, found: bool = False) -> str:
        qs = W.QUESTIONS[topic]
        if topic == "place" and found:
            qs = [x for x in qs if "found" in x] or qs
        elif topic == "place":
            qs = [x for x in qs if "found" not in x] or qs
        s = r.choice(qs).format(obj=obj)
        if r.random() < 0.08:
            s = s[:1].lower() + s[1:]
        if r.random() < 0.10:
            s += r.choice(W.POLITE_TAIL)
        return s

    def topic_for(self, r, f: X.Facts, exclude: set[str] = frozenset()) -> str | None:
        cands = [t for t in X.available_topics(f) if t not in exclude]
        if not cands:
            return None
        return weighted(r, {t: X.TOPIC_WEIGHT[t] for t in cands})

    def ctx_size(self, r, photo: bool) -> int:
        return int(weighted(r, self.cfg["context_sizes_photo" if photo else "context_sizes_text"]))

    def image_for(self, r, cid: str, augment: dict | None = None) -> dict:
        rows = self.images[cid]
        mains = [x for x in rows if x["kind"] == "main"] or rows
        extras = [x for x in rows if x["kind"] != "main"]
        row = r.choice(mains) if (not extras or r.random() < self.cfg["photo_main_share"]) else r.choice(extras)
        out = dict(row)
        out["augment"] = augment
        return out

    # ---- building one example
    def _base(self, ex_id, split, typ, sub, museum, gold, shown, images, turns, system=True, meta=None):
        msgs = [{"role": "system", "content": self.system}]
        train_on = []
        for t in turns:
            msgs.append({"role": "user", "content": t["user"]})
            msgs.append({"role": "assistant", "content": X.tidy(t["assistant"])})
            train_on.append(len(msgs) - 1)
        return {
            "id": ex_id, "split": split, "type": typ, "subtype": sub, "boundary": typ in BOUNDARY,
            "museum": museum, "gold": list(gold), "card_ids": list(shown),
            "images": images, "messages": msgs, "train_on": train_on, "meta": meta or {},
        }

    def check(self, ex: dict, extra: list[str] | None = None) -> tuple[bool, list[str], list[str], int]:
        """run the claim checker on every assistant turn against the gold card(s) only"""
        gold_cards = [self.store.get(c) for c in ex["gold"]]
        ck = self.ck_text
        reasons, warns, n = [], [], 0
        for i in ex["train_on"]:
            v = ck.check(ex["messages"][i]["content"], gold_cards, extra or ex["meta"].get("extra_evidence", ()))
            n += v.n_claims
            if not v.ok:
                reasons += v.reasons()
            warns += [f.line() for f in v.warnings]
        return (not reasons), reasons, warns, n

    # ---- the seven makers; each returns an example dict or None
    def make_fact(self, r, split, ex_id):
        mu = self.pick_museum(r, split)
        cid = self.next_card(split, mu)
        f = self.store.facts(cid)
        topic = self.topic_for(r, f)
        if not topic:
            return None
        k = self.ctx_size(r, False)
        ctx = self.text_context(r, split, cid, k)
        same_title = any(self.store.tkey[c] == self.store.tkey[cid] for c in ctx if c != cid)
        obj = self.ref(r, f, force_number=same_title or len(ctx) > 1 and r.random() < 0.3,
                       no_title=topic == "name", no_number=topic == "number", no_museum=topic == "museum")
        if obj is None:
            return None
        sub, covered = topic, [topic]
        two = [t for t in X.available_topics(f) if t in W.SHORT_ASK]
        if topic in W.SHORT_ASK and len(two) >= 2 and r.random() < 0.12:
            t2 = r.choice([t for t in two if t != topic and {t, topic} not in ({"date", "era"}, {"era", "dynasty"}, {"date", "dynasty"})] or [None])
            if t2 and obj:
                a1, a2 = X.fact_answer(f, topic, r), X.fact_answer(f, t2, r)
                if a1 and a2:
                    q = r.choice(W.MULTI_Q).format(a=W.SHORT_ASK[topic], b=W.SHORT_ASK[t2], obj=obj)
                    ans = a1 + " " + a2
                    sub, covered = f"multi:{topic}+{t2}", [topic, t2]
                    if len(ctx) > 1:
                        ans = f"Here is what the record for {f.ident()} says. " + ans
                    user = format_user_turn(self.card_texts(ctx), q)
                    return self._base(ex_id, split, "fact", sub, f.museum, [cid], ctx, [], [{"user": user, "assistant": ans}],
                                      meta={"covered": covered})
        found = topic == "place" and r.random() < 0.5
        q = self.question(r, topic, obj, found)
        ans = X.fact_answer(f, topic, r, ask_found=found)
        if not ans:
            return None
        if len(ctx) > 1:
            ans = f"Here is what the record for {f.ident()} says. " + ans
        user = format_user_turn(self.card_texts(ctx), q)
        return self._base(ex_id, split, "fact", topic, f.museum, [cid], ctx, [], [{"user": user, "assistant": ans}],
                          meta={"covered": covered})

    def make_explain(self, r, split, ex_id):
        mu = self.pick_museum(r, split)
        cid = self.next_card(split, mu)
        f = self.store.facts(cid)
        k = self.ctx_size(r, False)
        ctx = self.text_context(r, split, cid, k)
        same_title = any(self.store.tkey[c] == self.store.tkey[cid] for c in ctx if c != cid)
        obj = self.ref(r, f, force_number=same_title or len(ctx) > 1 and r.random() < 0.3)
        q = r.choice(W.EXPLAIN_Q).format(obj=obj)
        ans, used = X.explain_answer(f, r)
        if not ans:
            return None
        user = format_user_turn(self.card_texts(ctx), q)
        ex = self._base(ex_id, split, "explain", "overview", f.museum, [cid], ctx, [], [{"user": user, "assistant": ans}],
                        meta={"source": "template", "covered": sorted(used)})
        d = self.drafts.get(ex_id) if split != "test" else None
        if d:
            self.draft_stats["offered"] += 1
            if d.get("card_id") != cid or d.get("question") != q:
                self.draft_stats["not the same example (skipped)"] += 1
            else:
                ex2 = json.loads(json.dumps(ex))
                ex2["messages"][2]["content"] = d["answer"].strip()
                ok, reasons, warns, n = self.check(ex2)
                if ok and not warns:
                    ex2["meta"]["source"] = "draft"
                    self.draft_stats["accepted"] += 1
                    return ex2
                self.draft_stats["rejected by the checker"] += 1
        return ex

    def _photo_opener(self, r, f: X.Facts) -> str:
        return r.choice([
            f"Going by the photo, the closest record I was given is {X.POSS[f.museum]} {f.ident()}.",
            f"The record that fits this photo best is {X.POSS[f.museum]} {f.ident()}.",
        ])

    def make_photo(self, r, split, ex_id):
        mu = self.pick_museum(r, split, photo=True)
        cid = self.next_card(split, mu, photo=True)
        f = self.store.facts(cid)
        k = self.ctx_size(r, True)
        ctx = self.make_context(r, split, [cid], k)
        img = self.image_for(r, cid)
        opener = self._photo_opener(r, f)
        tail = r.choice([" A photo alone can't confirm the details, so I'm relying on the record.",
                         " These details come from the record, not from the photo.", ""])
        roll = r.random()
        if roll < 0.12:
            ms = X.missing_topics(f)
            if ms:
                canon, st = r.choice(ms)
                q = self.question(r, W.MISSING_QTOPIC[canon], r.choice(W.PHOTO_OBJ))
                body = X.missing_answer(f, canon, st, r)
                sub = "photo_missing"
                covered = [W.MISSING_QTOPIC[canon]]
            else:
                return None
        elif roll < 0.45:
            q = r.choice(W.PHOTO_ONLY)
            body, used = X.explain_answer(f, r, short=True, with_ident=False)
            sub = "overview"
            covered = sorted(used)
        else:
            topic = self.topic_for(r, f, exclude={"number", "name", "museum"})
            if not topic:
                return None
            found = topic == "place" and r.random() < 0.4
            q = self.question(r, topic, r.choice(W.PHOTO_OBJ), found)
            body = X.fact_answer(f, topic, r, ask_found=found)
            sub = topic
            covered = [topic]
        if not body:
            return None
        ans = opener + " " + body + tail
        user = format_user_turn(self.card_texts(ctx), q, n_images=1)
        return self._base(ex_id, split, "photo", sub, f.museum, [cid], ctx, [img], [{"user": user, "assistant": ans}],
                          meta={"covered": covered})

    def make_missing(self, r, split, ex_id):
        mu = self.pick_museum(r, split)
        cid = self.next_card(split, mu)
        f = self.store.facts(cid)
        k = self.ctx_size(r, False)
        ctx = self.text_context(r, split, cid, k)
        same_title = any(self.store.tkey[c] == self.store.tkey[cid] for c in ctx if c != cid)
        obj = self.ref(r, f, force_number=same_title or len(ctx) > 1 and r.random() < 0.3)
        ms = X.missing_topics(f)
        if r.random() < 0.18 or not ms:
            key = r.choice(list(W.GENERIC_MISSING))
            q = self.question(r, key, obj)
            ans = X.generic_missing_answer(f, key, r)
            sub = "generic:" + key
        else:
            canon, st = r.choice(ms)
            q = self.question(r, W.MISSING_QTOPIC[canon], obj)
            ans = X.missing_answer(f, canon, st, r)
            sub = f"{st}:{canon}"
        if len(ctx) > 1:
            ans = f"Here is what the record for {f.ident()} says. " + ans
        user = format_user_turn(self.card_texts(ctx), q)
        return self._base(ex_id, split, "missing", sub, f.museum, [cid], ctx, [], [{"user": user, "assistant": ans}])

    def make_premise(self, r, split, ex_id):
        mu = self.pick_museum(r, split)
        cid = self.next_card(split, mu)
        f = self.store.facts(cid)
        opts = X.premise_options(f)
        kind = r.choice(opts)
        res = X.premise(f, kind, r)
        if not res:
            return None
        wrong, ans = res
        k = self.ctx_size(r, False)
        ctx = self.text_context(r, split, cid, k)
        same_title = any(self.store.tkey[c] == self.store.tkey[cid] for c in ctx if c != cid)
        obj = self.ref(r, f, force_number=same_title or len(ctx) > 1 and r.random() < 0.3)
        q = r.choice(W.PREMISE_Q[kind]).format(obj=obj, Obj=X.uc1(obj), wrong=wrong)
        user = format_user_turn(self.card_texts(ctx), q)
        return self._base(ex_id, split, "premise", kind, f.museum, [cid], ctx, [], [{"user": user, "assistant": ans}],
                          meta={"wrong": wrong})

    def make_nomatch(self, r, split, ex_id):
        mix = dict(self.cfg["nomatch_mix"])
        if not self.outside:
            mix["blurry"] = mix.get("blurry", 0) + mix.pop("outside_photo", 0)
        if not self.elsewhere:
            mix["offtopic"] = mix.get("offtopic", 0) + mix.pop("elsewhere", 0)
        sub = weighted(r, mix)
        if sub in ("offtopic", "general"):
            q = r.choice(W.OFF_TOPIC if sub == "offtopic" else W.GENERAL_EGYPT)
            ans = r.choice(W.REFUSE_OFF_TOPIC if sub == "offtopic" else W.REFUSE_GENERAL)
            ctx = []
            if r.random() < 0.3:
                mu = self.pick_museum(r, split)
                ctx = [self.next_card(split, mu), self.next_card(split, self.pick_museum(r, split))][:r.choice([1, 2])]
            user = format_user_turn(self.card_texts(ctx), q)
            return self._base(ex_id, split, "nomatch", sub, None, [], ctx, [], [{"user": user, "assistant": ans}],
                              meta={"extra_evidence": [SCOPE_EVIDENCE]})
        if sub == "elsewhere":
            name = r.choice(self.elsewhere)
            q = r.choice(W.ELSEWHERE_Q).format(name=name)
            words = [w for w in _NORM.sub(" ", C.fold(name)).split() if len(w) > 2 and w not in _STOP]
            ctx = self.nb.by_words(words, split, r.choice([0, 2, 3]), r)
            tpl = r.choice(W.ELSEWHERE_WITH_CARDS if ctx else W.REFUSE_ELSEWHERE)
            ans = tpl.format(name=name, Name=X.uc1(name))
            user = format_user_turn(self.card_texts(ctx), q)
            return self._base(ex_id, split, "nomatch", sub, None, [], ctx, [], [{"user": user, "assistant": ans}],
                              meta={"extra_evidence": [name, SCOPE_EVIDENCE]})
        if sub == "outside_photo":
            pool = [p for p in self.outside if (int(hashlib.md5(p.encode("utf-8")).hexdigest()[:8], 16) % 10) in ({"train": range(0, 8), "validation": (8,), "test": (9,)}[split])] or self.outside
            path = r.choice(pool)                                       # train 80% / validation 10% / test 10% of the photos, by a fixed rule on the file path
            img = {"card_id": None, "view_no": 1, "kind": "outside", "path": path, "rel": "/".join(re.split(r"[\\/]", path)[-2:]),
                   "md5": "", "credit": "", "permalink": "", "augment": None}
            q = r.choice(W.PHOTO_ONLY)
            user = format_user_turn([], q, n_images=1, none_text=W.NO_RECORDS_PHOTO)
            return self._base(ex_id, split, "nomatch", sub, None, [], [], [img], [{"user": user, "assistant": r.choice(W.REFUSE_OUTSIDE_PHOTO)}],
                              meta={"extra_evidence": [SCOPE_EVIDENCE]})
        # photo of a real object whose card is not among the cards shown
        mu = self.pick_museum(r, split, photo=True)
        cid = self.next_card(split, mu, photo=True)
        if sub == "blurry":
            kind = weighted(r, {"blur": 0.4, "crop": 0.35, "dark": 0.25})
            img = self.image_for(r, cid, augment_spec(kind, r))
            ans = r.choice(W.REFUSE_BLURRY[kind])
            ctx = self.nb.far(cid, split, r.choice([0, 0, 2, 3]), r)
            q = r.choice(W.PHOTO_ONLY)
        else:
            kind = "nomatch"
            img = self.image_for(r, cid)
            ans = r.choice(W.REFUSE_NOMATCH_PHOTO)
            ctx = self.nb.far(cid, split, r.choice([2, 3, 3]), r)
            q = r.choice(W.PHOTO_ONLY)
        user = format_user_turn(self.card_texts(ctx), q, n_images=1, none_text=W.NO_RECORDS_PHOTO)
        return self._base(ex_id, split, "nomatch", sub, None, [], ctx, [img], [{"user": user, "assistant": ans}],
                          meta={"extra_evidence": [SCOPE_EVIDENCE], "photo_of": cid})

    def make_followup(self, r, split, ex_id):
        first = weighted(r, {"fact": 0.60, "explain": 0.20, "photo": 0.20})
        base = {"fact": self.make_fact, "explain": self.make_explain, "photo": self.make_photo}[first](r, split, ex_id)
        if not base or not base["gold"]:
            return None
        cid = base["gold"][0]
        f = self.store.facts(cid)
        used = set(base["meta"].get("covered", [])) | {base["subtype"]}
        sec = None
        if r.random() < 0.25:
            ms = X.missing_topics(f)
            if ms:
                canon, st = r.choice(ms)
                topic = W.MISSING_QTOPIC[canon]
                ans = X.missing_answer(f, canon, st, r)
                sec = ("missing:" + canon, topic, ans, False)
        if sec is None:
            topic = self.topic_for(r, f, exclude=used | {"number", "museum"})
            if not topic:
                return None
            found = topic == "place" and r.random() < 0.4
            ans = X.fact_answer(f, topic, r, ask_found=found)
            if not ans:
                return None
            sec = (topic, topic, ans, found)
        sub2, topic, ans, found = sec
        q = self.question(r, topic, r.choice(W.FOLLOW_OBJ), found)
        lead = r.choice(W.FOLLOW_LEAD)
        if lead == "Thanks. ":
            q = lead + q
        elif lead:
            q = lead + q[:1].lower() + q[1:]
        base["type"] = "followup"
        base["boundary"] = False
        base["subtype"] = f"{first}>{sub2}"
        base["messages"] += [{"role": "user", "content": q}, {"role": "assistant", "content": X.tidy(ans)}]
        base["train_on"].append(len(base["messages"]) - 1)
        base["id"] = ex_id
        return base

    MAKERS = {"fact": "make_fact", "explain": "make_explain", "photo": "make_photo", "missing": "make_missing",
              "premise": "make_premise", "nomatch": "make_nomatch", "followup": "make_followup"}

    # ---- the driver for one split
    def build_split(self, split: str, n: int):
        quota = largest_remainder(n, self.cfg["mix"])
        out, rejected = [], []
        stats = {"attempts": Counter(), "made": Counter(), "rejected": Counter(), "warnings": Counter(), "short": {}}
        for typ in TYPES:
            made, attempt = 0, 0
            limit = max(40, quota[typ] * 40)
            while made < quota[typ] and attempt < limit:
                ex_id = f"{split}-{typ}-{attempt:06d}"
                r = random.Random(f"{self.seed}|{split}|{typ}|{attempt}")
                attempt += 1
                stats["attempts"][typ] += 1
                ex = getattr(self, self.MAKERS[typ])(r, split, ex_id)
                if ex is None:
                    stats["rejected"][typ + ": could not build"] += 1
                    continue
                problems = self.structure_problems(ex, split)
                ok, reasons, warns, ncl = self.check(ex)
                if warns:
                    ok, reasons = False, reasons + warns   # a dropped hedge is a flaw in a template answer too
                if problems or not ok:
                    rejected.append({"id": ex_id, "type": typ, "problems": problems, "reasons": reasons,
                                     "answer": ex["messages"][ex["train_on"][-1]]["content"][:600], "gold": ex["gold"]})
                    stats["rejected"][typ + ": " + ("structure" if problems else "claim checker")] += 1
                    continue
                ex["check"] = {"ok": True, "n_claims": ncl, "warnings": warns}
                for w_ in warns:
                    mm = re.match(r"\[\w+\]\s+(\w+)", w_)
                    stats["warnings"][mm.group(1) if mm else "other"] += 1
                out.append(ex)
                made += 1
                stats["made"][typ] += 1
            if made < quota[typ]:
                stats["short"][typ] = (made, quota[typ])
        return out, rejected, stats

    def structure_problems(self, ex: dict, split: str) -> list[str]:
        p = []
        for c in ex["card_ids"]:
            if self.split_of.get(c) != split:
                p.append(f"card {c} is not in split {split}")
        for m in ex["messages"]:
            t = m["content"]
            if not t.strip():
                p.append("empty message")
            if re.search(r"\{[A-Za-z_]+\}|\{\}", t):
                p.append("unfilled placeholder")
            if "  " in t.replace("\n", " ") and m["role"] == "assistant":
                p.append("double space")
        n_marks = sum(m["content"].count("<image>") for m in ex["messages"] if m["role"] == "user")
        if n_marks != len(ex["images"]):
            p.append("image markers do not match the images")
        for i in ex["train_on"]:
            a = ex["messages"][i]["content"]
            if len(a) > 1400:
                p.append("answer longer than 1400 characters")
            if not a.rstrip().endswith((".", "!", "?", "”", ")")):
                p.append("answer does not end like a sentence")
        if ex["gold"] and not set(ex["gold"]) <= set(ex["card_ids"]):
            p.append("gold card missing from the shown cards")
        if not ex["gold"] and ex["type"] not in ("nomatch",):
            p.append("no gold card")
        return p


# what a scope sentence may say without a card ("the Met, Cleveland and the Louvre")
SCOPE_EVIDENCE = "The Metropolitan Museum of Art (the Met), the Cleveland Museum of Art and the Musée du Louvre (the Louvre)"


# ----------------------------------------------------------------------------- the larger-model request file
STYLE_INSTRUCTIONS = (
    "You write the reply of a friendly museum guide to an English-speaking visitor. Use ONLY the record(s) given: "
    "never add a date, material, place, ruler, name, size, owner or story that is not in the record. "
    "Keep the museum's hedges (ca., probably, uncertain, (?)). Say whose words they are ('the Met's record says ...'). "
    "Say when something is not given. Do not describe how the object looks, and do not use words such as famous, rare, "
    "unique, masterpiece, funerary or ritual unless the record uses them. Two to five sentences, plain prose, no lists."
)


def write_jsonl(path: Path, rows) -> int:
    """one JSON object per line, '\\n' line ends on every system (Windows would write '\\r\\n'), so the same examples give
    the same bytes on your computer and on Colab"""
    n = 0
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            n += 1
    return n


def export_requests(examples: list[dict], store: CardStore, path: Path) -> int:
    """the explain examples of train and validation, as requests for a larger model. Never the test split."""
    n = 0
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for ex in examples:
            if ex["split"] == "test" or ex["type"] != "explain":
                continue
            gold = ex["gold"][0]
            user = ex["messages"][1]["content"]
            q = user.split("\nQUESTION\n", 1)[1]
            f.write(json.dumps({
                "id": ex["id"], "card_id": gold, "question": q, "record": store.get(gold)["text"],
                "instructions": STYLE_INSTRUCTIONS,
            }, ensure_ascii=False) + "\n")
            n += 1
    return n


def load_drafts(path: Path) -> dict:
    """{id: {card_id, question, answer}} - the requests file with an 'answer' added to each line"""
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                d = json.loads(line)
                if d.get("answer"):
                    out[d["id"]] = d
    return out
