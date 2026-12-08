"""ask_engine.py - Phase 4: one question in, one grounded answer out.

  AskEngine.ask(question, history=None, photo_objects=None, has_photo=False)
      1. finds the records (retrieval.decide: the photo's nearest objects first, then the best text hits)
      2. builds the prompt with examplelib.format_user_turn - the SAME function that wrote the training examples
      3. asks the model (a ModelClient: the real one is in model_server.py, MockModel is for tests and the interface)
      4. checks the answer against the shown records with the claim checker (claimlib). An answer that claims something the
         records do not say is NOT shown; the visitor gets the records' own words instead (guard.replaced = True).
  It keeps no state: the caller sends back the `messages` it got last time to ask a follow-up (a follow-up is answered from the
  records already shown, like the training examples).

Nothing here needs a GPU; the model is behind ModelClient.
"""
import base64
import hashlib
import json
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import claimlib as C
import examplelib as E
import examplewords as W
import retrieval as R

MAX_HISTORY_TURNS = 6          # earlier question/answer pairs kept in the prompt (the records are in the first one)


class ModelClient:
    """what AskEngine needs from a model: messages in (system / user / assistant, the first user turn may hold <image>), text out"""

    name = "abstract"

    def generate(self, messages: list[dict], images: list | None = None) -> str:
        raise NotImplementedError


class MockModel(ModelClient):
    """no model: answers from the first record in the prompt, in the museum's words. For tests and for trying the screen."""

    name = "mock"

    def generate(self, messages, images=None):
        user = [m for m in messages if m["role"] == "user"]
        text = user[0]["content"]
        if W.NO_RECORDS_TEXT in text or W.NO_RECORDS_PHOTO in text:
            return ("I can only answer from the records of the Met, the Cleveland Museum of Art and the Louvre, "
                    "and none of them matches this question. Could you give me the object's number or a few more words?")
        block = text.split("[RECORD ", 1)[1].split("\n\n", 1)[0]
        title = _line(block, "Title") or _line(block, "Object name") or "this object"
        number = _line(block, "Object number")
        return f"The closest record is “{title}” ({number}). The museum's record says: " + (_line(block, "Date") or "no date is given").rstrip(". ") + "."


class HttpModel(ModelClient):
    """the real model, running in model_server.py (a separate process, so the Viewer can be restarted without reloading it)"""

    name = "gemma-4-e4b (fine-tuned)"

    def __init__(self, url: str = "http://127.0.0.1:8770", timeout: float = 240.0, cache: bool = False):
        self.url, self.timeout, self.use_cache = url.rstrip("/"), timeout, cache
        self.adapter_id = ""
        self.cache_path = Path(__file__).resolve().parent / "data" / "answer_cache.json"
        self._cache_lock = threading.Lock()
        try:
            self._cache = json.loads(self.cache_path.read_text(encoding="utf-8")) if cache else {}
        except Exception:
            self._cache = {}

    def _key(self, messages, images):
        h = hashlib.sha256(json.dumps(messages, sort_keys=True, ensure_ascii=False).encode("utf-8"))
        for b in images or []:
            h.update(hashlib.sha256(b).digest())
        h.update(self.adapter_id.encode("utf-8"))
        return h.hexdigest()

    def available(self, timeout: float = 1.5) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/health", timeout=timeout) as r:
                j = json.loads(r.read())
            ad = str(j.get("adapter") or "")
            self.adapter_id = ad
            # say which model really answers: a server started without --adapter is the base model, not the trained assistant
            self.name = "gemma-4-e4b (fine-tuned)" if ad and "base-only" not in ad else "gemma-4-e4b (base model, NOT fine-tuned)"
            return bool(j.get("ok"))
        except Exception:
            return False

    def generate(self, messages, images=None):
        """The model decodes greedily (no sampling), so the same prompt always gives the same answer: it is kept, and asked again it comes back at once
        (also after a restart: data/answer_cache.json, which is safe to delete)."""
        if not self.use_cache:
            return self._generate(messages, images)
        key = self._key(messages, images)
        hit = self._cache.get(key)
        if hit:
            return hit
        text = self._generate(messages, images)
        with self._cache_lock:
            self._cache[key] = text
            try:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                self.cache_path.write_text(json.dumps(dict(list(self._cache.items())[-500:]), ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        return text

    def _generate(self, messages, images=None):
        body = json.dumps({"messages": messages, "images": [base64.b64encode(b).decode("ascii") for b in (images or [])]}).encode("utf-8")
        req = urllib.request.Request(self.url + "/generate", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            j = json.loads(r.read())
        if "text" not in j:
            raise RuntimeError(j.get("error", "the model server gave no answer"))
        return j["text"]


def _line(block: str, label: str) -> str:
    for ln in block.splitlines():
        if ln.startswith(label + ":"):
            return ln.split(":", 1)[1].strip()
    return ""


@dataclass
class Shown:
    card_id: str
    museum: str
    object_number: str
    title: str
    source_url: str = ""

    def to_dict(self):
        return self.__dict__.copy()


class AskEngine:
    def __init__(self, out_dir, model: ModelClient, system_prompt_path=None, k: int = 3):
        out = Path(out_dir)
        self.index = R.TextIndex.build(out / "cards.jsonl")
        self.store = E.CardStore(out / "cards.jsonl")
        self.system = Path(system_prompt_path or Path(__file__).parent / "system_prompt.txt").read_text(encoding="utf-8").strip()
        lex_path = out / "claim_lexicon.json"
        self.checker = C.Checker(C.Lexicon.load(lex_path if lex_path.exists() else None), domain="error", visual="warn", evaluative="error")
        self.model = model
        self.k = k

    # ------------------------------------------------------------------ cards
    def shown_of(self, cid: str) -> Shown:
        d = self.store.get(cid)
        f = self.store.facts(cid)
        src = (d.get("source") or {}).get("url", "") if isinstance(d.get("source"), dict) else ""
        return Shown(cid, d["museum"], d.get("object_number") or "", f.title or "", src)

    # ------------------------------------------------------------------ the question
    def ask(self, question: str, history: list[dict] | None = None, photo_objects: list[tuple[str, str]] | None = None,
            has_photo: bool = False, photo_images: list | None = None) -> dict:
        question = (question or "").strip()
        if not question:
            return {"error": "Please type a question."}
        history = [m for m in (history or []) if m.get("role") in ("user", "assistant")]
        if history and history[0]["role"] != "user":
            history = []
        if history:                                              # a follow-up: the records are in the first turn already
            messages = [{"role": "system", "content": self.system}, history[0]] + history[1:][-2 * MAX_HISTORY_TURNS:]
            messages.append({"role": "user", "content": question})
            card_ids = self._ids_in(history[0]["content"])
        else:
            photo_ids = R.cards_for_numbers(self.index, photo_objects or [])
            card_ids = R.decide(self.index, question, k=self.k, photo_card_ids=photo_ids)
            n_img = 1 if has_photo else 0
            none_text = W.NO_RECORDS_PHOTO if has_photo and not card_ids else None
            user = E.format_user_turn(self.store_texts(card_ids), question, n_images=n_img, none_text=none_text)
            messages = [{"role": "system", "content": self.system}, {"role": "user", "content": user}]
        raw = self.model.generate(messages, photo_images).strip()
        verdict = self.checker.check(raw, [self.store.get(c) for c in card_ids]) if card_ids else self.checker.check(raw, [], extra_evidence=[E.SCOPE_EVIDENCE])
        replaced = not verdict.ok
        answer = self.fallback(card_ids) if replaced else raw
        out_messages = messages[1:] + [{"role": "assistant", "content": answer}]
        return {
            "answer": answer, "records": [self.shown_of(c).to_dict() for c in card_ids], "messages": out_messages,
            "guard": {"ok": verdict.ok, "replaced": replaced, "reasons": verdict.reasons(), "claims_checked": verdict.n_claims},
            "model": self.model.name, "followup": bool(history),
        }

    # ------------------------------------------------------------------ helpers
    def store_texts(self, card_ids):
        return [self.store.get(c)["text"] for c in card_ids]

    @staticmethod
    def _ids_in(first_user_text: str) -> list[str]:
        import re
        return re.findall(r"\[RECORD ([a-z]+:[A-Za-z0-9]+)\]", first_user_text)

    def fallback(self, card_ids) -> str:
        """the answer when the guard rejects the model's: the first record's own facts, nothing else"""
        if not card_ids:
            return ("I can only answer from the records of the Met, the Cleveland Museum of Art and the Louvre, "
                    "and none of them matches this question.")
        d = self.store.get(card_ids[0])
        s = self.shown_of(card_ids[0])
        bits = []
        for label in ("Material", "Dimensions", "Date", "Period"):
            v = next((x.get("value") for x in d.get("fields", []) if x.get("label") == label), None)
            if v:
                bits.append(f"{label.lower()}: {v}")
        who = {"Met": "the Met's", "Cleveland": "the Cleveland Museum of Art's", "Louvre": "the Louvre's"}.get(s.museum, "the museum's")
        return (f"I could not phrase a safe answer, so here is what {who} record says about “{s.title}” ({s.object_number}): "
                + ("; ".join(bits) if bits else "it gives no further details") + ".")
