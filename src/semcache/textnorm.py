import re
import unicodedata

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s]")


def clean(text) -> str:
    """Whitespace clean-up applied to every question during preprocessing."""
    return _WS.sub(" ", str(text)).strip()


def exact_key(text) -> str:
    """Key used by the exact-match baseline cache: case, punctuation and spacing are ignored."""
    t = unicodedata.normalize("NFKC", str(text)).lower()
    t = _PUNCT.sub(" ", t)
    return _WS.sub(" ", t).strip()
