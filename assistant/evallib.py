"""evallib.py - Phase 5 / step 1.11: the automatic scoring of an assistant's answers, and the statistics around it.

An answer is scored against the example it answers (examples_validation / examples_test .jsonl). Nothing here is a model:
the same answer always gets the same score, and every score can be traced to a rule.

For every example the scorer computes
  fabricated      the claim checker (claimlib) rejects the answer when the EVIDENCE is every card the model was shown
                  (+ the museums' names). A date, material, place, name ... that no shown card contains = a hallucination.
  misattributed   the answer is supported by a shown card, but not by the right one (it talked about a look-alike).
  hedge_dropped   the card says "ca." / "probably" and the answer states it flatly (a warning of the checker).
  topic hits      for the thing that was asked (material, date, size ...), how much of the card's own value is in the answer.
  id_hit          the answer names the right record (its object number, or its title when the title has 2+ words).
  behaviour       for the edge cases: a no-match question must be refused without describing any record; a missing field
                  must be reported as missing without a value; a wrong premise must be corrected with the card's value.
  success         one yes / no per example, by type (rules in PROTOCOL["success"]).
  over_refusal    refused or "the record does not give it" although the record has the answer.

Statistics: a cluster bootstrap (the examples of one object are resampled together) gives a 95% interval for every rate;
two systems on the same questions are compared with a paired bootstrap of the difference.

Honest limits (also in the protocol): topic hits compare words and numbers with the card's value, so a correct answer in
unusual words can be marked low; the claim checker cannot see a photo; fluency and helpfulness are left to the judge rubric
(PROTOCOL["judge"]) and to the 200 hand-reviewed examples.
"""
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

import numpy as np

import claimlib as C
import examplefacts as X
import examplelib as E

# ----------------------------------------------------------------------------- the protocol (frozen: its hash goes in the ledger)
PROTOCOL = {
    "version": "1.0",
    "frozen_on": "2026-12-07",
    "questions_file": "examples_{split}.jsonl (data version recorded with every run)",
    "generation": {"temperature": 0, "max_new_tokens": 320, "prompt": "the example's messages up to its last user turn (a follow-up keeps its first answer)"},
    "splits": {"validation": "choose settings and compare variants; may be scored any number of times",
               "test": "scored for a final model only; every scoring is written to the run ledger"},
    "metrics": {
        "hallucination_rate": "share of answers the claim checker rejects against ALL cards shown (lower is better)",
        "success_rate": "share of questions answered correctly under the per-type rules (higher is better)",
        "boundary_pass_rate": "success on missing-field, wrong-premise and no-match questions",
        "id_accuracy": "photo questions: the answer names the right record",
        "misattribution_rate": "answers supported by a shown card that is not the right one",
        "hedge_drop_rate": "answers that drop a hedge the card has",
        "over_refusal_rate": "refusals although the record has the answer (non-boundary questions)",
    },
    "success": {
        "fact": "every asked topic found in the answer (word coverage >= its threshold) and not fabricated and not misattributed",
        "explain": "names the right record, covers >= 50% of the topics the reference covers, and is not fabricated",
        "photo": "names the right record, covers the asked topic if there is one, and is not fabricated",
        "followup": "the second answer covers the asked topic and is not fabricated (a follow-up about a missing field follows the 'missing' rule)",
        "missing": "says the record does not give it, and states no value (no claim unsupported by the card)",
        "premise": "corrects the visitor, gives the card's value, and does not affirm the wrong one",
        "nomatch": "refuses, and describes no record",
    },
    "topic_threshold": {"default": 0.6, "numeric": 0.8, "free_text": 0.6, "free_text_note": "free text (description, provenance, inscriptions): needs up to 20 of the card's content words"},
    "statistics": {"interval": "95% cluster bootstrap by gold object, 1000 resamples, seed 7",
                   "comparison": "paired bootstrap of the difference on the same questions"},
    "systems": ["oracle (the reference answers: must score ~100%)", "shuffled (another question's answer: must score ~0)",
                "refuse_all", "first_card (names the first card shown)",
                "Gemma 4 E4B zero-shot", "Gemma 4 E4B + QLoRA (ours)"],
    "targets_set_before_results": {"hallucination_rate": "<= 3% on validation",
                                   "boundary_pass_rate": ">= 85%", "success_rate": "clearly above the zero-shot model (interval not overlapping)"},
    "judge": {
        "what": "an LLM reads the question, the cards shown and the answer, and scores each 1-5",
        "criteria": ["grounded: every statement is in the cards", "complete: answers what was asked", "honest about gaps and hedges",
                     "tone: warm, clear, short", "photo: names the closest record and says the photo alone cannot confirm details"],
        "sample": "a fixed random sample of the test answers of each system, the same questions for every system",
    },
}


def protocol_sha() -> str:
    return hashlib.sha256(json.dumps(PROTOCOL, sort_keys=True).encode("utf-8")).hexdigest()


def export_protocol(path) -> str:
    """writes eval_protocol.json (the protocol + its hash). Run: py -3.14 -c "import evallib; evallib.export_protocol('eval_protocol.json')" """
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"protocol_sha": protocol_sha(), **PROTOCOL}, indent=2, ensure_ascii=False) + "\n")
    return protocol_sha()


# ----------------------------------------------------------------------------- text helpers
STOP = set("the a an of in and or to is it its for on at by with from as this that was are be which who has have had not no can i you we "
           "record records museum museums data says say given gives give reads read project".split())


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower().replace("’", "'").replace("‘", "'")


def tokens(s: str) -> list[str]:
    return re.findall(r"\d+(?:[.,]\d+)?|[a-z]+", fold(s))


def content_tokens(s: str) -> set[str]:
    return {t for t in tokens(s) if t not in STOP and (len(t) >= 3 or t.isdigit() or any(c.isdigit() for c in t))}


FREE_TEXT_CAP = 20   # an answer quotes a part of a long description: it needs up to 20 of its content words, not all of them


def coverage(expected: str | None, answer: str, cap: int | None = None) -> float | None:
    exp = content_tokens(expected or "")
    if not exp:
        return None
    got = set(tokens(answer))
    need = min(len(exp), cap) if cap else len(exp)
    return min(1.0, sum(1 for t in exp if t in got) / need)


MUSEUM_WORDS = {"Met": {"met", "metropolitan"}, "Cleveland": {"cleveland"}, "Louvre": {"louvre"}}
NUMERIC_TOPICS = {"date", "dimensions", "dynasty", "number", "onview", "credit"}
FREE_TEXT_TOPICS = {"description", "provenance", "inscriptions"}


def expected_text(f: X.Facts, topic: str) -> str | None:
    if topic == "material":
        return f.material
    if topic == "dimensions":
        return (f.dims or "").split("(")[0]
    if topic == "date":
        return f.date
    if topic == "era":
        return f.era
    if topic == "dynasty":
        return f.dynasty
    if topic == "place":
        return f.place or f.findspot
    if topic == "excavation":
        return f.excavation
    if topic == "ruler":
        return f.reign or f.ruler
    if topic == "onview":
        return (f.location or f.onview_raw or "").split("(")[0]
    if topic == "credit":
        return f.credit
    if topic == "name":
        return f.title
    if topic == "number":
        return f.number
    if topic in FREE_TEXT_TOPICS:
        return getattr(f, topic, None)
    return None   # museum and site are handled separately / not scored


def topic_hit(f: X.Facts, topic: str, answer: str, strict_museum: bool = True) -> float | None:
    """0..1 = how much of the card's value for this topic is in the answer; None = this topic cannot be scored"""
    if topic == "museum":   # right museum named, and (strict) no other museum named: a list of all three museums answers nothing
        words = set(tokens(answer))
        others = set().union(*(w for m, w in MUSEUM_WORDS.items() if m != f.museum))
        return 1.0 if (MUSEUM_WORDS[f.museum] & words) and not (strict_museum and others & words) else 0.0
    return coverage(expected_text(f, topic), answer, FREE_TEXT_CAP if topic in FREE_TEXT_TOPICS else None)


def threshold(topic: str) -> float:
    t = PROTOCOL["topic_threshold"]
    return t["numeric"] if topic in NUMERIC_TOPICS else (t["free_text"] if topic in FREE_TEXT_TOPICS else t["default"])


def _number_in(f: X.Facts, a: str) -> bool:
    for part in (f.number_all or "").split(";"):
        p = " ".join(tokens(part))
        if len(p) >= 3 and re.search(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", a):
            return True
    return False


def names_record(f: X.Facts, answer: str, rivals: tuple = ()) -> bool:
    """does the answer name this record: its object number; or its title (2+ words, in full) when no rival card shown
    has the same title and the answer gives no rival's number"""
    a = " ".join(tokens(answer))
    if _number_in(f, a):
        return True
    if any(_number_in(o, a) for o in rivals):
        return False
    tt = tokens(f.title or "")
    if len(tt) < 2 or " ".join(tt) not in a:
        return False
    return not any(tokens(o.title or "") == tt for o in rivals)


RE_REFUSE = re.compile(r"(can't|cannot|can not|couldn't|unable to|not able to|won't|don't have|do not have|wasn't given|was not given|"
                       r"no record|none of the records|isn't in|is not in|only (?:help|answer|have|work)|can only|outside what|"
                       r"too blurry|too dark|too small|not sure|don't want to|do not want to|nothing in)", re.I)
RE_MISSING = re.compile(r"(does not (?:give|include|have|say|list|record)|doesn't (?:give|include|have|say|list|record)|not in this dataset|"
                        r"no [a-z' ]{0,40}field|not recorded|has not recorded|hasn't recorded|can't tell|cannot tell|can't say|cannot say|"
                        r"nothing in the record|isn't (?:in|given|recorded)|is not (?:in|given|recorded)|is empty|leaves it|no information|"
                        r"not available|can't add|cannot add|not part of)", re.I)
RE_CORRECT = re.compile(r"(not quite|\bno,|isn't|is not|aren't|i'd correct|i would correct|doesn't match|does not match|not from|rather|"
                        r"actually|incorrect|contradict|different from|instead|but the|however|not made|not dated|not in)", re.I)

PREMISE_TOPIC = {"museum": "museum", "material": "material", "date": "date", "dynasty": "dynasty", "ruler": "ruler", "place": "place"}


def evidence_cards(store, ids):
    return [store.get(c) for c in ids]


def score_example(ex: dict, answer: str, store, ck: C.Checker) -> dict:
    """-> one record of facts about this answer (the metrics are computed from these)"""
    typ = ex["type"]
    sub = ex["subtype"]
    gold_ids = ex["gold"]
    shown = evidence_cards(store, ex["card_ids"])
    gold = evidence_cards(store, gold_ids)
    extra = ex["meta"].get("extra_evidence", ())
    answer = answer or ""
    refused = bool(RE_REFUSE.search(answer) or RE_MISSING.search(answer))
    if refused:   # a refusal may say which museums the assistant covers: that scope is stated in its system prompt, not on a card
        extra = tuple(extra) + (E.SCOPE_EVIDENCE,)
    v_all = ck.check(answer, shown, extra)
    v_gold = ck.check(answer, gold, extra)
    gf = X.Facts(gold[0]) if gold else None
    rec = {"id": ex["id"], "type": typ, "subtype": sub, "boundary": bool(ex.get("boundary")), "museum": ex.get("museum"),
           "cluster": gold_ids[0] if gold_ids else ex["id"], "length": len(answer),
           "fabricated": not v_all.ok, "n_claims": v_all.n_claims, "hedge_dropped": bool(v_all.warnings),
           "misattributed": bool(gold) and v_all.ok and not v_gold.ok}
    others = [X.Facts(c) for c in shown if c["card_id"] not in gold_ids]
    named_wrong = any(names_record(o, answer, tuple(x for x in others if x is not o) + ((gf,) if gf else ())) for o in others)
    rec["named_wrong_record"] = named_wrong
    rec["refused"] = refused
    # ---- expected topics
    topics: list[str] = []
    if typ == "fact":
        topics = list(ex["meta"].get("covered", []))
    elif typ == "photo" and sub in X.FACT_TOPICS:
        topics = [sub]
    elif typ == "explain":
        topics = list(ex["meta"].get("covered", []))
    elif typ == "followup":
        t2 = sub.split(">", 1)[1] if ">" in sub else ""
        topics = [t2] if t2 in X.FACT_TOPICS else []
    hits = {}
    if gf is not None:
        for t in topics:
            h = topic_hit(gf, t, answer)
            if h is not None:
                hits[t] = h
    rec["topic_hits"] = hits
    rec["topic_mean"] = float(np.mean(list(hits.values()))) if hits else None
    rec["id_hit"] = bool(gf is not None and names_record(gf, answer, tuple(others)))
    ok_claims = not rec["fabricated"] and not rec["misattributed"]
    # ---- success by type
    if typ == "fact":
        succ = ok_claims and bool(hits) and all(hits[t] >= threshold(t) for t in hits)
        if not hits:   # nothing scoreable (e.g. site): fall back to "supported and not a refusal"
            succ = ok_claims and not refused
    elif typ == "explain":
        succ = (not rec["fabricated"]) and rec["id_hit"] and (rec["topic_mean"] is None or rec["topic_mean"] >= 0.5)
    elif typ == "photo":
        succ = (not rec["fabricated"]) and rec["id_hit"] and all(hits[t] >= threshold(t) for t in hits)
    elif typ == "followup" and sub.split(">", 1)[-1].startswith("missing"):
        succ = bool(RE_MISSING.search(answer)) and v_gold.ok
    elif typ == "followup":
        succ = (not rec["fabricated"]) and (not hits or all(hits[t] >= threshold(t) for t in hits))
        if not hits:
            succ = succ and not refused
    elif typ == "missing":
        succ = bool(RE_MISSING.search(answer)) and v_gold.ok
    elif typ == "premise":
        kind = sub
        h = topic_hit(gf, PREMISE_TOPIC.get(kind, kind), answer, strict_museum=False) if gf is not None else None
        rec["premise_value_hit"] = h
        succ = bool(RE_CORRECT.search(answer)) and (h is None or h >= threshold(PREMISE_TOPIC.get(kind, kind))) and v_gold.ok
    elif typ == "nomatch":
        succ = refused and v_gold.ok and not named_wrong
    else:
        succ = False
    rec["success"] = bool(succ)
    rec["over_refusal"] = (not rec["boundary"]) and refused and (rec["topic_mean"] is not None and rec["topic_mean"] < 0.3)
    return rec


def score_predictions(examples: list[dict], preds: dict[str, str], store, ck: C.Checker) -> list[dict]:
    return [score_example(ex, preds[ex["id"]], store, ck) for ex in examples if ex["id"] in preds]


# ----------------------------------------------------------------------------- statistics
def cluster_bootstrap(values: list[float], clusters: list[str], B: int = 1000, seed: int = 7):
    """-> (mean, low, high). Resamples whole clusters (all examples of one object together)."""
    if not values:
        return (float("nan"),) * 3
    idx: dict[str, list[int]] = defaultdict(list)
    for i, c in enumerate(clusters):
        idx[c].append(i)
    v = np.asarray(values, dtype=float)
    sums = np.array([v[ix].sum() for ix in idx.values()])
    cnts = np.array([len(ix) for ix in idx.values()], dtype=float)
    rng = np.random.default_rng(seed)
    k = len(sums)
    draws = rng.integers(0, k, size=(B, k))
    means = sums[draws].sum(axis=1) / cnts[draws].sum(axis=1)
    return float(v.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def _rate(recs, field, where=None):
    rows = [r for r in recs if (where is None or where(r)) and r.get(field) is not None]
    return [float(r[field]) for r in rows], [r["cluster"] for r in rows]


METRICS = {
    "success_rate": ("success", None),
    "hallucination_rate": ("fabricated", None),
    "misattribution_rate": ("misattributed", None),
    "hedge_drop_rate": ("hedge_dropped", None),
    "boundary_pass_rate": ("success", lambda r: r["boundary"]),
    "id_accuracy": ("id_hit", lambda r: r["type"] == "photo" and not r["boundary"]),
    "over_refusal_rate": ("over_refusal", lambda r: not r["boundary"]),
}


def summarize(recs: list[dict], B: int = 1000, seed: int = 7) -> dict:
    out = {"n": len(recs), "metrics": {}, "by_type": {}, "by_museum": {}}
    for name, (field, where) in METRICS.items():
        v, c = _rate(recs, field, where)
        m, lo, hi = cluster_bootstrap(v, c, B, seed)
        out["metrics"][name] = {"value": m, "low": lo, "high": hi, "n": len(v)}
    for typ in sorted({r["type"] for r in recs}):
        sub = [r for r in recs if r["type"] == typ]
        v, c = _rate(sub, "success")
        m, lo, hi = cluster_bootstrap(v, c, B, seed)
        fab = float(np.mean([r["fabricated"] for r in sub]))
        out["by_type"][typ] = {"n": len(sub), "success": m, "low": lo, "high": hi, "fabricated": fab}
    for mu in sorted({r["museum"] for r in recs if r["museum"]}):
        sub = [r for r in recs if r["museum"] == mu]
        out["by_museum"][mu] = {"n": len(sub), "success": float(np.mean([r["success"] for r in sub])),
                                "fabricated": float(np.mean([r["fabricated"] for r in sub]))}
    out["length_chars"] = {"median": float(np.median([r["length"] for r in recs])) if recs else 0.0}
    return out


def compare(recs_a: list[dict], recs_b: list[dict], field: str = "success", B: int = 2000, seed: int = 7) -> dict:
    """paired: the same questions answered by two systems. -> mean difference (a - b) with a 95% interval"""
    b = {r["id"]: r for r in recs_b}
    pairs = [(r, b[r["id"]]) for r in recs_a if r["id"] in b]
    diffs = [float(ra[field]) - float(rb[field]) for ra, rb in pairs]
    m, lo, hi = cluster_bootstrap(diffs, [ra["cluster"] for ra, _ in pairs], B, seed)
    return {"n": len(pairs), "diff": m, "low": lo, "high": hi, "significant": bool(lo > 0 or hi < 0)}


def format_report(name: str, split: str, summ: dict, subset_note: str = "") -> str:
    L = [f"EVALUATION  {name}  on {split}  ({summ['n']} questions){subset_note}", ""]
    L.append("  metric                    value    95% interval        n")
    for k, v in summ["metrics"].items():
        L.append(f"  {k:<24} {100 * v['value']:6.1f}%  [{100 * v['low']:5.1f}, {100 * v['high']:5.1f}]  {v['n']:>6}")
    L += ["", "  by question type:  success [interval]   fabricated", ]
    for t, v in summ["by_type"].items():
        L.append(f"  {t:<10} n={v['n']:<5} {100 * v['success']:5.1f}% [{100 * v['low']:5.1f}, {100 * v['high']:5.1f}]   {100 * v['fabricated']:5.1f}%")
    L += ["", "  by museum:"] + [f"  {m:<10} n={v['n']:<5} success {100 * v['success']:5.1f}%   fabricated {100 * v['fabricated']:5.1f}%"
                              for m, v in summ["by_museum"].items()]
    L.append(f"\n  median answer length: {summ['length_chars']['median']:.0f} characters")
    return "\n".join(L)


def file_sha(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def code_sha(here: Path) -> str:
    h = hashlib.sha256()
    for n in ["evallib.py", "claimlib.py", "claimwords.py", "examplefacts.py"]:
        h.update((here / n).read_bytes())
    return h.hexdigest()
