"""Reference normalisation and text similarity (deterministic, standard library only)."""

import re
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher

_NON_ALNUM = re.compile(r"[^A-Z0-9]")
_DIGITS = re.compile(r"\d{4,}")
_TOKEN = re.compile(r"[a-z0-9]+")
# Words that carry no identifying meaning in narratives.
_STOPWORDS = frozenset(["a", "an", "and", "the", "of", "to", "for", "from", "by", "on", "in", "at", "with", "via", "no", "ref", "reference", "kes", "ksh", "kshs", "ltd", "limited", "co", "company", "payment", "payments", "being", "paid", "txn", "transaction", "trf", "transfer"])


def norm_ref(ref: str | None) -> str:
    """Upper-case, letters and digits only: 'chq-004512 ' -> 'CHQ004512'."""
    return _NON_ALNUM.sub("", (ref or "").upper())


def ref_core(ref: str | None) -> str:
    """The longest run of 4+ digits without leading zeros: 'CHQ004512' -> '4512', 'DEP2610001' -> '2610001'.
    Lets a bank cheque number match the cashbook's 'CHQ...' reference."""
    runs = _DIGITS.findall(norm_ref(ref))
    if not runs:
        return ""
    return max(runs, key=len).lstrip("0") or "0"


def compare_refs(a: str | None, b: str | None) -> dict:
    """Explainable reference comparison.

    verdict: 'equal' | 'core_equal' | 'similar' | 'different' | 'missing'
    """
    na, nb = norm_ref(a), norm_ref(b)
    if not na or not nb:
        return {"bank": a, "book": b, "normalised": [na, nb], "similarity": "0.00", "verdict": "missing"}
    if na == nb:
        return {"bank": a, "book": b, "normalised": [na, nb], "similarity": "1.00", "verdict": "equal"}
    ca, cb = ref_core(a), ref_core(b)
    if ca and ca == cb and len(ca) >= 4:
        return {"bank": a, "book": b, "normalised": [na, nb], "similarity": "1.00", "verdict": "core_equal",
                "core": ca}
    sim = ratio(na, nb)
    return {"bank": a, "book": b, "normalised": [na, nb], "similarity": str(sim),
            "verdict": "similar" if sim >= Decimal("0.80") else "different"}


def ratio(a: str, b: str) -> Decimal:
    if not a or not b:
        return Decimal("0.00")
    return Decimal(str(SequenceMatcher(None, a, b, autojunk=False).ratio())).quantize(Decimal("0.01"), ROUND_HALF_UP)


def tokens(text: str | None) -> list[str]:
    return [t for t in _TOKEN.findall((text or "").lower()) if t not in _STOPWORDS and not t.isdigit()]


def description_similarity(a: str | None, b: str | None) -> Decimal:
    """Max of the Dice coefficient on word sets and the character ratio on sorted words (0.00-1.00)."""
    ta, tb = set(tokens(a)), set(tokens(b))
    if not ta or not tb:
        return Decimal("0.00")
    dice = Decimal(2 * len(ta & tb)) / Decimal(len(ta) + len(tb))
    char = ratio(" ".join(sorted(ta)), " ".join(sorted(tb)))
    return max(dice, char).quantize(Decimal("0.01"), ROUND_HALF_UP)


def contains_any(text: str | None, phrases: tuple[str, ...]) -> str | None:
    """Return the first phrase found as whole words in text (case-insensitive)."""
    t = " " + " ".join(_TOKEN.findall((text or "").lower())) + " "
    for p in phrases:
        if f" {p} " in t:
            return p
    return None
