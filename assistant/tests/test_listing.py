"""listing.py: which questions are list questions, and what they find (D78)"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import listing as L  # noqa: E402
import retrieval as R  # noqa: E402


def small_index():
    ix = R.TextIndex()
    words = {"ahmose": [0, 1], "scarab": [1, 2], "gold": [2], "dynasty": [0, 1, 2], "bowl": [3]}
    ix.post = {w: (np.asarray(d, dtype=np.int32), np.ones(len(d), dtype=np.float32)) for w, d in words.items()}
    ix.idf = {w: 1.0 for w in words}
    ix.ids = ["met:1", "met:2", "louvre:3", "cleveland:4"]
    ix.museum = ["Met", "Met", "Louvre", "Cleveland"]
    return ix


def test_list_questions_are_recognised():
    for q in ["give me the objects of king Ahmose", "show me all New Kingdom objects in the Louvre", "how many scarabs are there",
              "objects of Ramses II", "give me 5 photos like this", "Are there any faience bowls?"]:
        assert L.is_list(q), q
    for q in ["what is this made of?", "Which museum is this object in?", "When is it from?", "tell me about this object", "who is Ahmose"]:
        assert not L.is_list(q), q
    assert L.count_asked("give me 5 pieces made of gold") == 5 and L.count_asked("five objects like this") == 5
    assert L.wants_similar("give me 5 photos like this") and L.about_a_name("who is Ahmose")


def test_find_cards_with_a_misspelt_ruler_and_a_museum():
    ix = small_index()
    groups, fixes, museum = L.query_terms(ix, "show me scarabs of king Ahmos in the Met")
    assert fixes == {"ahmos": "ahmose"} and museum == "Met"
    docs, used = L.find_cards(ix, groups, museum)
    assert docs == [1]                                   # the only Met card with both words
    assert "Click one" in L.list_answer(1, 1, used, fixes, museum, ix, docs)


def test_empty_list_question_asks_what_to_look_for():
    ix = small_index()
    groups, fixes, museum = L.query_terms(ix, "give me 5 photos like this")
    assert groups == [] and "attach its photo" in L.list_answer(0, 0, [], fixes, museum)


def test_counting_questions_and_card_values():
    assert L.stats_dimension("who is the ruler who has biggest number of pieces") == "ruler"
    assert L.stats_dimension("which period has the most objects in the Louvre") == "era"
    assert L.stats_dimension("most common material") == "material"
    assert L.stats_dimension("what is it made of?") is None and L.stats_dimension("give me objects of Ahmose") is None
    card = {"museum": "Met", "fields": [{"label": "Material", "value": "Faience, glazed"}, {"label": "Dynasty", "value": "Dynasty 18"}],
            "derived": [{"label": "Era", "value": "New Kingdom (from the museum's date or period, matched to the project's era table)"},
                        {"label": "Ruler", "value": "Amenhotep III (Q42606), named in the museum's text"},
                        {"label": "Site", "value": "Lisht North -> Lisht (Q287779), approximate match"}]}
    v = L.card_values(card)
    assert v["era"] == ["New Kingdom"] and v["ruler"] == ["Amenhotep III"] and v["site"] == ["Lisht"]
    assert v["material"] == ["Faience"] and v["dynasty"] == ["Dynasty 18"] and v["museum"] == ["Met"]


def test_three_museum_comparison_table():
    assert L.compare_wanted("give me a scarab from each of the three museums and the difference")
    a = {"museum": "Met", "object_number": "1", "fields": [{"label": "Title", "value": "Scarab"}, {"label": "Material", "value": "Steatite"},
         {"label": "Date", "value": "ca. 1550 BCE"}], "derived": [{"label": "Era", "value": "New Kingdom (from the museum's date)"}]}
    b = {"museum": "Louvre", "object_number": "E 2", "fields": [{"label": "Title (English)", "value": "scarab"}, {"label": "Date (English)", "value": "664 BCE"}],
         "derived": [{"label": "Era", "value": "New Kingdom (from the museum's date)"}]}
    t = {r["field"]: r for r in L.compare_table([a, b])}
    assert t["Date"]["differs"] and not t["Period"]["differs"] and t["Material"]["values"] == ["Steatite", ""]
    text = L.compare_answer([a, b], list(t.values()), "scarab", ["Cleveland"])
    assert "not the same one" in text and "differ in date" in text and "agree on period" in text and "Cleveland" in text


def test_followups_with_an_open_object():
    for q, want in [("material", "made of"), ("and the date?", "dated"), ("what about the museum", "museum"), ("where found", "found"),
                    ("dimensions", "dimensions"), ("size of it", "dimensions"), ("tell me more", "Describe")]:
        assert want in (L.expand_followup(q) or ""), q
    for q in ["is it made of gold", "give me objects of Ahmose", "who was Ramses II", "faience bowls in the Louvre please"]:
        assert L.expand_followup(q) is None, q


def test_like_this_with_an_open_object():
    card = {"museum": "Met", "fields": [{"label": "Type", "value": "Figurine, elephant"}, {"label": "Material", "value": "Faience"},
                                         {"label": "Title", "value": "Elephant"}], "derived": [{"label": "Era", "value": "New Kingdom (from the museum's date)"}]}
    assert L.like_this_list("give 5 pieces like this", card) == ["Figurine", "Faience"]
    assert L.like_this_list("objects from the same period", card) == ["New Kingdom"]
    assert L.like_this_list("other pieces from the same museum", card) == ["Met"]
    assert L.like_this_list("give 5 pieces like this", None) is None and L.like_this_list("what is it made of", card) is None


def test_question_shapes():
    assert L.normalize_question("the 18th  dynasty") == "the dynasty 18" and L.normalize_question("XVIII dynasty") == "dynasty 18"
    assert L.date_filter("objects from 1500 BC") == (-1600, -1400) and L.date_filter("objects in 3 museums") is None
    assert L.is_list("I want to see statues of Ramses") and L.is_list("Tutankhamun objects") and L.is_list("scarabs of Thutmose III")
    assert L.is_list("oldest in the Met") and not L.is_list("who was the first king")
    assert L.bare_phrase("gold jewelry in the Met please") and not L.bare_phrase("what is it made of") and not L.bare_phrase("is it gold")
    assert L.small_talk("hello there") and L.small_talk("thx") and L.small_talk("how are you")
    assert L.compare_wanted("compare Met and Louvre scarabs") and not L.compare_wanted("how many scarabs in the Louvre vs the Met")


def test_misspellings_far_from_the_first_letter():
    ix = small_index()
    ix.post["ivory"] = (np.asarray([0, 3], dtype=np.int32), np.ones(2, dtype=np.float32)); ix.idf["ivory"] = 1.0
    ix.post["faience"] = (np.asarray([1, 2], dtype=np.int32), np.ones(2, dtype=np.float32)); ix.idf["faience"] = 1.0
    ix._fz = None
    assert ix.close_words("lovry")[0][0] == "ivory"          # wrong first letter + swapped letters
    assert ix.close_words("faeince")[0][0] == "faience"      # swapped letters
    assert ix.close_words("zzzzzz") == []


def test_slips_in_the_words_of_the_question():
    ix = small_index()
    fix = lambda q: L.fix_control_words(ix, q)
    assert fix("show me objcts of Ahmose") == "show me objects of Ahmose"          # a missing letter
    assert fix("waht is the oldest object") == "what is the oldest object"         # two letters swapped
    assert fix("tell me abuot the Midle Kingdom") == "tell me about the Midle Kingdom"
    assert fix("which dynasty has the fewest objects") == "which dynasty has the fewest objects"   # 'fewest' is not 'newest'
    assert fix("what was found at Lihst?") == "what was found at Lihst?"           # a capital inside the sentence is a name, not 'list'
    assert fix("compare Met and Luvre scarabs") == "compare Met and louvre scarabs"
    assert fix("helo") == "hello" and fix("scarab") == "scarab"


def test_kings_with_one_name():
    class St:
        by = {"ruler": {"Thutmose I": [1], "Thutmose III": [2, 3, 4], "Thutmose III–Amenhotep II": [5], "Seti I": [6], "Ramesses II": [7, 8], "Ramesses III": [9], "Hatshepsut": [10]}}
    st = St()
    assert set(L.ruler_choices(st)) == {"thutmose", "rameses"}                 # Seti has one king here, Hatshepsut none with a number
    assert L.ruler_choice(st, "tell me about Thutmose")[0] == "ask"
    assert L.ruler_choice(st, "objects of Ramses")[0] == "ask"                  # another spelling of Ramesses
    assert L.ruler_choice(st, "tell me about Thutmose 3") == ("resolved", "tell me about Thutmose III")
    assert L.ruler_choice(st, "Ramses the second and Thutmose I") == ("resolved", "Ramesses II and Thutmose I")
    assert L.ruler_choice(st, "tell me about Hatshepsut") is None
    assert L.NUMBER_ONLY_RX.search("the third") and L.NUMBER_ONLY_RX.search("3") and not L.NUMBER_ONLY_RX.search("tell me about it")


def test_this_period_and_fame():
    card = {"museum": "Met", "fields": [], "derived": [{"label": "Era", "value": "New Kingdom"}]}
    assert L.resolve_this_period("the most famous rulers of this period", card).endswith("of the New Kingdom")
    assert L.resolve_this_period("which kings in this era", card).endswith("in the New Kingdom")
    assert L.resolve_this_period("what is this made of", card) == "what is this made of"
    assert L.FAME_RX.search("who was the most famous king")


def test_direct_field_answers_and_html():
    import examplelib as E
    assert E.unhtml("&lt;em&gt;Wedjat&lt;/em&gt; eye amulet") == "Wedjat eye amulet"
    assert L.field_question("from which period") == "era"
    assert L.field_question("how big is it") == "size"
    assert L.field_question("show me 5 like this") is None
    assert L.field_question("which period has the most objects") is None
    card = {"museum": "Met", "object_number": "1.1", "fields": [{"label": "Title", "value": "Bowl"}, {"label": "Period", "value": "New Kingdom"},
            {"label": "Date", "value": "ca. 1400 BCE"}], "derived": []}
    assert L.direct_answer(card, "era").startswith("It is from the New Kingdom")
    assert "does not give the material" in L.direct_answer(card, "material")
