"""imagelib.py - the image manifest: which photos each card may use (Phase 1, step 1.7).

The manifest is ONE table with one row per photo file. It answers four questions:
  - Is the photo usable?   Same rule the Viewer already uses (80,816 photos, 44,856 objects):
        readable file + the same file is not used by several objects (those are placeholders).
  - Is it a repeat?        The same file twice inside one object, or (optional, needs Pillow) a
        near-identical picture of the same object found with a perceptual hash.
  - May the app show it?   `show` = kept + the museum's switch in config.toml is on
        + (Met and Cleveland only) the object is flagged as an open image in Gold
        + a credit line exists + (Louvre list only) the credit names the Louvre, not another institution.
        `show` is also the list training may use.
  - What credit goes next to it?  Written here from the museum's own data, never by the model.

Nothing here opens an image unless you ask for the perceptual hash.
"""
from __future__ import annotations

import pandas as pd

MUSEUM_NAME = {"met": "Met", "cleveland": "Cleveland", "louvre": "Louvre"}

# Credit written next to the photo. Louvre credits are read per photo from the Louvre's own file.
CREDIT = {
    "met": "The Metropolitan Museum of Art, New York. Open Access (CC0).",
    "cleveland": "Cleveland Museum of Art. Open Access (CC0).",
}


# ----------------------------------------------------------------------------- the rules
def classify_photos(index: pd.DataFrame) -> pd.DataFrame:
    """Adds: card_id, usable, reason, repeat_of (row number of the kept twin), keep."""
    m = index.copy()
    m["object_key"] = m["object_key"].astype(str)
    m["museum"] = m["museum"].astype(str).str.lower()
    m["card_id"] = m["museum"] + ":" + m["object_key"]
    md5 = m["md5"].fillna("").astype(str)
    readable = (m["ok"].astype(int) == 1) & (md5 != "")

    # a file that several objects use is a placeholder ("image not available" and the like)
    n_objects = m["card_id"].groupby(md5.values).transform("nunique")
    placeholder = readable & (n_objects.values > 1) & (md5 != "").values

    m["usable"] = readable & ~placeholder
    m["reason"] = "ok"
    m.loc[~readable, "reason"] = "unreadable"
    m.loc[placeholder, "reason"] = "placeholder (the same file is used by several objects)"

    # the same file twice inside one object: keep the first, mark the others
    m["repeat_of"] = pd.NA
    ordered = m[m["usable"]].sort_values(["card_id", "view_no"])
    first = ordered.groupby(["card_id", md5[ordered.index].values])["row"].transform("first")
    dup = ordered["row"] != first
    m.loc[ordered.index[dup], "repeat_of"] = first[dup].values
    m.loc[ordered.index[dup], "reason"] = "repeat (the same file twice in one object)"
    m["keep"] = m["usable"] & m["repeat_of"].isna()
    return m


# ----------------------------------------------------------------------------- perceptual hash
def dhash(path: str, size: int = 8) -> str:
    """64-bit difference hash as 16 hex digits. Needs Pillow. Same picture at another size -> almost the same hash."""
    from PIL import Image

    with Image.open(path) as im:
        g = im.convert("L").resize((size + 1, size), Image.LANCZOS)
        px = list(g.tobytes())          # one byte per pixel (grayscale)
    bits = 0
    for row in range(size):
        for col in range(size):
            bits = (bits << 1) | (px[row * (size + 1) + col] > px[row * (size + 1) + col + 1])
    return f"{bits:016x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def mark_near_duplicates(m: pd.DataFrame, hash_by_md5: dict, max_hamming: int) -> pd.DataFrame:
    """Among the kept photos of ONE object, drop a photo whose hash is within `max_hamming` bits of an earlier one."""
    m = m.copy()
    m["dhash"] = m["md5"].map(hash_by_md5).fillna("")
    for card_id, g in m[m["keep"] & (m["dhash"] != "")].sort_values(["card_id", "view_no"]).groupby("card_id"):
        kept = []
        for idx, row in g.iterrows():
            twin = next((k for k in kept if hamming(m.at[k, "dhash"], row["dhash"]) <= max_hamming), None)
            if twin is None:
                kept.append(idx)
            else:
                m.at[idx, "keep"] = False
                m.at[idx, "repeat_of"] = m.at[twin, "row"]
                m.at[idx, "reason"] = f"near-duplicate (perceptual hash within {max_hamming} bits)"
    return m


# ----------------------------------------------------------------------------- credits + show switch
def build_manifest(index: pd.DataFrame, louvre_credits: pd.DataFrame, flat: pd.DataFrame, cfg: dict,
                   hash_by_md5: dict | None = None) -> pd.DataFrame:
    m = classify_photos(index)
    if hash_by_md5:
        m = mark_near_duplicates(m, hash_by_md5, int(cfg.get("images", {}).get("near_duplicate_bits", 4)))

    g = flat.assign(card_id=flat["museum_name"].str.lower() + ":" + flat["source_key"].astype(str))
    g = g.set_index("card_id")[["source_url", "has_open_image"]]
    m["permalink"] = m["card_id"].map(g["source_url"])
    m["open_image_flag"] = m["card_id"].map(g["has_open_image"])

    # credit
    m["credit"] = m["museum"].map(CREDIT)
    lc = louvre_credits.copy()
    lc["object_key"] = lc["object_key"].astype(str)
    lc["view_no"] = lc["view_no"].astype(int)
    key = lambda df: df["object_key"].astype(str) + "|" + df["view_no"].astype(int).astype(str)
    credit_of = dict(zip(key(lc), lc["credit"]))
    link_of = dict(zip(key(lc), lc["permalink"]))
    is_l = m["museum"] == "louvre"
    m.loc[is_l, "credit"] = key(m[is_l]).map(credit_of)
    m.loc[is_l, "permalink"] = key(m[is_l]).map(link_of).fillna(m.loc[is_l, "permalink"])

    # Some photos in the Louvre list are credited to ANOTHER institution (an object the Louvre lists but
    # another museum holds: Nantes, Warsaw, Rennes ...). The permission we have is for the Louvre's images,
    # so those stay hidden unless config.toml says otherwise.
    has_credit = m["credit"].fillna("") != ""
    other = is_l & has_credit & ~m["credit"].fillna("").str.contains("Louvre", case=False)
    m["rights_holder"] = m["museum"].map(MUSEUM_NAME)
    m.loc[other, "rights_holder"] = "other institution"
    allow_other = bool(cfg.get("images", {}).get("show_other_holders", False))

    # the switch
    switch = {k.lower(): bool(v) for k, v in cfg.get("images", {}).get("show", {}).items()}
    on = m["museum"].map(lambda x: switch.get(x, False))
    open_ok = (m["museum"] == "louvre") | (m["open_image_flag"] == 1)    # Met/Cleveland: open images only
    m["show"] = m["keep"] & on & open_ok & has_credit & (~other | allow_other)
    m["not_shown_because"] = ""
    why = m["keep"] & ~m["show"]
    m.loc[why & ~has_credit, "not_shown_because"] = "no credit line found"
    m.loc[why & other & (not allow_other), "not_shown_because"] = "credit names another institution (switch show_other_holders is off)"
    m.loc[why & ~open_ok, "not_shown_because"] = "Met/Cleveland image not flagged open in Gold"
    m.loc[why & ~on, "not_shown_because"] = "this museum's switch is off in config.toml"

    # order inside a card: the museum's main photo first, then the extra views
    m["rank"] = (m.assign(_x=(m["kind"] != "main").astype(int))
                   .sort_values(["card_id", "_x", "view_no"]).groupby("card_id").cumcount() + 1).reindex(m.index)
    cols = ["card_id", "museum", "object_key", "view_no", "kind", "rank", "file", "md5", "width", "height",
            "usable", "keep", "show", "not_shown_because", "reason", "repeat_of", "rights_holder",
            "credit", "permalink", "open_image_flag", "row"]
    if "dhash" in m:
        cols.insert(cols.index("reason"), "dhash")
    out = m[cols].rename(columns={"file": "path", "row": "emb_row"})
    return out.sort_values("emb_row").reset_index(drop=True)


def summary(man: pd.DataFrame) -> str:
    lines = [f"photo files in the index: {len(man):,}"]
    for name, mask in [("usable (Viewer rule)", man.usable), ("kept (usable, not a repeat)", man.keep),
                       ("shown by the app", man["show"])]:
        lines.append(f"{name}: {int(mask.sum()):,} photos, {man.loc[mask, 'card_id'].nunique():,} objects")
    lines += ["", "by reason:"] + [f"  {n:,} x {r}" for r, n in man.reason.value_counts().items()]
    lines += ["", "by museum (shown photos / objects with a shown photo / objects not shown but kept):"]
    for mu in ["met", "cleveland", "louvre"]:
        s = man[man.museum == mu]
        lines.append(f"  {mu}: {int(s['show'].sum()):,} / {s.loc[s['show'], 'card_id'].nunique():,} / "
                     f"{s.loc[s.keep & ~s['show'], 'card_id'].nunique():,}")
    hidden = man[man.keep & ~man["show"]]
    lines += ["", f"kept but not shown: {len(hidden):,} photos, {hidden.card_id.nunique():,} objects"]
    lines += [f"  {n:,} x {r}" for r, n in hidden.not_shown_because.value_counts().items()]
    lines += ["", "photos per object (kept): " + ", ".join(
        f"{k}: {v:,}" for k, v in man[man.keep].groupby("card_id").size().value_counts().sort_index().items())]
    return "\n".join(lines)
