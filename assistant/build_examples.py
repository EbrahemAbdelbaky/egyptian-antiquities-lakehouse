"""build_examples.py - Phase 1, step 1.10: build the training / validation / test examples.

What it reads (all made by the earlier steps):  data/cards.jsonl, data/splits.csv, data/image_manifest.csv,
                                                data/claim_lexicon.json, system_prompt.txt
What it writes (to out_dir):
  examples_train.jsonl  examples_validation.jsonl  examples_test.jsonl   one conversation per line, model-neutral
  examples_rejected.jsonl      answers that failed the checker or a structure rule, with the reason
  examples_report.txt          counts by type / museum, boundary share, checks, leak tests
  examples_manifest.json       data version (hash), input hashes, settings - this goes into the run ledger
  examples_preview.txt         a readable sample for you to read
  draft_requests.jsonl         (only with --export-requests) the 'explain' examples for a larger model to write

  py -3.14 build_examples.py                              build everything with the numbers in config.toml [examples]
  py -3.14 build_examples.py --counts train=300,validation=60,test=60     a small trial run
  py -3.14 build_examples.py --export-requests            also write draft_requests.jsonl (train + validation only)
  py -3.14 build_examples.py --drafts D:\\drafts_answers.jsonl            use a larger model's drafts (kept only if they pass the checker)
"""
from __future__ import annotations

import argparse
import json
import sys
import tomllib
from collections import Counter
from datetime import datetime
from pathlib import Path

import claimlib as C
import examplelib as E
from cardlib import load_config

HERE = Path(__file__).parent
CODE_FILES = ["examplelib.py", "examplefacts.py", "examplewords.py", "claimlib.py", "claimwords.py", "build_examples.py"]


def parse_counts(s: str) -> dict:
    out = {}
    for part in s.split(","):
        k, v = part.split("=")
        out[k.strip()] = int(v)
    return out


def read_examples_cfg(config_path: str) -> dict:
    with open(config_path, "rb") as f:
        return tomllib.load(f).get("examples", {})


def preview_text(examples: list[dict], per_type: int = 3) -> str:
    seen = Counter()
    out = []
    for ex in examples:
        key = ex["type"]
        if seen[key] >= per_type:
            continue
        seen[key] += 1
        out.append("=" * 100)
        out.append(f"{ex['id']}   type={ex['type']}   subtype={ex['subtype']}   museum={ex['museum']}   boundary={ex['boundary']}")
        out.append(f"cards shown: {', '.join(ex['card_ids']) or '(none)'}   gold: {', '.join(ex['gold']) or '(none)'}")
        for im in ex["images"]:
            out.append(f"image: {im['rel']}   augment={im['augment']}")
        for m in ex["messages"]:
            if m["role"] == "system":
                out.append("[system prompt]")
                continue
            body = m["content"]
            if m["role"] == "user" and "\nQUESTION\n" in body:
                head, qn = body.split("\nQUESTION\n", 1)
                n_rec = head.count("[RECORD ")
                body = f"{'<image> ' * head.count('<image>')}[RECORDS block: {n_rec} card(s)]\nQUESTION: {qn}"
            out.append(f"{m['role'].upper()}: {body}")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--counts", default="")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--export-requests", action="store_true")
    ap.add_argument("--drafts", default="")
    ap.add_argument("--out", default="", help="write to another folder instead of out_dir")
    a = ap.parse_args(argv)

    cfg_all = load_config(a.config)
    user_cfg = read_examples_cfg(a.config)
    if a.counts:
        user_cfg["counts"] = parse_counts(a.counts)
    if a.seed is not None:
        user_cfg["seed"] = a.seed
    cfg = E.merged_config(user_cfg)
    data = Path(cfg_all["paths"]["out_dir"])
    out_dir = Path(a.out) if a.out else data
    out_dir.mkdir(parents=True, exist_ok=True)
    need = [data / "cards.jsonl", data / "splits.csv", data / "image_manifest.csv", data / "claim_lexicon.json"]
    for p in need:
        if not p.exists():
            sys.exit(f"{p} not found - run the earlier steps first")
    sp_file = Path(cfg["system_prompt_file"]) if cfg["system_prompt_file"] else HERE / "system_prompt.txt"
    system = sp_file.read_text(encoding="utf-8").strip()

    print("reading cards, splits and photos ...")
    store = E.CardStore(data / "cards.jsonl")
    split_of = E.load_splits(data / "splits.csv")
    images = E.load_images(data / "image_manifest.csv")
    lex = C.Lexicon.load(data / "claim_lexicon.json")
    ck_text = C.Checker(lex, domain="error", visual="error", evaluative="error")
    ck_photo = C.Checker(lex, domain="error", visual="warn", evaluative="error")
    drafts = E.load_drafts(Path(a.drafts)) if a.drafts else (E.load_drafts(Path(cfg["drafts_file"])) if cfg["drafts_file"] else {})
    outside = []
    od = cfg.get("outside_photos_dir", "")
    if od and Path(od).is_dir():
        outside = sorted(str(p) for p in Path(od).iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
    elif od and Path(od).suffix.lower() == ".csv" and Path(od).exists():      # a log of museum photos of other cultures: only the rows that were downloaded
        import csv
        with open(od, encoding="utf-8", newline="") as f:
            outside = sorted(r["local_path"] for r in csv.DictReader(f) if r.get("status") == "downloaded" and r.get("local_path") and Path(r["local_path"]).exists())
        print(f"photos of other cultures for the 'not Egyptian' examples: {len(outside):,}")
    external = {}
    if cfg["neighbours_file"] and Path(cfg["neighbours_file"]).exists():
        for line in open(cfg["neighbours_file"], encoding="utf-8"):
            d = json.loads(line)
            external[d["card_id"]] = d["neighbours"]
    gen = E.Generator(store, split_of, images, cfg, ck_text, ck_photo, system, drafts, outside, external)

    built, rejected_all, stats_all = {}, [], {}
    for split in E.SPLITS:
        n = cfg["counts"].get(split, 0)
        print(f"building {split}: {n:,} examples ...")
        ex, rej, st = gen.build_split(split, n)
        built[split], stats_all[split] = ex, st
        rejected_all += rej
        E.write_jsonl(out_dir / f"examples_{split}.jsonl", ex)
    E.write_jsonl(out_dir / "examples_rejected.jsonl", rejected_all)

    n_req = 0
    if a.export_requests:
        n_req = E.export_requests(built["train"] + built["validation"], store, out_dir / "draft_requests.jsonl")

    # ---- leak tests and the report
    checks = leak_checks(built, split_of, store)
    report = make_report(cfg, built, stats_all, rejected_all, checks, gen, n_req)
    (out_dir / "examples_report.txt").write_text(report, encoding="utf-8")
    (out_dir / "examples_preview.txt").write_text(preview_text(built["train"] + built["validation"] + built["test"]), encoding="utf-8")

    files = {f"examples_{s}.jsonl": {"sha256": E.sha256_file(out_dir / f"examples_{s}.jsonl"), "n": len(built[s])} for s in E.SPLITS}
    code_sha = E.hashlib.sha256()
    for name in CODE_FILES:
        code_sha.update((HERE / name).read_bytes())
    data_version = E.hashlib.sha256("|".join(files[k]["sha256"] for k in sorted(files)).encode()).hexdigest()[:16]
    manifest = {
        "data_version": data_version,
        "files": files,
        "inputs": {"cards.jsonl": E.sha256_file(data / "cards.jsonl"), "splits.csv": E.sha256_file(data / "splits.csv"),
                   "image_manifest.csv": E.sha256_file(data / "image_manifest.csv"), "claim_lexicon.json": E.sha256_file(data / "claim_lexicon.json"),
                   "system_prompt": E.hashlib.sha256(system.encode()).hexdigest()},
        "code_sha256": code_sha.hexdigest(),
        "settings": cfg,
        "checker": {"domain": "error", "visual": "error (text) / warn (photo refusals)", "evaluative": "error"},
        "leak_checks_passed": all(ok for ok, _ in checks),
        "drafts_used": sum(1 for s in built for e in built[s] if e["meta"].get("source") == "draft"),
        "built_on": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    (out_dir / "examples_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(report)
    print(f"data version: {data_version}")
    if not all(ok for ok, _ in checks):
        sys.exit("a leak test FAILED - see examples_report.txt")


def leak_checks(built: dict, split_of: dict, store) -> list[tuple[bool, str]]:
    res = []
    bad = 0
    for s, exs in built.items():
        for e in exs:
            for c in e["card_ids"]:
                if split_of.get(c) != s:
                    bad += 1
    res.append((bad == 0, f"every card shown in an example is in that example's own split: {'yes' if bad == 0 else str(bad) + ' violations'}"))
    gold = {s: {c for e in exs for c in e["gold"]} for s, exs in built.items()}
    inter = (gold["train"] & gold["test"]) | (gold["train"] & gold["validation"]) | (gold["validation"] & gold["test"])
    res.append((not inter, f"no object is the gold card of examples in two splits: {'yes' if not inter else str(len(inter)) + ' shared'}"))
    ids = [e["id"] for exs in built.values() for e in exs]
    res.append((len(ids) == len(set(ids)), f"example ids are unique: {'yes' if len(ids) == len(set(ids)) else 'NO'}"))
    drafts_test = sum(1 for e in built["test"] if e["meta"].get("source") == "draft")
    res.append((drafts_test == 0, f"no larger-model draft in the test split: {'yes' if drafts_test == 0 else drafts_test}"))
    photo_cards = {(e["id"], im["card_id"]) for exs in built.values() for e in exs for im in e["images"] if im["card_id"]}
    wrong_img = sum(1 for exs in built.values() for e in exs for im in e["images"]
                    if im["card_id"] and split_of.get(im["card_id"]) != e["split"])
    res.append((wrong_img == 0, f"every photo belongs to an object of the example's own split: {'yes' if wrong_img == 0 else wrong_img}"))
    return res


def make_report(cfg, built, stats, rejected, checks, gen, n_req) -> str:
    L = []
    L.append("EXAMPLES REPORT  (Phase 1, step 1.10)")
    L.append(f"seed {cfg['seed']};  counts asked: {cfg['counts']}")
    L.append("")
    for s in E.SPLITS:
        exs = built[s]
        n = len(exs)
        L.append(f"--- {s}: {n:,} examples")
        t = Counter(e["type"] for e in exs)
        quota = E.largest_remainder(cfg["counts"].get(s, 0), cfg["mix"])
        L.append("  type        asked   made   share")
        for typ in E.TYPES:
            L.append(f"  {typ:<10} {quota[typ]:>6} {t[typ]:>6}   {100 * t[typ] / max(n, 1):5.1f}%")
        if stats[s]["short"]:
            L.append("  SHORT of the target: " + ", ".join(f"{k} {a}/{b}" for k, (a, b) in stats[s]["short"].items()))
        bd = sum(1 for e in exs if e["boundary"])
        L.append(f"  boundary cases (missing + premise + nomatch): {bd:,} = {100 * bd / max(n, 1):.1f}%")
        mu = Counter(e["museum"] or "(none)" for e in exs)
        L.append("  museum of the gold card: " + ", ".join(f"{k} {v}" for k, v in mu.most_common()))
        sizes = Counter(len(e["card_ids"]) for e in exs)
        L.append("  cards shown per example: " + ", ".join(f"{k}: {sizes[k]}" for k in sorted(sizes)))
        ph = sum(1 for e in exs if e["images"])
        aug = Counter((im["augment"] or {}).get("type", "none") for e in exs for im in e["images"])
        L.append(f"  examples with a photo: {ph:,}  ({', '.join(f'{k} {v}' for k, v in aug.items())})")
        lens = [len(e["messages"][i]["content"]) for e in exs for i in e["train_on"]]
        if lens:
            lens.sort()
            L.append(f"  answer length (characters): median {lens[len(lens) // 2]}, 90th percentile {lens[int(len(lens) * .9)]}, longest {lens[-1]}")
        nc = sum(e["check"]["n_claims"] for e in exs)
        L.append(f"  claims checked in the answers: {nc:,};  warnings: " + (", ".join(f"{k} {v}" for k, v in stats[s]["warnings"].items()) or "none"))
        rj = stats[s]["rejected"]
        L.append("  not kept while building: " + (", ".join(f"{k} {v}" for k, v in rj.most_common()) or "nothing"))
        src = Counter(e["meta"].get("source", "template") for e in exs if e["type"] == "explain")
        if src:
            L.append("  'explain' answers by source: " + ", ".join(f"{k} {v}" for k, v in src.items()))
        L.append("")
    if gen.draft_stats:
        L.append("larger-model drafts: " + ", ".join(f"{k} {v}" for k, v in gen.draft_stats.items()))
    if n_req:
        L.append(f"draft_requests.jsonl: {n_req:,} requests (train + validation only)")
    if not gen.outside:
        L.append("outside-collection photos: none supplied (config [examples] outside_photos_dir), so that share went to blurred / cropped / dark photos")
    top = Counter()
    for r_ in rejected:
        for x in (r_["reasons"] or r_["problems"]):
            top[x.split(":")[0][:70] if r_["problems"] else x[:80]] += 1
    L.append("most common reasons an answer was thrown away: " + ("; ".join(f"{k} x{v}" for k, v in top.most_common(6)) or "none"))
    L.append("")
    L.append("LEAK AND CONSISTENCY TESTS")
    for ok, text in checks:
        L.append(("  PASS  " if ok else "  FAIL  ") + text)
    return "\n".join(L)


if __name__ == "__main__":
    main()
