"""Tests of model_server.py without a model: message conversion and the HTTP round trip with a stand-in generator."""
import base64
import io
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ask_engine as A  # noqa: E402
import model_server as M  # noqa: E402

PIL = pytest.importorskip("PIL.Image")


def jpeg(w=600, h=300):
    b = io.BytesIO()
    PIL.new("RGB", (w, h), (120, 90, 40)).save(b, "JPEG")
    return b.getvalue()


def test_to_chat_puts_the_photo_where_the_marker_was():
    from PIL import Image
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "<image>\nRECORDS\nx\n\nQUESTION\nq"}]
    chat = M.to_chat(msgs, [Image.new("RGB", (900, 450))], "system", 448)
    assert chat[0] == {"role": "system", "content": [{"type": "text", "text": "sys"}]}
    parts = chat[1]["content"]
    assert parts[0]["type"] == "image" and max(parts[0]["image"].size) == 448
    assert parts[1] == {"type": "text", "text": "RECORDS\nx\n\nQUESTION\nq"}


def test_to_chat_prepend_mode_moves_the_system_text():
    chat = M.to_chat([{"role": "system", "content": "sys"}, {"role": "user", "content": "RECORDS\nx"}], [], "prepend")
    assert chat[0]["role"] == "user" and chat[0]["content"][0]["text"].startswith("sys\n\nRECORDS")


def test_to_chat_drops_photo_markers_of_a_follow_up():
    # a follow-up comes without the photo of the first question: the marker is taken out instead of failing (7 Dec)
    chat = M.to_chat([{"role": "user", "content": "<image>\nRECORDS"}, {"role": "assistant", "content": "a"}, {"role": "user", "content": "When?"}], [], "system")
    assert all("<image>" not in str(m["content"]) for m in chat)


class Stub:
    adapter, system_mode = "stub", "system"

    def __init__(self):
        self.calls = []

    def generate(self, messages, images):
        self.calls.append((messages, images))
        return "stub answer"


@pytest.fixture()
def server():
    stub = Stub()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), M.make_handler(stub))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield stub, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_http_model_round_trip_with_a_photo(server):
    stub, url = server
    m = A.HttpModel(url)
    assert m.available()
    out = m.generate([{"role": "user", "content": "<image>\nhello"}], [jpeg()])
    assert out == "stub answer"
    msgs, imgs = stub.calls[0]
    assert msgs[0]["content"].endswith("hello") and len(imgs) == 1 and imgs[0].size == (600, 300)


def test_http_model_reports_an_error_from_the_server(server):
    stub, url = server

    def boom(messages, images):
        raise RuntimeError("no gpu")
    stub.generate = boom
    with pytest.raises(Exception):
        A.HttpModel(url).generate([{"role": "user", "content": "x"}], [])


def test_http_model_not_available_when_nothing_listens():
    assert not A.HttpModel("http://127.0.0.1:9").available(timeout=0.3)


def test_backend_choice(monkeypatch):
    import importlib.util
    assert M.pick_backend("hf") == "hf" and M.pick_backend("unsloth") == "unsloth"
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert M.pick_backend("auto") == "hf"
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    assert M.pick_backend("auto") == "unsloth"


class _Fake:
    """a stand-in for a torch module: children and own parameters only"""

    def __init__(self, children=None, params=()):
        self.kids, self.params = children or {}, list(params)

    def named_children(self):
        return self.kids.items()

    def named_parameters(self, recurse=True):
        return [(p, None) for p in self.params]

    def named_modules(self, prefix=""):
        yield prefix, self
        for k, c in self.kids.items():
            yield from c.named_modules(f"{prefix}.{k}" if prefix else k)


def test_device_map_puts_only_the_big_table_in_ram():
    leaf = _Fake
    lm = _Fake({"embed_tokens": leaf(), "embed_tokens_per_layer": leaf(), "layers": _Fake({"0": leaf(), "1": leaf()}), "norm": leaf()})
    skeleton = _Fake({"model": _Fake({"language_model": lm, "vision_tower": _Fake({"enc": leaf()}), "audio_tower": leaf()}), "lm_head": leaf()})
    dm = M.device_map_of(skeleton)
    assert dm["model.language_model.embed_tokens_per_layer"] == "cpu" and dm["model.audio_tower"] == "cpu"
    assert dm["model.language_model.embed_tokens"] == 0 and dm["model.language_model.layers"] == 0 and dm["model.language_model.norm"] == 0
    assert dm["model.vision_tower"] == 0 and dm["lm_head"] == 0
    assert not any(k.startswith("model.language_model.layers.") for k in dm)        # a whole subtree is one entry


def test_device_map_keeps_own_parameters_of_a_split_module():
    lm = _Fake({"embed_tokens_per_layer": _Fake(), "layers": _Fake()}, params=["scale"])
    dm = M.device_map_of(_Fake({"language_model": lm}))
    assert dm["language_model.scale"] == 0 and dm["language_model.embed_tokens_per_layer"] == "cpu"
