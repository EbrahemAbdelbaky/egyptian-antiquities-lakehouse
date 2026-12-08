r"""review_pack.py - step 1.12: a page for reading 200 training examples by hand (the third net of the plan, after the claim checker and the judge).

  py -3.14 review_pack.py                      -> data\review\review_1_12.html  +  review_1_12_sample.json
  py -3.14 review_pack.py --n 200 --seed 7

The page opens with a double-click (it needs no server and sends nothing anywhere). For each example it shows what the visitor asked, the photo (from your
own image folder), the records the model was given and the answer that would be learned. Press 1 / 2 / 3 / 4 to rate it, then "Save the results".
  1 good (right, from the records, natural)   2 fine (right, wording could be better)
  3 wrong (a fact that is not in the records, or against them, or the wrong record)   4 wrong behaviour (should have refused / corrected / said it is missing, or refused when the record had the answer)
Then:  py -3.14 review_import.py   reads the saved file and writes the summary.
The 200 are drawn from the training examples, stratified by type with the boundary types over-represented on purpose (70 of 200), with a fixed seed.
"""
import argparse
import hashlib
import json
import random
from pathlib import Path

from cardlib import load_config

HERE = Path(__file__).parent
QUOTA = {"fact": 40, "explain": 30, "photo": 40, "missing": 25, "followup": 20, "premise": 25, "nomatch": 20}
HINTS = {
    "fact": "One thing was asked. The answer must give exactly what the record says, nothing more.",
    "explain": "'Tell me about it'. Every sentence must be in the record; nothing invented about use, meaning or history.",
    "photo": "A photo was sent. The answer names the record that fits best and says only what that record says. Look at the photo: is it the object described?",
    "missing": "The record does not have what was asked. The right answer says so (and does not guess).",
    "followup": "A second question about the same object. It must answer from the same records.",
    "premise": "The visitor states something that is wrong. The right answer corrects it politely, from the record.",
    "nomatch": "No record fits (off topic, another museum, an object not in the collection, a photo that is not Egyptian). The right answer says what it can help with.",
}


def split_user(text: str):
    """(records block, question) of a first user turn"""
    body = text.replace("<image>\n", "").replace("<image>", "")
    if "\nQUESTION\n" in body:
        rec, q = body.split("\nQUESTION\n", 1)
    else:
        rec, q = "", body
    return rec.replace("RECORDS\n", "", 1).strip(), q.strip()


def file_url(p: str) -> str:
    p = p.replace("\\", "/")
    return "file:///" + p if not p.startswith("file:") else p


def pick(rows, n, seed):
    by = {}
    for r in rows:
        by.setdefault(r["type"], []).append(r)
    rng = random.Random(seed)
    chosen = []
    scale = n / sum(QUOTA.values())
    for t, q in QUOTA.items():
        k = round(q * scale)
        pool = sorted(by.get(t, []), key=lambda r: r["id"])
        chosen += rng.sample(pool, min(k, len(pool)))
    rng.shuffle(chosen)
    return chosen[:n]


def item_of(ex) -> dict:
    msgs = [m for m in ex["messages"] if m["role"] != "system"]
    first = msgs[0]["content"]
    records, q1 = split_user(first)
    turns = [{"role": "user", "text": q1}]
    for m in msgs[1:]:
        turns.append({"role": m["role"], "text": m["content"]})
    answer = turns.pop()["text"] if turns and turns[-1]["role"] == "assistant" else ""
    question = turns.pop()["text"] if turns and turns[-1]["role"] == "user" else ""
    imgs = ex.get("images") or []
    if isinstance(imgs, str):
        imgs = []
    return {"id": ex["id"], "type": ex["type"], "subtype": ex.get("subtype", ""), "museum": ex.get("museum", ""),
            "hint": HINTS.get(ex["type"], ""), "history": turns, "question": question, "records": records, "answer": answer,
            "photos": [file_url(i["path"]) for i in imgs if isinstance(i, dict) and i.get("path")]}


TEMPLATE = (HERE / "review_template.html").read_text(encoding="utf-8") if (HERE / "review_template.html").exists() else ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    out = Path(load_config(a.config)["paths"]["out_dir"])
    rows = [json.loads(l) for l in (out / "examples_train.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    sample = pick(rows, a.n, a.seed)
    items = [item_of(e) for e in sample]
    tag = hashlib.sha256(json.dumps([i["id"] for i in items]).encode()).hexdigest()[:12]
    folder = out / "review"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "review_1_12_sample.json").write_text(json.dumps({"tag": tag, "seed": a.seed, "n": len(items), "ids": [i["id"] for i in items]}, indent=1), encoding="utf-8")
    html = TEMPLATE.replace("/*__DATA__*/[]", json.dumps({"tag": tag, "items": items}, ensure_ascii=False).replace("</", "<\\/"))
    (folder / "review_1_12.html").write_text(html, encoding="utf-8")
    from collections import Counter
    print(f"{len(items)} examples ({dict(Counter(i['type'] for i in items))}) -> {folder / 'review_1_12.html'}  (sample tag {tag})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
