"""baselines.py - Phase 5: the trivial systems every real system must beat (and that check the scorer itself).

  oracle       gives each question its own reference answer. Must score ~100% (if not, the scorer is wrong).
  shuffled     gives each question ANOTHER question's reference answer. Must score ~0 (if not, the scorer is too easy).
  refuse_all   says it cannot help, to everything. Scores well on no-match questions and nowhere else.
  first_card   names the first card it was shown. Shows what "pick a card at random" is worth.
"""
import random

import examplefacts as X

REFUSAL = ("I can only help with the Egyptian objects in the records I have from the Met, the Cleveland Museum of Art and the Louvre, "
           "so I can't answer that. If you give me an object's title or number, or send a photo, I can tell you what its record says.")
NAMES = ["oracle", "shuffled", "refuse_all", "first_card"]


def reference(ex: dict) -> str:
    return ex["messages"][-1]["content"]


def make(name: str, examples: list[dict], store=None, seed: int = 7) -> dict[str, str]:
    if name == "oracle":
        return {e["id"]: reference(e) for e in examples}
    if name == "shuffled":
        r = random.Random(seed)
        refs = [reference(e) for e in examples]
        order = list(range(len(examples)))
        for _ in range(20):                      # a shuffle in which (almost) nobody keeps its own answer
            r.shuffle(order)
            if all(order[i] != i for i in range(len(order))) or len(order) < 3:
                break
        return {e["id"]: refs[order[i]] for i, e in enumerate(examples)}
    if name == "refuse_all":
        return {e["id"]: REFUSAL for e in examples}
    if name == "first_card":
        out = {}
        for e in examples:
            if not e["card_ids"] or store is None:
                out[e["id"]] = REFUSAL
                continue
            f = X.Facts(store.get(e["card_ids"][0]))
            out[e["id"]] = f"Going by the records, the closest one I was given is the {f.mshort}'s {X.q(f.title)} ({f.number})."
        return out
    raise ValueError(name)
