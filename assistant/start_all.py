r"""start_all.py - the whole demo with one command: the language model, then the Viewer, then the browser.

  py -3.14 start_all.py                     the trained adapter if data\runs\run1\lora exists, else the base model
  py -3.14 start_all.py --adapter D:\gold_app\assistant\data\runs\run1\lora     the trained assistant
  py -3.14 start_all.py --demo              no language model (answers cut from the records), the Viewer only

The model is started first and the Viewer only once the model is ready: both together need more memory while loading than this laptop has.
A part that is already running is left alone. Ctrl+C here stops what this script started.
"""
import argparse
import json
import subprocess
import threading
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIEWER = Path(r"D:\gold_app\viewer\Viewer.py")
MODEL_URL, VIEWER_URL = "http://127.0.0.1:8770/health", "http://127.0.0.1:8765/"


def up(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            body = r.read()
        return url != MODEL_URL or bool(json.loads(body).get("ok"))
    except Exception:
        return False


def wait(url: str, what: str, proc, limit: int) -> bool:
    t = time.time()
    while time.time() - t < limit:
        if up(url):
            print(f"{what} ready ({time.time() - t:.0f} s)", flush=True)
            return True
        if proc is not None and proc.poll() is not None:
            print(f"{what} stopped while starting (exit code {proc.returncode}): read its window for the reason.", flush=True)
            return False
        time.sleep(3)
    print(f"{what} did not answer within {limit} s.", flush=True)
    return False


def warm_up(demo: bool) -> None:
    """two questions sent while the visitor reads the first screen: one counting question (builds the counts, about 10 s) and one object question
    (the model's first answer is the slow one: kernels, caches). Nothing is shown; failures are only printed."""
    def ask(q: str, limit: int) -> str:
        req = urllib.request.Request(VIEWER_URL + "api/ask", data=json.dumps({"question": q, "history": []}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        t = time.time()
        with urllib.request.urlopen(req, timeout=limit) as r:
            out = json.loads(r.read())
        return f"{time.time() - t:.0f} s" + (" (error: " + str(out["error"])[:80] + ")" if out.get("error") else "")
    try:
        print("warm-up 1/2 (counts) ...", ask("Which ruler has the most objects?", 120), flush=True)
        if not demo:
            print("warm-up 2/2 (the model's first answer) ...", ask("What is the Met object 26.7.94 made of?", 600), flush=True)
        print("warm-up: the model answers the demo questions once, so they come back at once when asked again", flush=True)
        for q in ("When was the Met object 26.7.94 made?", "Where is the Met object 26.7.94 from?", "Tell me about the Met object 26.7.94"):
            print("  ", q[:60], ask(q, 600), flush=True)
        print("warm-up done: the assistant is ready for questions.", flush=True)
    except Exception as e:
        print(f"warm-up stopped ({type(e).__name__}); the first questions will just be slower.", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="")
    ap.add_argument("--demo", action="store_true", help="no language model")
    ap.add_argument("--viewer", default=str(VIEWER))
    ap.add_argument("--lite", action="store_true", help="lighter start: photo questions still work, without the CLIP model and the Egyptian check (about 2 GB less memory)")
    ap.add_argument("--no-warm", action="store_true", help="do not send the two warm-up questions")
    a = ap.parse_args()
    if not a.adapter and not a.demo:                              # the trained adapter, once it is downloaded, is used without being named
        lora = HERE / "data" / "runs" / "run1" / "lora"
        if (lora / "adapter_config.json").exists():
            a.adapter = str(lora)
    print("language model:", "none (demo mode)" if a.demo else ("the trained assistant, " + a.adapter if a.adapter else "the base model (no training yet)"), flush=True)
    try:                                                          # free memory before anything starts: the usual reason for a crash on this laptop
        import psutil
        vm = psutil.virtual_memory()
        free = vm.available / 2**30
        print(f"memory: {free:.1f} GB free of {vm.total / 2**30:.1f} GB" + ("" if free >= 8 else "  <-- LOW: close Chrome tabs, Teams, Excel and other big programs, then start again"), flush=True)
    except Exception:
        pass
    started = []
    new_window = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    try:
        if not a.demo:
            if up(MODEL_URL):
                print("the model server is already running: kept as it is", flush=True)
            else:
                cmd = [sys.executable, str(HERE / "model_server.py")] + (["--adapter", a.adapter] if a.adapter else [])
                print("starting the language model in its own window (about 1 minute) ...", flush=True)
                p = subprocess.Popen(cmd, cwd=str(HERE), creationflags=new_window)
                started.append(p)
                if not wait(MODEL_URL, "the language model", p, 600):
                    print("going on without it: the Ask screen will run in demo mode", flush=True)
        if up(VIEWER_URL):
            print("the Viewer is already running: kept as it is", flush=True)
        else:
            print("starting the Viewer in its own window (about 30 seconds) ...", flush=True)
            vargs = []
            for flag, path in (("--emb", r"D:\data\bronze\embeddings_all\dinov2-base.npz"), ("--out", r"D:\gold_app\image_model_output_v3"),
                               ("--gate", r"D:\gold_app\gate_output_v2\egypt_gate.npz")):            # the same as OPEN_VIEWER.bat on the desktop
                if Path(path).exists():
                    vargs += [flag, path]
            v = subprocess.Popen([sys.executable, a.viewer, *vargs, "--cpu", "--no-browser"] + (["--lite"] if a.lite else []), cwd=str(Path(a.viewer).parent), creationflags=new_window)
            started.append(v)
            if not wait(VIEWER_URL, "the Viewer", v, 300):
                return 1
        webbrowser.open(VIEWER_URL + "#/ask")
        if not a.no_warm:
            threading.Thread(target=warm_up, args=(a.demo or not up(MODEL_URL),), daemon=True).start()
        try:                                                      # one line saying what is on, so nothing fails silently in front of the doctor
            with urllib.request.urlopen(VIEWER_URL + "api/ask-status", timeout=5) as r:
                print("assistant status:", r.read().decode("utf-8", "replace")[:300], flush=True)
        except Exception as e:
            print(f"assistant status: not readable ({type(e).__name__})", flush=True)
        print(f"\nopen: {VIEWER_URL}   (Ctrl+F5 once if the page looks old)\nCtrl+C here stops what this script started.", flush=True)
        while any(p.poll() is None for p in started):
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        for p in started:
            if p.poll() is None:
                p.terminate()
        if started:
            print("stopped.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
