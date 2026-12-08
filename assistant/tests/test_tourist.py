import tourist as T


def test_object_number_after_title_goes():
    assert T.tidy("The record that fits this photo best is the Met's “Dwarf amulet” (59.100.6). It is small.") == "The record that fits this photo best is the Met's “Dwarf amulet”. It is small."
    assert T.tidy("the Louvre's “amulet” (E 4348).") == "the Louvre's “amulet”."


def test_dates_and_names_stay():
    s = "The date is 664–332 BCE (Late Period). The credit line reads “Rogers Fund, 1915”."
    assert T.tidy(s) == s
    assert T.tidy("Mentioned as “Relief fragments (41), tomb of X”.") == "Mentioned as “Relief fragments (41), tomb of X”."


def test_project_wording_and_loaded_remark():
    assert T.tidy("The Louvre's data (location data loaded 13 Nov 2026) lists it as not on display.") == "The Louvre's data lists it as not on display."
    assert T.tidy("The date in the Louvre's data is, in the project's English translation, 332–30 BCE.") == "The date in the Louvre's data is 332–30 BCE."
    assert T.tidy("from Egypt › Upper Egypt › Thebes.") == "from Egypt, Upper Egypt, Thebes."


def test_empty_is_safe():
    assert T.tidy("") == "" and T.tidy(None) is None
