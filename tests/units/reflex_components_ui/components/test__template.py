"""Tests of what the templates of rx.ui parts share."""

from reflex_components_ui.components._template import _STRINGS


def test_strings_are_found_in_each_quote_with_their_escapes():
    """Each string, its escaped quotes included, is found whole, and nothing else is."""
    code = r"""f("a\"b", 'c\'d', `e\`f`, g) + "\\" + h"""
    assert _STRINGS.sub('""', code) == 'f("", "", "", g) + "" + h'


def test_an_unclosed_string_is_scanned_in_linear_time():
    """A quote that is never closed, before many escapes, is left as it is at once.

    Matching a backslash both as an escape and as a character of its own made the
    search try every split of the escapes: forty of them never finished.
    """
    code = '"' + "\\a" * 40
    assert _STRINGS.sub('""', code) == code
