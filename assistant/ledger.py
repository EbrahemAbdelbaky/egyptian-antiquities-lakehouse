"""ledger.py - Phase 5 / step 1.11: the run ledger. One line per scored run, never edited, each line carrying the hash of the line before.

  py -3.14 ledger.py list          every run so far
  py -3.14 ledger.py verify        recomputes the chain: any edited or deleted line is reported

evaluate.py writes to it automatically. A line holds: run id, time, system name, split, how many questions, the data version
(from examples_manifest.json), the protocol hash, the code hash, the predictions file hash, the key metrics, and whether the
run was a 'final' test scoring. It is what lets the paper say "these numbers come from exactly these files".
"""
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent


def _h(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


class Ledger:
    def __init__(self, path):
        self.path = Path(path)

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(l) for l in self.path.read_text(encoding="utf-8").splitlines() if l.strip()]

    def append(self, entry: dict) -> dict:
        old = self.entries()
        e = dict(entry)
        e["run_id"] = f"R{len(old) + 1:03d}"
        e["time"] = time.strftime("%Y-%m-%d %H:%M:%S")
        e["prev"] = old[-1]["hash"] if old else "0" * 64
        e["hash"] = _h(e)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
        return e

    def verify(self) -> list[str]:
        problems, prev = [], "0" * 64
        for i, e in enumerate(self.entries(), 1):
            if e.get("prev") != prev:
                problems.append(f"line {i} ({e.get('run_id')}): the chain is broken (a line before it was changed or removed)")
            if e.get("hash") != _h(e):
                problems.append(f"line {i} ({e.get('run_id')}): the line itself was edited")
            prev = e.get("hash", "")
        return problems


def main(argv=None):
    import os
    from cardlib import load_config
    args = list(argv if argv is not None else sys.argv[1:])
    cfg = os.environ.get("ASSISTANT_CONFIG", str(HERE / "config.toml"))
    if "--config" in args:
        i = args.index("--config")
        cfg = args[i + 1]
        del args[i:i + 2]
    cmd = (args or ["list"])[0]
    out = Path(load_config(cfg)["paths"]["out_dir"])
    led = Ledger(out / "runs" / "run_ledger.jsonl")
    if cmd == "verify":
        p = led.verify()
        print("ledger OK: %d runs, chain intact" % len(led.entries()) if not p else "\n".join(p))
        return 1 if p else 0
    for e in led.entries():
        m = e.get("metrics", {})
        print(f"{e['run_id']}  {e['time']}  {e['name']:<28} {e['split']:<10} n={e['n']:<5} success {100 * m.get('success_rate', 0):5.1f}%  "
              f"halluc {100 * m.get('hallucination_rate', 0):5.1f}%  boundary {100 * m.get('boundary_pass_rate', 0):5.1f}%"
              f"{'  FINAL' if e.get('final') else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
