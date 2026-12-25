r"""gemma_app.py - the assistant, on its own (Gemma only: no DINOv2, no CLIP, no old Viewer).

One screen: ask about an object in words, with or without a photo.
  * no photo            the answer comes from the museums' records (retrieval + the trained model + the claim checker)
  * photo, not Egyptian "this does not look like an Egyptian piece" (a fixed message, nothing is guessed)
  * photo, Egyptian     the 5 closest objects of the collection, and the answer from their records

Start (the model server must already run: model_server.py --port 8770 --adapter ...):
    cd D:\gold_app\assistant
    py -3.14 gemma_app.py --cpu
"""
import argparse
import base64
import json
import os
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=8780)
ap.add_argument("--cpu", action="store_true", help="the photo encoder stays on the processor, so the graphics card is free for the language model")
ap.add_argument("--ask-out", default=str(HERE / "data"))
ap.add_argument("--ask-url", default="http://127.0.0.1:8770")
ap.add_argument("--gold", default=r"C:\Users\ebrahem\OneDrive\Desktop\egyptain lakehouse\2_Flattened_Gold_Layer_Dataset\gold_flat_artifact.csv")
ap.add_argument("--manifest", default=str(HERE / "data" / "image_manifest.csv"))
ap.add_argument("--root", default=r"D:\data\bronze", help="photo paths in the manifest that are not absolute start here")
ap.add_argument("--no-browser", action="store_true")
a = ap.parse_args()
if a.cpu:
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"            # before torch is imported

import pandas as pd  # noqa: E402

print("loading the records ...", flush=True)
_cols = list(pd.read_csv(a.gold, nrows=0).columns)
_era = next((c for c in ("era", "period", "period_en", "era_name", "date_period", "dynasty") if c in _cols), None)
print("  period column: %s" % (_era or "(none found)"), flush=True)
gold = pd.read_csv(a.gold, dtype=str, low_memory=False,
                   usecols=["museum_name", "source_key", "artifact_key", "object_number", "title"] + ([_era] if _era else [])).fillna("")
gold["era"] = gold[_era] if _era else ""
gold["card_id"] = gold["museum_name"].str.lower() + ":" + gold["source_key"]
man = pd.read_csv(a.manifest, dtype=str, usecols=["card_id", "rank", "path", "show"]).fillna("")
man = man[man["show"] == "True"].copy()
man["rank"] = man["rank"].astype(int)
man = man.sort_values(["card_id", "rank"]).drop_duplicates("card_id")
IMG = {}
for c, p in zip(man["card_id"], man["path"]):
    q = Path(p)
    IMG[c] = str(q if q.is_absolute() else Path(a.root) / q)
CARD_OF_KEY = dict(zip(gold["artifact_key"], gold["card_id"]))
BY_NUM = {}
for i, (m, n) in enumerate(zip(gold["museum_name"].str.lower(), gold["object_number"].str.lower())):
    BY_NUM.setdefault((m.strip(), n.strip()), i)
print("  %d objects, %d with a photo" % (len(gold), len(IMG)), flush=True)


def img_url(card_id):
    return "/img/" + urllib.parse.quote(card_id, safe="") if card_id in IMG else None


def lister(pairs, limit=24):
    """(museum, object number) pairs -> items with a photo, in the order given"""
    out = []
    for m, n in pairs:
        i = BY_NUM.get((str(m).strip().lower(), str(n).strip().lower()))
        if i is None:
            continue
        r = gold.iloc[i]
        if r["card_id"] not in IMG:
            continue
        out.append(dict(key=r["artifact_key"], title=r["title"], museum=r["museum_name"], object_number=r["object_number"],
                        period=r["era"], img=img_url(r["card_id"]), row=None))
        if len(out) >= limit:
            break
    return out


GEM, GEM_WHY = None, ""
try:
    import gemma_analyze
    GEM = gemma_analyze.GemmaAnalyzer()
    print("photo step: ready (Gemma: Egyptian check + closest objects)", flush=True)
except Exception as ex:                                   # the text questions still work
    GEM_WHY = "%s: %s" % (type(ex).__name__, ex)
    print("Gemma could not start (photos are off, text questions work): " + GEM_WHY, flush=True)


def analyze(data):
    if GEM is None:
        raise RuntimeError("The photo step is off: Gemma could not start (%s)" % GEM_WHY)
    r = GEM.analyze(data)
    for nb in r.get("neighbours") or []:
        nb["img"] = img_url(CARD_OF_KEY.get(nb.get("artifact_key"), ""))
    return r


import ask_api  # noqa: E402

SVC = ask_api.AskService(a.ask_out, a.ask_url)
SVC.engine()
print("assistant: ready (%s)" % SVC.mode(), flush=True)


def jdump(o):
    return json.dumps(o, ensure_ascii=False, default=lambda x: float(x) if hasattr(x, "dtype") and x.dtype.kind == "f" else int(x) if hasattr(x, "dtype") else str(x)).encode("utf-8")


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Egyptian antiquities assistant</title><style>
body{margin:0;background:#0f1522;color:#e9e4d6;font:16px/1.5 Segoe UI,Arial,sans-serif}
main{max-width:860px;margin:0 auto;padding:20px}h1{font-size:22px;color:#f0d98a;margin:6px 0 2px}
.sub{color:#9aa3b5;margin-bottom:14px}.banner{padding:10px 14px;border-left:4px solid #d9694f;background:#2a1b1f;margin:10px 0;border-radius:4px}
.ok{border-color:#3fb59a;background:#14262a}.msg{margin:14px 0}.me{background:#16314a;padding:10px 14px;border-radius:10px;display:inline-block}
.bot{background:#151c2c;border:1px solid #2a3350;padding:12px 16px;border-radius:10px;white-space:pre-wrap}
.chips span{display:inline-block;border:1px solid #6b5d2e;border-radius:14px;padding:1px 10px;margin:4px 6px 0 0;font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-top:10px}
.card{background:#151c2c;border:1px solid #2a3350;border-radius:8px;padding:6px;font-size:13px}.card img{width:100%;height:130px;object-fit:contain;background:#fff;border-radius:4px}
form{display:flex;gap:8px;margin-top:16px;flex-wrap:wrap}input[type=text]{flex:1;min-width:220px;padding:10px;border-radius:8px;border:1px solid #2a3350;background:#0b101b;color:#e9e4d6}
button{padding:10px 16px;border-radius:8px;border:0;background:#c9a640;color:#1b1608;font-weight:600;cursor:pointer}button.alt{background:#2a3350;color:#e9e4d6}
#prev{max-height:120px;border-radius:6px;display:none;margin-top:8px}details{margin-top:6px;color:#9aa3b5}</style></head><body><main>
<h1>Egyptian antiquities assistant</h1><div class="sub">Ask in your own words, with or without a photo. Answers come from the museums' records and are checked before you read them.</div>
<div id="status" class="banner">checking ...</div><div id="log"></div>
<form id="f"><input type="text" id="q" placeholder="Ask about an object, a king, a period ..." autocomplete="off">
<input type="file" id="file" accept="image/*" style="display:none"><button type="button" class="alt" id="pick">Add photo</button>
<button type="submit">Ask</button><button type="button" class="alt" id="ident">Identify this photo</button><button type="button" class="alt" id="clr">New chat</button></form>
<img id="prev" alt="">
</main><script>
let history=[],photo=null;const $=id=>document.getElementById(id);
fetch('/api/status').then(r=>r.json()).then(s=>{const b=$('status');if(s.mode==='model'){b.className='banner ok';b.textContent='Language model: '+s.model;}else{b.textContent=s.note||'Demo mode: no language model is running.';}}).catch(()=>{$('status').textContent='The assistant is not reachable.';});
$('pick').onclick=()=>$('file').click();
$('file').onchange=e=>{const f=e.target.files[0];if(!f)return;const r=new FileReader();r.onload=()=>{photo=r.result.split(',')[1];$('prev').src=r.result;$('prev').style.display='block';};r.readAsDataURL(f);};
$('clr').onclick=()=>{history=[];photo=null;$('log').innerHTML='';$('prev').style.display='none';$('file').value='';};
function el(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e;}
function cards(items){const g=el('div','grid');items.forEach(it=>{const c=el('div','card');if(it.img){const i=el('img');i.src=it.img;c.appendChild(i);}c.appendChild(el('div','',(it.title||'(untitled)')));c.appendChild(el('div','',[it.museum,it.object_number].filter(Boolean).join(' · ')));g.appendChild(c);});return g;}
async function ask(question){
 if(!question&&!photo)return;
 const log=$('log');const m=el('div','msg');m.appendChild(el('div','me',question));log.appendChild(m);
 const w=el('div','msg');const b=el('div','bot','thinking ...');w.appendChild(b);log.appendChild(w);w.scrollIntoView();
 const body={question:question,history:history};if(photo&&!history.length)body.photo=photo;
 try{const r=await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const o=await r.json();
  if(o.error){b.textContent=o.error;return;}
  b.textContent=o.answer||'';history=o.messages||history;
  if(o.records&&o.records.length){const ch=el('div','chips');ch.appendChild(el('span','','Answered from'));o.records.forEach(x=>ch.appendChild(el('span','',typeof x==='string'?x:[x.museum,x.object_number].filter(Boolean).join(' '))));w.appendChild(ch);}
  if(o.guard&&o.guard.replaced){const d=el('div','banner','The safety check did not accept the model\'s own wording, so this is the museum record\'s text instead.');w.appendChild(d);}
  const near=(o.photo&&(o.photo.closest||[]))||[];const items=(o.list&&o.list.items)||[];
  if(near.length)w.appendChild(el('div','sub','Closest objects in the collection'));
  if(near.length)w.appendChild(cards(near));
  if(items.length)w.appendChild(cards(items));
  w.scrollIntoView();
 }catch(e){b.textContent='Could not reach the assistant: '+e;}
}
$('f').onsubmit=e=>{e.preventDefault();const q=$('q').value.trim();$('q').value='';ask(q);};
$('ident').onclick=()=>{if(!photo){alert('Add a photo first.');return;}history=[];ask('What is this?');};
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        if p in ("/", "/index.html"):
            return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        if p == "/api/status":
            return self._send(200, jdump(SVC.status()), "application/json")
        if p.startswith("/img/"):
            f = IMG.get(urllib.parse.unquote(p[5:]))
            if f and os.path.exists(f):
                return self._send(200, Path(f).read_bytes(), "image/jpeg")
        return self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path != "/api/ask":
            return self._send(404, b"not found", "text/plain")
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            out = SVC.handle(body, analyze, lister=lister)
            return self._send(200, jdump(out), "application/json")
        except Exception as ex:
            return self._send(200, jdump({"error": "%s: %s" % (type(ex).__name__, ex)}), "application/json")


srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
url = "http://127.0.0.1:%d" % a.port
print("\nThe assistant is running:  %s   (Ctrl+C to stop)" % url, flush=True)
if not a.no_browser:
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
try:
    srv.serve_forever()
except KeyboardInterrupt:
    print("stopped")
