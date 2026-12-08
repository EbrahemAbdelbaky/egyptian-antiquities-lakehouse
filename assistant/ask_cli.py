r"""ask_cli.py - ask the assistant one question from the command line (a quick check of the model server before the Viewer).

  py -3.14 ask_cli.py "What is a shabti made of?"
  py -3.14 ask_cli.py --mock "What is a shabti made of?"                  no model: the answer is cut from the first record (demo)
  py -3.14 ask_cli.py --photo D:\pics\x.jpg --object Met:26.2.167 "What is this?"   a photo whose closest objects you name by hand
  py -3.14 ask_cli.py "..." --then "And how big is it?"                   one follow-up question
"""
import argparse
import sys
from pathlib import Path

import ask_engine as A
from cardlib import load_config

HERE = Path(__file__).parent


def show(out: dict):
    print("\nANSWER\n" + out["answer"])
    print("\nRECORDS USED")
    for r in out["records"]:
        print(f"  {r['museum']} {r['object_number']}  {r['title']}")
    g = out["guard"]
    print(f"\nSAFETY CHECK  {'REPLACED the model answer' if g['replaced'] else 'accepted'}  ({g['claims_checked']} claims checked)")
    for why in g["reasons"][:6]:
        print("  -", why)
    print(f"MODEL  {out['model']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--then", default="", help="a follow-up question")
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--url", default="http://127.0.0.1:8770")
    ap.add_argument("--photo", default="")
    ap.add_argument("--object", action="append", default=[], help="MUSEUM:NUMBER of a closest object of the photo (repeatable)")
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    a = ap.parse_args(argv)
    out_dir = load_config(a.config)["paths"]["out_dir"]
    model = A.MockModel()
    if not a.mock:
        http = A.HttpModel(a.url)
        if not http.available():
            print(f"No model server at {a.url}. Start model_server.py, or add --mock for a demo without a model.")
            return 1
        model = http
    eng = A.AskEngine(out_dir, model)
    photo = Path(a.photo).read_bytes() if a.photo else None
    objects = [tuple(o.split(":", 1)) for o in a.object]
    out = eng.ask(a.question, photo_objects=objects, has_photo=bool(photo), photo_images=[photo] if photo else None)
    if "error" in out:
        print(out["error"])
        return 1
    show(out)
    if a.then:
        print("\n--- follow-up ---")
        out2 = eng.ask(a.then, history=out["messages"])
        show(out2) if "error" not in out2 else print(out2["error"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
