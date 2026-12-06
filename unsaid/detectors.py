"""Rule-based detectors for hidden context.

Each detector looks for a pattern that usually means the speaker knows something
the sentence doesn't say. Detectors are deliberately simple and transparent so
anyone can read why a phrase was flagged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Gap:
    """One piece of context the message relies on but doesn't state."""

    phrase: str            # text in the message that triggered the flag
    start: int             # character offset in the message
    category: str          # e.g. "unresolved-reference"
    missing: list[str]     # what the listener would need to know
    question: str          # a clarifying question the listener could ask
    weight: float = 1.0    # base importance, before the setting adjusts it
    count: int = 1         # how many times the phrase appears
    score: float = field(default=0.0)


# ---------------------------------------------------------------------------
# 1. Back-references to earlier conversations ("like you said", "as usual")
# ---------------------------------------------------------------------------
BACK_REFERENCES = [
    (r"\b(?:like|as|what|how) (?:you|i|we|he|she|they|(?:the|my|your) [a-z]+) (?:said|told|showed|asked|discussed|mentioned|explained)(?: me| you| us)?\b",
     ["which instruction exactly", "whether it was followed step by step"],
     "Which part of what was said did you follow, and was anything different?"),
    (r"\bthe usual( way| place| one)?\b",
     ["what 'usual' refers to"],
     "What is 'the usual' here, exactly?"),
    (r"\b(same as|like|from) (before|last time)\b",
     ["what happened before", "whether anything changed since"],
     "What happened last time, and is anything different now?"),
    (r"\b(?:we|you|i) (?:talked|spoke|chatted) about\b",
     ["the earlier conversation", "what was concluded then"],
     "I may not have that conversation in front of me. What was it about, and what did we decide?"),
    (r"\byou know (the|that|what)\b",
     ["the thing the speaker assumes you know"],
     "I might not know which one you mean. Can you name it?"),
]

# ---------------------------------------------------------------------------
# 2. Vague objects ("it", "the app", "that thing") with no antecedent
# ---------------------------------------------------------------------------
VAGUE_NOUNS = [
    (r"\b(?:the|that|this)(?: [a-z]+)? (app|thing|stuff|site|website|program|software|form|button|page|link|file|setting|option|account|bug|issue|problem|error)\b",
     ["which exact {noun}", "where it is"],
     "Which '{phrase}' exactly? What is it called, and where is it?"),
    (r"\b(something|somewhere|someone|somehow)\b",
     ["the specific {noun}"],
     "When you say '{phrase}', what specifically?"),
]

PRONOUNS = r"\b(it|that|this|they|them|there)\b"

# ---------------------------------------------------------------------------
# 3. Action verbs that hide the how / where / which details
# ---------------------------------------------------------------------------
ACTION_SLOTS: dict[str, tuple[list[str], str]] = {
    "install":  (["where (phone, computer, browser)", "from which store or site", "which version or account"],
                 "Where did you install it, from where, and what do you see when you open it?"),
    "download": (["from which site or store", "where the file went"],
                 "Where did you download it from, and where did it save?"),
    "text":     (["exact words sent", "to which app or number", "what came back"],
                 "What exactly did you type, and what did it reply?"),
    "type":     (["exact words typed", "into which box or app"],
                 "What exactly did you type, and where?"),
    "ask":      (["exact wording of the question", "who or what was asked", "the answer received"],
                 "What exact words did you use, and what answer did you get?"),
    "send":     (["what was sent", "to whom", "through which channel"],
                 "What did you send, to whom, and how?"),
    "click":    (["which button or link", "what happened after"],
                 "Which button did you click, and what appeared next?"),
    "fix":      (["what was broken", "what was changed"],
                 "What was wrong before, and what did you change?"),
    "update":   (["what was updated", "from which version to which"],
                 "What got updated, and does anything look different now?"),
    "try":      (["what was tried", "what the result was"],
                 "What did you try, step by step, and what happened?"),
    "set up":   (["which settings were chosen", "on which device or account"],
                 "Which options did you pick while setting it up?"),
    "sign up":  (["with which email or account", "on which site"],
                 "Which email or account did you sign up with?"),
    "log in":   (["with which account", "on which device"],
                 "Which account did you log in with?"),
    "call":     (["who was called", "what was said"],
                 "Who did you talk to, and what did they say?"),
    "pay":      (["how much", "to whom", "by which method"],
                 "How much did you pay, to whom, and how?"),
    "use":      (["which tool or version", "how it was used"],
                 "Which one did you use, and how did you use it?"),
}

# irregular past forms the simple suffix rule would miss
IRREGULAR = {"sent": "send", "paid": "pay"}

# ---------------------------------------------------------------------------
# 4. Fuzzy quantities and times
# ---------------------------------------------------------------------------
FUZZY = [
    (r"\b(?:still )?the same\b",
     ["what 'the same' looks like", "compared to when"],
     "What does it look like right now, and what were you hoping would change?"),
    (r"\b(soon|later|recently|a while ago|the other day|earlier)\b",
     ["the actual date or time"],
     "Roughly when, a date or a day of the week?"),
    (r"\b(a few|some|a lot|many|a bit|a little|several)\b",
     ["the actual amount"],
     "About how many or how much?"),
    (r"\b(doesn't|does not|didn't|did not|won't|isn't) work(ing)?\b|\bnot working\b|\b(is |it's )?broken\b",
     ["what was expected", "what happened instead", "any error message"],
     "What did you expect to happen, and what happened instead? Was there a message on screen?"),
]


def _verb_forms(base: str) -> str:
    """Regex matching past-tense forms of a (possibly multi-word) verb.

    Past tense is the signal we want: "I installed it" reports something the
    speaker did (and knows the details of). "Can you install it" is a request,
    where the details are the listener's to choose.
    """
    parts = base.split()
    head, tail = parts[0], " ".join(parts[1:])
    stem = head[:-1] if head.endswith("e") else head
    forms = {stem + "ed"}
    if head.endswith("y") and head[-2] not in "aeiou":
        forms = {head[:-1] + "ied"}
    if re.search(r"[^aeiou][aeiou][bdgkmnpt]$", head) and head not in {"text"}:  # stop -> stopped
        forms |= {head + head[-1] + "ed"}
    if " " in base:  # "set up", "log in": past == base for these
        forms |= {head, head + "ged" if head == "log" else head}
    forms |= {k for k, v in IRREGULAR.items() if v == head}
    alt = "|".join(sorted(forms, key=len, reverse=True))
    return rf"\b(?:{alt})" + (rf"\s+{tail}\b" if tail else r"\b")


def detect(message: str) -> list[Gap]:
    """Return every gap found in ``message`` (unsorted, unscored)."""
    gaps: list[Gap] = []
    text = message

    for pattern, missing, question in BACK_REFERENCES:
        for m in re.finditer(pattern, text, re.I):
            gaps.append(Gap(m.group(0), m.start(), "back-reference", missing, question, 1.3))

    for pattern, missing, question in VAGUE_NOUNS:
        for m in re.finditer(pattern, text, re.I):
            noun = m.group(1)
            phrase = re.sub(r"^(the|that|this) ", "", m.group(0), flags=re.I)
            gaps.append(Gap(m.group(0), m.start(), "vague-object",
                            [s.format(noun=noun) for s in missing],
                            question.format(noun=noun, phrase=phrase), 1.1))

    for base, (missing, question) in ACTION_SLOTS.items():
        for m in re.finditer(_verb_forms(base), text, re.I):
            weight = 1.0 * _specificity_discount(text, m.start())
            gaps.append(Gap(m.group(0), m.start(), "hidden-details", missing, question, weight))

    for pattern, missing, question in FUZZY:
        for m in re.finditer(pattern, text, re.I):
            gaps.append(Gap(m.group(0), m.start(), "fuzzy", missing, question, 0.8))

    # Pronouns: only flag the first few that aren't already covered by another gap,
    # and only when the message itself never names a concrete object.
    covered = {(g.start, g.start + len(g.phrase)) for g in gaps}
    pronoun_hits = 0
    for m in re.finditer(PRONOUNS, text, re.I):
        if any(a <= m.start() < b for a, b in covered):
            continue
        if m.group(0).lower() in {"that", "this"} and _followed_by_noun(text, m.end()):
            continue  # "that file" is handled as a vague object
        gaps.append(Gap(m.group(0), m.start(), "unresolved-reference",
                        [f"what '{m.group(0)}' refers to"],
                        f"When you say '{m.group(0)}', what exactly do you mean?", 1.2))
        pronoun_hits += 1
        if pronoun_hits >= 3:
            break

    return _dedupe(gaps)


def _specificity_discount(text: str, pos: int) -> float:
    """Lower the weight when the surrounding clause already names specifics.

    Proper names, numbers and quoted text are signs the speaker *did* say the
    details, e.g. "I texted 'summarize my lease' to Claude on my iPhone".
    """
    start = max(text.rfind(c, 0, pos) for c in ".,;!?\n") + 1
    ends = [i for i in (text.find(c, pos) for c in ".,;!?\n") if i != -1]
    clause = text[start:min(ends) if ends else len(text)]
    words = clause.split()
    specifics = sum(
        1 for i, w in enumerate(words)
        if re.search(r"\d", w) or w[:1] in "\"'\u201c" or (i > 0 and w[:1].isupper() and w != "I")
    )
    return max(0.3, 1.0 - 0.25 * specifics)


def _followed_by_noun(text: str, pos: int) -> bool:
    nxt = re.match(r"\s+([a-z]+)", text[pos:], re.I)
    return bool(nxt) and nxt.group(1).lower() not in {
        "is", "was", "will", "would", "can", "could", "should", "and", "but", "to", "i", "you",
    }


def _dedupe(gaps: list[Gap]) -> list[Gap]:
    """Drop overlapping duplicates and merge repeats of the same phrase.

    "it ... it ... it" becomes one gap with count=3 and a slightly higher weight,
    since an unexplained word used three times is a bigger problem than once.
    """
    by_pos: dict[tuple[int, str], Gap] = {}
    for g in sorted(gaps, key=lambda g: (g.start, -g.weight)):
        by_pos.setdefault((g.start, g.category), g)
    merged: dict[tuple[str, str], Gap] = {}
    for g in by_pos.values():
        key = (g.phrase.lower(), g.category)
        if key in merged:
            first = merged[key]
            first.count += 1
            first.weight = round(min(first.weight * 1.15, 2.0), 2)
        else:
            merged[key] = g
    return sorted(merged.values(), key=lambda g: g.start)
