"""tourist.py - the last step before an answer reaches the screen: take out what a visitor cannot use.

Only the DISPLAYED text changes; it runs after the claim checker has accepted (or replaced) the answer, so nothing here can add a fact.
It removes: object numbers in brackets after a quoted title ("Leg of a Model Bed" (20.2.14a)), 'location data loaded <date>' remarks,
the project's own wording ('in the project's English translation'), record tags and the breadcrumb arrows of a place.
Dates, sizes, materials and names are never touched."""
import re

_NUMBER_AFTER_TITLE = re.compile(r"(?<=[”\"])\s*\((?=[^)]*\d)(?![^)]*(?:BCE|\bCE\b|\bAD\b|\bBC\b))[A-Za-z]{0,3}\s?[\dA-Za-z.\-/, ]{1,32}\)")
_LOADED = re.compile(r"\s*\((?:[^)]*\b)?data (?:was )?loaded[^)]*\)", re.I)
_ERA_TABLE = re.compile(r"The project's era table places it in (?:the )?([^.]+?)\.")
_TAG = re.compile(r"\[RECORD [^\]]*\]\s*")


def tidy(text: str) -> str:
    if not text:
        return text
    t = _TAG.sub("", text)
    t = _NUMBER_AFTER_TITLE.sub("", t)
    t = _LOADED.sub("", t)
    t = re.sub(r",\s*in the project's English translation,\s*", " ", t)
    t = re.sub(r"\s*in the project's English translation,?\s*", " ", t)
    t = _ERA_TABLE.sub(lambda m: f"That falls in the {m.group(1).strip()}.", t)
    t = t.replace(" › ", ", ")
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    return t.strip()
