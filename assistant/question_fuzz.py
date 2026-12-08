r"""question_fuzz.py - how stable are the answers' ROUTES when the visitor makes slips? (D91)

  py -3.14 question_fuzz.py            demo mode is enough (routes and lists do not need the model); writes data\runs\question_fuzz.txt

Part 1: every clean question of question_battery.BATTERY gets several damaged copies (a letter dropped, two letters swapped, a letter doubled, a letter
        replaced, a wrong first letter, ALL CAPS / lower case, extra spaces and punctuation). A copy passes when it takes the same route as the clean one.
Part 2: questions built from the records' own rulers, periods, sites, materials and kinds of object (16 templates x 14 fillings), clean and with one slip.
        A clean one passes when it takes the expected route; a damaged one when it takes the same route with at least one object.
The seed is fixed, so two runs on the same records give the same questions.
"""
import collections
import os
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import question_battery as QB  # noqa: E402


def main() -> int:
    import ask_api as AA
    from cardlib import load_config
    cfg = load_config(os.environ.get("ASSISTANT_CONFIG") or (HERE / "config.toml"))
    svc = AA.AskService(cfg["paths"]["out_dir"])
    svc.mode = lambda: "demo"
    fake = lambda pairs, limit: [dict(key=f"k{i}", row=i, title="", museum=m, object_number=n) for i, (m, n) in enumerate(pairs[:limit])]

    def run(q):
        o = svc.handle({"question": q, "history": [], "topic": ""}, lambda d: {}, lister=fake)
        return QB.route_of(o), (o.get("list") or {}).get("total")

    rnd = random.Random(11)
    kinds = ("drop", "swap", "dup", "sub", "first", "case", "space")

    def perturb(q, kind):
        ws = re.findall(r"[A-Za-z]{5,}", q)
        if kind == "case":
            return q.upper() if rnd.random() < .5 else q.lower()
        if kind == "space":
            return "  " + q.replace(" ", "  ") + "  ?!"
        if not ws:
            return None
        w = rnd.choice(ws)
        i = rnd.randrange(1, len(w) - 1)
        n = {"drop": w[:i] + w[i + 1:], "swap": w[:i] + w[i + 1] + w[i] + w[i + 2:], "dup": w[:i] + w[i] + w[i:],
             "sub": w[:i] + rnd.choice("aeiou") + w[i + 1:], "first": rnd.choice("bcdfghklmnprstw") + w[1:]}[kind]
        return q.replace(w, n, 1) if n != w else None

    lines, tot, ok = [], collections.Counter(), collections.Counter()
    clean = [(q, r) for q, r, f, *o in QB.BATTERY if not f and not o and not re.search(r"\d+\.\d|E \d", q)]
    for q, want in clean:
        base, _ = run(q)
        if base != want:
            continue
        for kind in kinds:
            for _ in range(2 if kind not in ("case", "space") else 1):
                p = perturb(q, kind)
                if not p or p == q:
                    continue
                r, _t = run(p)
                tot[kind] += 1
                if r == base:
                    ok[kind] += 1
                else:
                    lines.append(f"PART1 {kind:5s} {base:8s}->{r:8s} | {p}   (from: {q})")
    head = ["Part 1 - damaged copies of the battery questions that keep their route:"] + [f"  {k:6s} {ok[k]} / {tot[k]}" for k in kinds if tot[k]]

    st = svc.stats()
    top = lambda dim, n: [v for v, d in sorted(st.by[dim].items(), key=lambda x: -len(x[1])) if len(v) >= 5 and not re.search(r"[(?]", v)][:n]
    rulers = [v for v in top("ruler", 40) if " and " not in v and " to " not in v][:14]
    eras, sites = top("era", 13), top("site", 14)
    mats = [m.lower() for m in top("material", 14)]
    kind_names = [k.lower() for k in top("kind", 30) if re.fullmatch(r"[A-Za-z ]+", k)][:14]
    T = [("objects of {r}", "list"), ("show me objects of {r}", "list"), ("tell me about {r}", "profile"), ("who was {r}", "profile"),
         ("tell me about the {e}", "profile"), ("objects from the {e} in the {m}", "list"), ("objects found at {s}", "list"), ("tell me about {s}", "profile"),
         ("give me 5 pieces made of {t}", "list"), ("{t} objects in the {m}", "list"), ("how many {k} are there", "list"), ("show me {k}", "list"),
         ("which museum has the most {k}", "stats"), ("which ruler has the most {t} objects", "stats"), ("{k} in the {m}", "list"), ("I want to see {k}", "list")]
    rnd2 = random.Random(5)
    nc = nc_ok = nt = nt_ok = 0
    for t, want in T:
        for _ in range(14):
            q = t.format(r=rnd2.choice(rulers), e=rnd2.choice(eras), s=rnd2.choice(sites), t=rnd2.choice(mats), k=rnd2.choice(kind_names), m=rnd2.choice(["Met", "Louvre", "Cleveland"]))
            r, total = run(q)
            nc += 1
            if r != want or not total:
                lines.append(f"PART2 clean {want:8s}->{r:8s} total {total} | {q}")
                continue
            nc_ok += 1
            p = perturb(q, rnd2.choice(("drop", "swap", "dup", "sub")))
            if not p or p == q:
                continue
            r2, t2 = run(p)
            nt += 1
            if r2 == r and (t2 or 0) > 0:
                nt_ok += 1
            else:
                lines.append(f"PART2 typo  {r:8s}->{r2:8s} total {t2} | {p}   (from: {q})")
    head += ["", f"Part 2 - questions built from the records: clean {nc_ok} / {nc}, with one slip {nt_ok} / {nt}",
             "  (a clean question with total 0 asks for something the records do not hold, for example a material of a museum that gives none)", ""]
    report = "\n".join(head + lines) + "\n"
    print(report)
    out_dir = Path(cfg["paths"]["out_dir"]) / "runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "question_fuzz.txt").write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
