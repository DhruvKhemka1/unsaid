"""Turn plain text into true/false statements and the reasoning between them.

This is the transparent, rule-based extractor. It reads explicit reasoning
words only:

    if X (then) Y      X only if Y      Y unless X      either X or Y
    X, so Y            X, therefore Y   Y because X     since X, Y
    not / n't / never  (negation)       and / or        (inside a clause)

Everything else is a stated fact. Each distinct clause becomes an atom, a plain
statement that is either true or false; "it works" and "it doesn't work" share
one atom, negated. Messy real conversations need the Claude extractor
(``unsaid.llm.extract_argument_with_claude``); both produce the same
:class:`~unsaid.logic.Argument` for the checker.
"""

from __future__ import annotations

import re

from .logic import Argument, Formula, Statement

CONCLUSION = (r"so|therefore|thus|hence|consequently|which means|that means|this means|"
              r"meaning|that's why|that is why|it follows that|so that means")
CONTRACTIONS = {
    "can't": "can", "cannot": "can", "won't": "will", "don't": "do", "doesn't": "does", "didn't": "did",
    "isn't": "is", "aren't": "are", "wasn't": "was", "weren't": "were", "hasn't": "has",
    "haven't": "have", "hadn't": "had", "shouldn't": "should", "wouldn't": "would", "couldn't": "could",
    "mustn't": "must", "ain't": "is",
}
NEGATION = re.compile(r"\b(?:not|never|no longer)\b", re.I)
# Words that don't change which statement it is ("it should work" ~ "it works").
FILLER = {
    "is", "are", "was", "were", "be", "been", "being", "am", "do", "does", "did", "will", "would",
    "should", "must", "can", "could", "may", "might", "shall", "has", "have", "had", "the", "a", "an",
    "really", "actually", "still", "just", "definitely", "probably", "then", "also", "surely", "clearly",
    "obviously", "certainly", "well", "um", "uh", "like",
}


def _stem(word: str) -> str:
    for suffix, minlen in (("ing", 6), ("ied", 5), ("ed", 5), ("es", 5), ("s", 4)):
        if word.endswith(suffix) and len(word) >= minlen and not word.endswith("ss"):
            base = word[: -len(suffix)]
            if suffix == "ied":
                return base + "y"
            if len(base) > 2 and base[-1] == base[-2] and base[-1] not in "ls":  # stopped -> stop
                base = base[:-1]
            return base
    return word


def _clean(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" ,;:-\"'“”")
    return re.sub(r"^(?:and|but|then|also|plus|well|ok|okay|so)\s+", "", text, flags=re.I).strip(" ,")


def _polarity(clause: str) -> tuple[str, bool, str]:
    """(key, negated, positive_text) for a simple clause."""
    text = clause.replace("’", "'")
    negated = False
    words = []
    for w in text.split():
        lw = w.lower().strip(".,!?")
        if lw in CONTRACTIONS and lw not in ("cannot",) and lw.endswith("n't") or lw in ("cannot",):
            negated = not negated
            words.append(CONTRACTIONS[lw])
        elif lw in ("not", "never"):
            negated = not negated
        elif lw == "no" and words and words[-1].lower() == "longer":
            pass
        else:
            words.append(w)
    positive = " ".join(words)
    positive = re.sub(r"\bno longer\b", "", positive, flags=re.I)
    if re.search(r"\bno longer\b", text, re.I):
        negated = not negated
    tokens = re.findall(r"[a-z0-9']+", positive.lower().replace("'s", " is").replace("'re", " are")
                        .replace("'ll", " will").replace("'ve", " have").replace("'d", " would"))
    key = " ".join(_stem(t) for t in tokens if t not in FILLER)
    return key, negated, _clean(positive)


class _Builder:
    def __init__(self) -> None:
        self.atoms: dict[str, str] = {}      # id -> text
        self.by_key: dict[str, str] = {}     # normalized key -> id
        self.positive_seen: set[str] = set()

    def atom(self, clause: str) -> Formula | None:
        clause = _clean(clause)
        key, negated, positive = _polarity(clause)
        if not key:
            return None
        if key not in self.by_key:
            aid = self._next_id()
            self.by_key[key] = aid
            self.atoms[aid] = positive if not negated else f"{positive}"
        aid = self.by_key[key]
        if not negated and aid not in self.positive_seen:
            self.atoms[aid] = clause   # prefer the speaker's own positive wording
            self.positive_seen.add(aid)
        f = ("atom", aid)
        return ("not", f) if negated else f

    def _next_id(self) -> str:
        n = len(self.atoms)
        return chr(ord("A") + n) if n < 26 else f"A{n - 25}"

    def clause(self, text: str) -> Formula | None:
        """A clause, possibly with if/unless/only if/either-or/and/or inside."""
        t = _clean(text)
        if not t:
            return None
        m = re.match(r"^if (.+?),?\s+then\s+(.+)$", t, re.I) or re.match(r"^if ([^,]+),\s*(.+)$", t, re.I)
        if m:
            return self._bin("imp", m.group(1), m.group(2))
        m = re.match(r"^(.+?)\s+only if\s+(.+)$", t, re.I)
        if m:
            return self._bin("imp", m.group(1), m.group(2))
        m = re.match(r"^(.+?),?\s+unless\s+(.+)$", t, re.I)
        if m:
            a, b = self.clause(m.group(2)), self.clause(m.group(1))
            return ("imp", ("not", a), b) if a and b else None
        m = re.match(r"^(.{6,}?)\s+if\s+(.{4,})$", t, re.I)
        if m and not re.search(r"\b(?:ask|asked|wonder|wondered|know|check|checked|see|tell|told)\s*$", m.group(1), re.I):
            return self._bin("imp", m.group(2), m.group(1))
        m = re.match(r"^either (.+?),? or (.+)$", t, re.I)
        if m:
            return self._bin("or", m.group(1), m.group(2))
        for word, op in ((" or ", "or"), (" and ", "and"), (" but ", "and")):
            parts = re.split(rf",?{word}", t, maxsplit=1, flags=re.I)
            if len(parts) == 2 and all(len(p.split()) >= 2 for p in parts):
                return self._bin(op, parts[0], parts[1])
        return self.atom(t)

    def _bin(self, op: str, x: str, y: str) -> Formula | None:
        a, b = self.clause(x), self.clause(y)
        if a and b:
            return (op, a, b)
        return a or b


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?;])\s+|\n+", text)
    return [p.strip().rstrip(".!?;").strip() for p in parts if p.strip().rstrip(".!?;").strip()]


def extract(text: str) -> Argument:
    """Rule-based extraction of premises and conclusions from ``text``."""
    b = _Builder()
    premises: list[Statement] = []
    conclusions: list[Statement] = []

    def add(kind: str, clause: str) -> None:
        f = b.clause(clause)
        if f is None:
            return
        s = Statement(f, _clean(clause), "stated" if kind == "premise" else "conclusion")
        (premises if kind == "premise" else conclusions).append(s)

    for sent in _sentences(text):
        m = re.match(r"^(?:because|since)\s+(.+?),\s*(.+)$", sent, re.I)
        if m:
            add("premise", m.group(1))
            add("conclusion", m.group(2))
            continue
        m = re.match(rf"^(.*?)(?:^|,\s*|;\s*|\s+and\s+|\s+)(?:{CONCLUSION})\b,?\s+(.+)$", sent, re.I)
        if m and (m.group(1) == "" or re.search(rf"(?:,|\band)\s*(?:{CONCLUSION})\b", sent, re.I)
                  or re.match(rf"^(?:{CONCLUSION})\b", sent, re.I)):
            if m.group(1).strip():
                add("premise", m.group(1))
            add("conclusion", m.group(2))
            continue
        m = re.match(r"^(.+?),?\s+(?:because|since)\s+(.+)$", sent, re.I)
        if m:
            add("premise", m.group(2))
            add("conclusion", m.group(1))
            continue
        add("premise", sent)

    # A conclusion that is literally one of the premises is kept (and flagged as circular).
    return Argument(b.atoms, premises, conclusions, source="rules")
