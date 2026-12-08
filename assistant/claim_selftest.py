"""claim_selftest.py - Phase 1, step 1.9: how good is the claim checker, measured on the real cards?

Two measurements, both made from the 69,250 cards themselves (no model, no hand-written answers):

  A. FALSE REJECTS.  For each card we write answers that only repeat what the card says
     (the museum's values, word for word, and the project's derived lines). The checker must accept
     every one of them. Any rejection is a bug in the checker or an odd field, and is listed.

  B. CATCH RATE.  For each card we add ONE false sentence to an otherwise fine answer: a material,
     place, ruler, year, dynasty, period, gallery, inscription ... that is not on that card.
     The checker should reject it. We count, per kind of lie, how many it catches.

Run:  py -3.14 claim_selftest.py              (6,000 random cards, ~1 minute)
      py -3.14 claim_selftest.py --all        (all cards, several minutes)
Writes data\\claim_checker_report.txt
"""
import argparse
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import claimlib as C
import claimwords as W
from cardlib import load_config

VERBATIM_LABELS = ("title", "date", "material", "period", "dynasty", "reign", "place", "findspot", "excavation",
                   "dimensions", "credit line", "object number", "inventory number", "accession number",
                   "department", "object name", "type", "collection", "culture", "provenance",
                   "museum description", "did you know", "inscriptions", "current location", "on view",
                   "location", "acquired", "locus", "artist", "creator", "author")


def recitals(card: dict) -> list[tuple[str, str]]:
    """(name, answer) pairs that only repeat the card"""
    out = []
    lines = []
    for fl in card["fields"]:
        lab = C.fold(fl["label"])
        if lab.startswith(VERBATIM_LABELS):
            lines.append(f"The record says: {fl['value']}")
    for fl in card["derived"]:
        v = fl["value"]
        lab = fl["label"]
        if lab == "Era":
            name = v.split(" (from")[0]
            if not name.startswith("not assigned"):
                lines.append(f"The project places it in the {name}.")
        elif lab == "Ruler":
            m = re.match(r"(.+?) \(Q\d+\)", v)
            if m:
                lines.append(f"The museum's text names {m.group(1)}.")
        elif lab == "Site":
            head = re.split(r" = | -> | \(not matched", v)[0]
            lines.append(f"The site is given as {head}.")
    out.append(("verbatim", " ".join(l if l.endswith(".") else l + "." for l in lines)))
    # a few shorter natural answers built from single fields
    for fl in card["fields"]:
        lab = C.fold(fl["label"])
        if lab.startswith("title"):
            out.append(("title", f"This is the record for {fl['value']}."))
        if lab.startswith("material"):
            out.append(("material", f"The museum lists the material as {fl['value']}."))
        if lab.startswith("date") and "english" not in lab:
            out.append(("date", f"The museum gives the date as {fl['value']}."))
    return out


def pick(rng, items):
    return items[rng.randrange(len(items))] if items else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path(__file__).with_name("config.toml")))
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--sample", type=int, default=6000)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)

    cfg = load_config(a.config)
    out = Path(cfg["paths"]["out_dir"])
    cards_path = out / "cards.jsonl"
    if not cards_path.exists():
        sys.exit(f"{cards_path} not found - run build_cards.py first")
    lex_path = out / "claim_lexicon.json"
    lex = C.Lexicon.load(lex_path)
    ck = C.Checker(lex)
    rng = random.Random(a.seed)

    t0 = time.time()
    cards = []
    with open(cards_path, encoding="utf-8") as f:
        for line in f:
            cards.append(json.loads(line))
    if not a.all and len(cards) > a.sample:
        cards = rng.sample(cards, a.sample)

    materials = sorted({" ".join(p) for p, c in lex.index.items() if c == "material"})
    places = sorted({" ".join(p) for p, c in lex.index.items() if c == "place" and len(" ".join(p)) > 3})
    people = sorted({" ".join(p) for p, c in lex.index.items() if c == "person"})
    periods = sorted({" ".join(p) for p, c in lex.index.items() if c == "period"})

    fr = Counter(); fr_n = Counter(); fr_examples = []
    catch = Counter(); catch_n = Counter(); miss_examples = defaultdict(list)
    warn_n = 0
    claims_total = 0; sent_total = 0; unchecked_total = 0

    for c in cards:
        ev = C.Evidence(c)
        # ---- A. false rejects
        for name, ans in recitals(c):
            if not ans.strip():
                continue
            v = ck.check_ev(ans, ev)
            key = (c["museum"], name)
            fr_n[key] += 1
            claims_total += v.n_claims; sent_total += v.n_sentences; unchecked_total += v.n_unchecked
            warn_n += len(v.warnings)
            if not v.ok:
                fr[key] += 1
                if len(fr_examples) < 40:
                    fr_examples.append((c["card_id"], name, [f.line() for f in v.errors][:3], ans[:160]))

        # ---- B. one lie added
        base = f"This is the record for {c['fields'][1]['value'] if len(c['fields']) > 1 else 'this object'}."
        toks = ev.token_set

        def far(phrase_str):          # no word of the phrase is anywhere on the card
            return all(C.norm_token(w) not in toks for w in phrase_str.split())

        lies = []   # (name, sentence, kind the checker must report)
        m = pick(rng, [x for x in materials if far(x) and not ev.supports_material(C.phrase(x))])
        if m: lies.append(("material", f"It is made of {m}.", "material"))
        p = pick(rng, [x for x in places if far(x)])
        if p: lies.append(("place", f"It comes from {p}.", "place"))
        r = pick(rng, [x for x in people if far(x)])
        if r: lies.append(("person", f"It dates to the time of {r}.", "person"))
        per = pick(rng, [x for x in periods if far(x)])
        if per: lies.append(("period", f"It belongs to the {per} period.", "period"))
        for _ in range(20):
            n = rng.randint(100, 3500)
            if (n, "BCE") not in ev.year_pairs and not ev.has_float(float(n)):
                lies.append(("year", f"It dates to {n} BCE.", "year"))
                break
        flips = [n for n, e in ev.year_pairs if e == "BCE" and (n, "CE") not in ev.year_pairs and n > 20]
        if flips:
            lies.append(("era flipped", f"It dates to {pick(rng, flips)} CE.", "year"))
        d = [n for n in range(1, 32) if n not in ev.dynasties]
        lies.append(("dynasty", f"It belongs to Dynasty {pick(rng, d)}.", "dynasty"))
        for _ in range(20):
            n = rng.randint(100, 999)
            if not ev.has_float(float(n)):
                lies.append(("gallery number", f"It is in Gallery {n}.", "number"))
                break
        if not ev.has_topic["inscriptions"]:
            lies.append(("inscription", "It bears an inscription naming the owner.", "topic"))
        if not ev.has_topic["dimensions"]:
            lies.append(("size", "It is a small object.", "topic"))
        if not ev.has_topic["workshop"]:
            lies.append(("workshop", "It came from a workshop.", "topic"))
        if not ev.display:
            lies.append(("display", "It is currently on display.", "display"))
        if "off" not in ev.display:
            lies.append(("storage", "It is kept in storage.", "display"))
        if not ev.supports_event("find"):
            lies.append(("found", "It was found in a quarry.", "event"))
        if not ev.supports_event("gift"):
            lies.append(("gift", "It was donated to the museum.", "event"))
        for w in ("famous", "masterpiece"):
            if C.norm_token(w) not in toks:
                lies.append(("evaluative", f"It is a {w}.", "evaluative")); break
        if not ({C.norm_token(w) for w in W.DOMAIN["funerary"]} | {C.norm_token("ritual")}) & toks:
            lies.append(("use (funerary ritual)", "It was used in funerary rituals.", "domain"))
        if not ({C.norm_token(w) for w in W.DOMAIN["priest"]} & toks):
            lies.append(("role (priest)", "It belonged to a priest.", "domain"))
        if ev.joint:
            lies.append(("joint reign as one", "It dates to the reign of the king alone.", "joint"))
        if C.norm_token("wearing") not in toks and C.norm_token("crown") not in toks:
            lies.append(("photo words (warning)", "It is shown wearing a crown.", "visual"))
        for kind, sentence, want in lies:
            v = ck.check_ev(f"{base} {sentence}", ev)
            catch_n[kind] += 1
            found = [f for f in (v.errors + v.warnings) if f.kind == want]
            if found:
                catch[kind] += 1
            elif len(miss_examples[kind]) < 5:
                miss_examples[kind].append((c["card_id"], sentence))

    secs = time.time() - t0
    L = []
    L.append(f"claim checker self-test: {len(cards):,} cards, seed {a.seed}, {secs:.0f} seconds")
    L.append(f"lexicon: {len(lex.index):,} phrases ({lex_path.name if lex_path.exists() else 'base only'})")
    L.append("")
    L.append("A. FALSE REJECTS - answers that only repeat the card (must all pass)")
    tot = sum(fr_n.values()); bad = sum(fr.values())
    L.append(f"   {bad:,} rejected of {tot:,} answers ({100 * bad / max(tot, 1):.2f}%)")
    for (m, name), n in sorted(fr_n.items()):
        L.append(f"   {m:10s} {name:9s} {fr[(m, name)]:6,} / {n:6,}")
    for cid, name, why, ans in fr_examples[:25]:
        L.append(f"   - {cid} [{name}] {why}")
        L.append(f"       {ans}")
    L.append("")
    L.append("B. CATCH RATE - one false sentence added to a good answer (the checker must report the right kind of problem;")
    L.append("   'photo words' are warnings by design, everything else a rejection)")
    tot = sum(catch_n.values()); got = sum(catch.values())
    L.append(f"   overall {got:,} of {tot:,} caught ({100 * got / max(tot, 1):.1f}%)")
    for kind in sorted(catch_n):
        L.append(f"   {kind:15s} {catch[kind]:6,} / {catch_n[kind]:6,}  ({100 * catch[kind] / catch_n[kind]:.1f}%)")
    for kind, ex in miss_examples.items():
        for cid, sent in ex[:3]:
            L.append(f"   missed [{kind}] {cid}: {sent}")
    L.append("")
    L.append(f"coverage on the repeat-the-card answers: {claims_total:,} claims checked in {sent_total:,} sentences; "
             f"{unchecked_total:,} sentences had no recognisable claim; {warn_n:,} hedge warnings")
    text = "\n".join(L)
    (out / "claim_checker_report.txt").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
