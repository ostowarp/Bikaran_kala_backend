"""Normalize a place name so that two spellings compare equal."""

import unicodedata

_REPLACE = {
    "\u064a": "\u06cc",  # Arabic yeh to Persian yeh
    "\u0643": "\u06a9",  # Arabic kaf to Persian kaf
}
_DROP = {
    "\u0640",  # tatweel
    "\u200c",  # zero width non-joiner
}


def normalize_title(text):
    """Return text in a form that is safe to compare.

    Arabic yeh and kaf become the Persian letters. Diacritics, tatweel,
    zero width non-joiners and all white space are removed. Words such
    as the province prefix are kept on purpose. None gives an empty
    string.
    """
    if not text:
        return ""
    kept = []
    for char in str(text):
        if char in _DROP or char.isspace():
            continue
        if unicodedata.category(char) == "Mn":
            continue
        kept.append(_REPLACE.get(char, char))
    return "".join(kept)