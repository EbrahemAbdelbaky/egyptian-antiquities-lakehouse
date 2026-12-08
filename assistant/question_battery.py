r"""question_battery.py - every KIND of question a visitor may ask, run through the Ask service: which route answers it, and is the answer usable?

  py -3.14 question_battery.py              demo mode is enough (the route and the lists do not need the model): prints a table, writes data\runs\question_battery.txt
  py -3.14 question_battery.py --model      also with the model server running (slower: one model answer per model question)

A question passes when it takes the expected route and that route gives something: a model answer, or a list / count / summary / comparison
with at least one object. Follow-ups are asked after their lead question, with the conversation state the Ask screen would send.
"""
import argparse
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

OPEN = {"museum": "Met", "object_number": "07.228.74"}   # the Elephant Figurine from the Viewer's object dialog (an object open on screen)

# (question, expected route, follow-up of the previous question?[, the object open on screen])   routes: model, list, stats, profile, compare, hello
BATTERY = [
    # one object
    ("What is object 26.2.167?", "model", False),
    ("When is it from?", "model", True),
    ("What is it made of?", "model", True),
    ("Which museum has it?", "model", True),
    ("Is it on view?", "model", True),
    ("Where was it found?", "model", True),
    ("Tell me about Louvre object E 2454", "model", False),
    ("What is a canopic jar?", "model", False),
    ("Is there a faience hippo in the collection?", "list", False),
    # periods
    ("Tell me about the New Kingdom", "profile", False),
    ("talk about the new kingdom", "profile", False),
    ("give me 5 pieces from it", "list", True),
    ("which ruler has the most objects in it?", "stats", True),
    ("When was the Middle Kingdom?", "profile", False),
    ("What was the Late Period?", "profile", False),
    ("Old Kingdom", "profile", False),
    ("Roman Period objects in the Louvre", "list", False),
    ("show me all objects from the Ptolemaic Period", "list", False),
    # rulers
    ("who was Amenhotep III", "profile", False),
    ("who is Ahmose", "profile", False),
    ("give me the objects of king Ahmos", "list", False),
    ("objects of Ramses II", "list", False),
    ("show me scarabs of Thutmose III", "list", False),
    ("how many objects of Tutankamun are there", "list", False),
    ("tell me about Hatshepsut", "profile", False),
    ("Akhenaten", "profile", False),
    # sites and places
    ("tell me about Saqqara", "profile", False),
    ("objects found at Thebes", "list", False),
    ("what was found at Lisht?", "profile", False),
    # materials, kinds
    ("give me 5 pieces made of gold", "list", False),
    ("5 statues", "list", False),
    ("all the shabtis in the Met", "list", False),
    ("are there any glass vessels?", "list", False),
    ("ten faience amulets", "list", False),
    # dates and display
    ("objects older than 3000 BCE", "list", False),
    ("scarabs between 1500 and 1000 BCE", "list", False),
    ("objects after 30 BCE in the Louvre", "list", False),
    ("what objects are on view in the Louvre", "list", False),
    ("objects on display in the Met made of gold", "list", False),
    # extremes and totals
    ("what is the oldest object?", "list", False),
    ("the 5 oldest objects in the Louvre", "list", False),
    ("newest objects in the Met", "list", False),
    ("how many objects does the Cleveland museum have", "list", False),
    ("oldest scarabs", "list", False),
    # counts
    ("who is the ruler who has biggest number of pieces", "stats", False),
    ("which period has the most objects", "stats", False),
    ("which period has the most objects in the Louvre", "stats", False),
    ("most common material", "stats", False),
    ("which museum has the most objects", "stats", False),
    ("top find sites", "stats", False),
    ("which dynasty has the fewest objects", "stats", False),
    ("what kind of object is most common in the New Kingdom", "stats", False),
    # comparisons
    ("give me a scarab from each of the three museums and the difference between them", "compare", False),
    ("compare a shabti in the 3 museums", "compare", False),
    ("an amulet in all three museums, what is the difference", "compare", False),
    # more kinds (D83)
    ("What are the periods of ancient Egypt?", "values", False),
    ("timeline", "values", False),
    ("which rulers are in the New Kingdom?", "stats", False),
    ("list the dynasties of the Middle Kingdom", "stats", False),
    ("what materials were used in the Old Kingdom", "stats", False),
    ("what is the difference between the Middle Kingdom and the New Kingdom?", "compare2", False),
    ("compare Ramesses II and Amenhotep III", "compare2", False),
    ("compare 26.2.167 and 26.7.128", "compare2", False),
    ("show me a random object", "list", False),
    ("surprise me with something from the Louvre", "list", False),
    ("where is Saqqara?", "profile", False),
    # talk
    ("hello", "hello", False),
    ("what can you do?", "hello", False),
    ("thanks", "hello", False),
    # outside the records
    ("Can you compare this museum with the Egyptian Museum in Cairo?", "model", False),
    ("When was the Great Harris Papyrus made?", "model", False),
    # spelling, case and wording slips (D90): the visitor should not have to type it right
    ("give me all pieces maade of lovry", "list", False),
    ("show me objcts of Ahmose", "list", False),
    ("scarabs of Thutmos III", "list", False),
    ("faeince bowls", "list", False),
    ("5 statues made of limstone", "list", False),
    ("objcts from Saqqra", "list", False),
    ("Tutankhamon objects", "list", False),
    ("SHOW ME ALL SCARABS", "list", False),
    ("scarabs please", "list", False),
    ("how many shabtis in the Louvere", "list", False),
    ("waht is the oldest objcet", "list", False),
    ("wich ruler has the most objects", "stats", False),
    ("most comon material", "stats", False),
    ("tell me abuot the Midle Kingdom", "profile", False),
    ("who was Amenhotp III", "profile", False),
    ("hatshepsut", "profile", False),
    # more shapes (D91): bare words, polite and wanting forms, museum names in any case, years, ordinals, who counts what
    ("scarab", "list", False), ("gold", "list", False), ("faience", "list", False), ("pyramids", "list", False),
    ("do you have scarabs", "list", False), ("I want to see statues of Ramses", "list", False), ("Gold jewelry in the Met please", "list", False),
    ("objects in cleveland", "list", False), ("what's in the Louvre?", "list", False), ("how many in the met", "list", False), ("total objects", "list", False),
    ("oldest in the met", "list", False), ("oldest object in the louvre", "list", False), ("the louvre's scarabs", "list", False),
    ("amulet from the Late Period in the Met", "list", False), ("vase made of alabaster", "list", False), ("cats", "list", False),
    ("Isis", "list", False), ("canopic jars", "list", False), ("relief from a temple", "list", False),
    ("objects from 1500 BC", "list", False), ("pieces dated 1200 bce", "list", False), ("give me ten random scarabs", "list", False),
    ("18th dynasty", "profile", False), ("XVIII dynasty", "profile", False), ("Thebes", "profile", False), ("Ramses II", "profile", False),
    ("which museum has the most scarabs", "stats", False), ("which museum has most statues", "stats", False),
    ("compare Met and Louvre scarabs", "compare", False),
    ("hello there", "hello", False), ("thx", "hello", False), ("good morning", "hello", False),
    # several kings with one name: ask which, or go straight to the one named (D92)
    ("Thutmose", "list", False), ("the third", "profile", True), ("tell me about Thutmose", "list", False), ("objects of Ramses", "list", False), ("Amenhotep", "list", False),
    ("Amenhotep the third", "profile", False), ("tell me about Thutmose 3", "profile", False), ("Ramses II objects", "list", False),
    ("compare Ramses 2 and Amenhotep 3", "compare2", False),
    # an object is open on the screen (Collection, Atlas, a record): "like this", one-word follow-ups
    ("give 5 pieces like this", "list", False, OPEN),
    ("show me similar objects", "list", False, OPEN),
    ("more like this", "list", False, OPEN),
    ("material", "model", False, OPEN),
    ("and the date?", "model", False, OPEN),
    ("where found", "model", False, OPEN),
    ("museum", "model", False, OPEN),
    ("dimensions", "model", False, OPEN),
    ("tell me more", "model", False, OPEN),
    ("any more info", "model", False, OPEN),
    ("other pieces from the same museum", "list", False, OPEN),
    ("objects from the same period", "list", False, OPEN),
    ("give me 5 pieces of the same material", "list", False, OPEN),
    ("how old is it", "model", False, OPEN),
    ("who made it", "model", False, OPEN),
]


def route_of(out: dict) -> str:
    m = out.get("model", "")
    lst = out.get("list") or {}
    if out.get("compare"):
        return "compare2" if "side by side" in str(out.get("answer")) and "from each of" not in str(out.get("answer")) and "one" not in str(out.get("answer"))[:12] else "compare"
    if lst.get("kind") == "values":
        return "values"
    if "help text" in m:
        return "hello"
    if lst.get("kind") == "stats":
        return "stats"
    if lst.get("kind") == "profile":
        return "profile"
    if lst.get("kind") in ("search", "similar") and "language model" in m:
        return "list"
    return "model"


def usable(out: dict, route: str) -> bool:
    if out.get("error"):
        return False
    if route in ("compare", "compare2"):
        return len((out.get("compare") or {}).get("items") or []) >= 2
    if route == "values":
        return bool((out.get("list") or {}).get("total"))
    if route in ("list", "stats", "profile"):
        return bool((out.get("list") or {}).get("total"))
    return bool((out.get("answer") or "").strip())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", action="store_true", help="use the model server if it runs (otherwise the demo model)")
    a = ap.parse_args()
    import ask_api as AA
    from cardlib import load_config
    cfg = load_config(os.environ.get("ASSISTANT_CONFIG") or (HERE / "config.toml"))
    svc = AA.AskService(cfg["paths"]["out_dir"])
    if not a.model:
        svc.mode = lambda: "demo"
    fake = lambda pairs, limit: [dict(key=f"k{i}", row=i, title="", museum=m, object_number=n) for i, (m, n) in enumerate(pairs[:limit])]
    lines, ok = [], 0
    state = {"messages": [], "topic": ""}
    for q, want, follow, *opened in BATTERY:
        if not follow:
            state = {"messages": [], "topic": ""}
        t = time.time()
        out = svc.handle({"question": q, "history": state["messages"], "topic": state["topic"], **({"object": opened[0]} if opened else {})},
                         lambda d: {}, lister=fake)
        dt = time.time() - t
        got = route_of(out)
        good = got == want and usable(out, got)
        ok += good
        state = {"messages": out.get("messages") or [], "topic": out.get("topic") or state["topic"]}
        lst = out.get("list") or {}
        extra = f"total {lst.get('total')}" if lst else ""
        lines.append(f"{'ok ' if good else 'BAD'} {want:8s} got {got:8s} {dt:5.1f}s {extra:12s} {q}\n      {str(out.get('answer') or out.get('error'))[:170]}")
    report = "\n".join(lines) + f"\n\n{ok} of {len(BATTERY)} questions answered by the expected route with a usable answer\n"
    print(report)
    out_dir = Path(cfg["paths"]["out_dir"]) / "runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "question_battery.txt").write_text(report, encoding="utf-8")
    return 0 if ok == len(BATTERY) else 1


if __name__ == "__main__":
    sys.exit(main())
