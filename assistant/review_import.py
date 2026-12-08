r"""review_import.py - reads the file the review page saved (review_1_12_results.json) and writes the summary of step 1.12.

  py -3.14 review_import.py                      (summary of the review in data\review\review_1_12_results_claude.json; if you have saved your own
                                                  ratings from the page, they are found in your Downloads folder and compared)
  py -3.14 review_import.py --human C:\path\review_1_12_results.json

Gate (decision D72): of the 200, at most 10 may be rated 3 or 4 (5 %), and the examples are all rated. Failures are listed with the note of the reviewer, by type,
so the generator can be fixed. The summary goes to data\review\review_1_12_summary.txt / .json. Nothing here touches the training data or the ledger.
Who rated is written in the file ("reviewer") and printed on the first line of the summary. The 200 were first rated by Claude (an AI model) at the project owner's
request (D73); that is NOT a human review, and a human spot-check of 20 (data\review\spot_check_20.txt) is compared with it here.
"""
import argparse
import json
import math
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from cardlib import load_config

HERE = Path(__file__).parent
MAX_BAD = 10
NAMES = {1: "good", 2: "fine", 3: "wrong", 4: "wrong behaviour", 0: "not rated"}


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - m) / d, (c + m) / d)


def newest(paths):
    paths = [p for p in paths if p.exists()]
    return max(paths, key=lambda p: p.stat().st_mtime) if paths else None


def summarize(res: dict, sample: dict) -> dict:
    items = res["items"]
    if res.get("tag") != sample.get("tag"):
        raise SystemExit(f"the results are for another sample (tag {res.get('tag')}, expected {sample.get('tag')}): run review_pack.py again or use the right file")
    ids = [i["id"] for i in items]
    if sorted(ids) != sorted(sample["ids"]):
        raise SystemExit("the ids in the results do not match the sample")
    counts = Counter(i["rating"] for i in items)
    by_type = defaultdict(Counter)
    for i in items:
        by_type[i["type"]][i["rating"]] += 1
    n = len(items)
    bad = counts[3] + counts[4]
    lo, hi = wilson(bad, n)
    types = {}
    for t, c in sorted(by_type.items()):
        k = sum(c.values())
        types[t] = {"n": k, "good": c[1], "fine": c[2], "wrong": c[3], "wrong_behaviour": c[4], "not_rated": c[0]}
    failures = [{"id": i["id"], "type": i["type"], "rating": NAMES[i["rating"]], "note": i.get("note", "")} for i in items if i["rating"] in (3, 4)]
    unrated = counts[0]
    passed = unrated == 0 and bad <= MAX_BAD
    tags = Counter(i.get("tag", "other") for i in items if i["rating"] == 2)
    return {"n": n, "counts": {NAMES[k]: counts[k] for k in (1, 2, 3, 4, 0)}, "bad": bad, "bad_rate": bad / n if n else 0.0, "bad_ci95": [lo, hi],
            "max_bad": MAX_BAD, "passed": passed, "by_type": types, "failures": failures, "saved_at": res.get("saved_at"),
            "reviewer": res.get("reviewer", "human (the review page)"), "fine_by_tag": dict(tags.most_common())}


def compare(claude: dict, human: dict) -> dict:
    """the human spot-check against the reviewer's ratings, on the examples the human rated"""
    mine = {i["id"]: i for i in claude["items"]}
    rows, exact, same_side = [], 0, 0
    for h in human["items"]:
        if not h["rating"]:
            continue
        c = mine[h["id"]]
        e = h["rating"] == c["rating"]
        s_ = (h["rating"] <= 2) == (c["rating"] <= 2)
        exact += e
        same_side += s_
        rows.append({"id": h["id"], "type": h["type"], "human": h["rating"], "claude": c["rating"], "same": e, "same_side": s_, "human_note": h.get("note", ""), "claude_note": c.get("note", "")})
    n = len(rows)
    return {"n": n, "exact": exact, "same_side": same_side, "human_bad": sum(1 for r in rows if r["human"] >= 3), "rows": rows}


def render(s: dict) -> str:
    L = [f"Step 1.12 - review of {s['n']} training examples (saved {s.get('saved_at')})", f"Reviewer: {s['reviewer']}", ""]
    for k, v in s["counts"].items():
        L.append(f"  {k:<16}{v:>4}")
    L += ["", f"  rated wrong or wrong behaviour: {s['bad']} of {s['n']} = {s['bad_rate']:.1%}  (95% interval {s['bad_ci95'][0]:.1%} to {s['bad_ci95'][1]:.1%})",
          f"  gate: not more than {s['max_bad']} and none left unrated  ->  {'PASSED' if s['passed'] else 'NOT PASSED'}", "", "By type:"]
    for t, c in s["by_type"].items():
        L.append(f"  {t:<9} n={c['n']:>3}  good {c['good']:>3}  fine {c['fine']:>3}  wrong {c['wrong']:>2}  wrong behaviour {c['wrong_behaviour']:>2}  not rated {c['not_rated']:>2}")
    if s.get("fine_by_tag"):
        L += ["", "Rated 'fine' (2) by kind of remark:"]
        L += [f"  {k:<18}{v:>3}" for k, v in s["fine_by_tag"].items()]
    if s["failures"]:
        L += ["", "To look at (rated 3 or 4):"]
        for f in s["failures"]:
            L.append(f"  {f['id']}  [{f['rating']}]  {f['note']}")
    if s["counts"]["not rated"]:
        L += ["", f"{s['counts']['not rated']} example(s) were left unrated: open the page again, press the right arrow until the ones without a rating, rate them, save again."]
    return "\n".join(L) + "\n"


def render_compare(c: dict) -> str:
    if not c["n"]:
        return ""
    L = ["", f"Human spot-check: {c['n']} examples rated by you, compared with the reviewer's ratings",
         f"  same rating: {c['exact']} of {c['n']}   same side (acceptable 1-2 / not acceptable 3-4): {c['same_side']} of {c['n']}   you rated 3 or 4: {c['human_bad']}"]
    for r in c["rows"]:
        if not r["same_side"] or not r["same"]:
            L.append(f"  {r['id']}  you {r['human']} / reviewer {r['claude']}  {'DIFFERENT SIDE' if not r['same_side'] else ''}  you: {r['human_note']}  reviewer: {r['claude_note']}")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--results", default="", help="the main review (default: data\\review\\review_1_12_results_claude.json)")
    ap.add_argument("--human", default="", help="your own ratings saved from the page (default: newest review_1_12_results*.json in Downloads)")
    a = ap.parse_args(argv)
    folder = Path(load_config(a.config)["paths"]["out_dir"]) / "review"
    src = Path(a.results) if a.results else folder / "review_1_12_results_claude.json"
    if not src.exists():
        print(f"no review file found ({src}): on the review page press 'Save the results file', then pass it with --results")
        return 2
    sample = json.loads((folder / "review_1_12_sample.json").read_text(encoding="utf-8"))
    res = json.loads(src.read_text(encoding="utf-8"))
    s = summarize(res, sample)
    text = render(s)
    human_src = Path(a.human) if a.human else newest(sorted((Path.home() / "Downloads").glob("review_1_12_results*.json")) + [folder / "review_1_12_results_human.json"])
    if human_src and human_src.exists() and human_src.resolve() != src.resolve():
        human = json.loads(human_src.read_text(encoding="utf-8"))
        if human.get("tag") == sample["tag"] and sum(1 for i in human["items"] if i["rating"]):
            if human_src.resolve() != (folder / "review_1_12_results_human.json").resolve():
                shutil.copy(human_src, folder / "review_1_12_results_human.json")
            c = compare(res, human)
            s["human_spot_check"] = {k: v for k, v in c.items() if k != "rows"}
            s["human_spot_check"]["rows"] = c["rows"]
            text += render_compare(c)
    (folder / "review_1_12_summary.txt").write_text(text, encoding="utf-8")
    (folder / "review_1_12_summary.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    print(text)
    print(f"written: {folder / 'review_1_12_summary.txt'}")
    return 0 if s["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
