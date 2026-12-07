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
    start: int             # character offset of the first occurrence
    category: str          # e.g. "unresolved-reference"
    missing: list[str]     # what the listener would need to know
    question: str          # a clarifying question the listener could ask
    weight: float = 1.0    # base importance, before the setting adjusts it
    count: int = 1         # how many times the phrase appears
    score: float = 0.0
    spans: list[tuple[int, int]] = field(default_factory=list)  # every occurrence

    def __post_init__(self) -> None:
        if not self.spans:
            self.spans = [(self.start, self.start + len(self.phrase))]


# ---------------------------------------------------------------------------
# 1. Back-references to earlier conversations ("like you said", "as usual")
# ---------------------------------------------------------------------------
BACK_REFERENCES = [
    (r"\b(?:like|as|what|how) (?:you|i|we|he|she|they|(?:the|my|your) [a-z]+) "
     r"(?:said|told|showed|asked|discussed|mentioned|explained)"
     r"(?: me| you| us)?\b",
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
# 2. Vague objects ("the app", "that thing") with no name attached
# ---------------------------------------------------------------------------
VAGUE_NOUN_WORDS = (
    "app|thing|stuff|site|website|program|software|form|button|page|link|file|"
    "setting|option|account|bug|issue|problem|error"
)
VAGUE_NOUNS = [
    (rf"\b(?:the|that|this)(?: ([A-Za-z0-9.'-]+))? ({VAGUE_NOUN_WORDS})\b",
     ["which exact {noun}", "where it is"],
     "Which '{phrase}' exactly? What is it called, and where is it?"),
    (r"\b(something|somewhere|someone|somehow)\b",
     ["the specific {noun}"],
     "When you say '{phrase}', what specifically?"),
]

PRONOUNS = r"\b(it|that|this|they|them|there)\b"

# Pronouns that don't point at anything ("it's raining", "there is a ...").
EXPLETIVE_AFTER = {
    "it": re.compile(
        r"^\s*(?:'s|’s|\s+is|\s+was)\s+(?:raining|snowing|sunny|cold|hot|warm|late|early|"
        r"fine|ok|okay|time|true|possible|impossible|important|hard|easy|likely|unlikely|"
        r"clear|obvious|weird|strange|funny)\b"
        r"|^\s+(?:seems|seemed|appears|appeared|looks like|turns out|turned out)\b", re.I),
    "there": re.compile(r"^\s*(?:'s|’s|\s+is|\s+are|\s+was|\s+were|\s+seems?|\s+will be)\b", re.I),
}
# "that" introducing a clause ("she said that ...", "the file that I sent").
COMPLEMENTIZER_BEFORE = re.compile(
    r"\b(?:said|says|say|think|thought|know|knew|hope|hoped|mean|means|meant|sure|"
    r"realized?|noticed?|told \w+|so|such|believe|guess|feel|felt|seems|wish)\s*$", re.I)
SUBJECT_PRONOUNS = {"i", "you", "we", "he", "she", "they", "it", "my", "your", "our"}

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

ABBREVIATIONS = {"dr", "mr", "mrs", "ms", "st", "prof", "jr", "sr", "vs", "e.g", "i.e", "etc"}


# ---------------------------------------------------------------------------
# Helpers: names, specifics, antecedents
# ---------------------------------------------------------------------------
_WORD = re.compile(r"[\"'“‘]?[A-Za-z0-9][\w.'’@/#$:-]*")


def _words(text: str) -> list[tuple[int, str, bool]]:
    """(offset, word, sentence_initial) for every word in ``text``."""
    out: list[tuple[int, str, bool]] = []
    prev, prev_end = "", 0
    for m in _WORD.finditer(text):
        between = text[prev_end:m.start()]
        initial = not out or bool(re.search(r"[!?\n]", between)) or (
            prev.endswith(".") and prev.rstrip(".").lower() not in ABBREVIATIONS)
        out.append((m.start(), m.group(0), initial))
        prev, prev_end = m.group(0), m.end()
    return out


def _is_named(word: str, initial: bool) -> bool:
    """A word that names something specific: a proper noun, number, quote or identifier."""
    if word[:1] in "\"'“‘":
        return True
    core = word.strip(".,;:!?'’")
    if not core or core == "I" or core.startswith("I'") or core.startswith("I’"):
        return False
    if re.search(r"\d", core) or re.search(r"[_@/]|\.\w", core) or core[0] == "#":
        return True
    return core[0].isupper() and not initial


def named_spans(text: str) -> list[tuple[int, int]]:
    """Character spans of named specifics in ``text``."""
    return [(o, o + len(w)) for o, w, init in _words(text) if _is_named(w, init)]


def _has_antecedent(before: str, context: str) -> bool:
    """Does the text before a pronoun (or the earlier conversation) name something?"""
    return bool(named_spans(before)) or bool(named_spans(context))


def _clause_bounds(text: str) -> list[int]:
    """Offsets where a clause ends: , ; ! ? newline, or a sentence-ending period."""
    out = [m.start() for m in re.finditer(r"[,;!?\n]", text)]
    for m in re.finditer(r"\.(?=\s|$)", text):
        word = re.findall(r"[\w.]+$", text[:m.start()])
        if not word or word[0].lower() not in ABBREVIATIONS:
            out.append(m.start())
    return sorted(out)


def _specificity_discount(text: str, pos: int) -> float:
    """Lower the weight when the surrounding clause already names specifics.

    Proper names, numbers and quoted text are signs the speaker *did* say the
    details, e.g. "I texted 'summarize my lease' to Claude on my iPhone".
    """
    bounds = _clause_bounds(text)
    start = max([b + 1 for b in bounds if b < pos], default=0)
    end = min([b for b in bounds if b >= pos], default=len(text))
    clause = text[start:end]
    named = sum(1 for o, w, init in _words(text)
                if start <= o < end and _is_named(w, init))
    possessed = len(re.findall(r"\bmy \w+", clause, re.I))
    return max(0.2, 1.0 - 0.3 * named - 0.15 * possessed)


def _followed_by_noun(text: str, pos: int) -> bool:
    nxt = re.match(r"\s+([a-z]+)", text[pos:], re.I)
    return bool(nxt) and nxt.group(1).lower() not in {
        "is", "was", "will", "would", "can", "could", "should", "and", "but", "to", "so",
        "of", "in", "on", "at", "for", "with", "too", "again", "one", "now", "please",
    } | SUBJECT_PRONOUNS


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
    if tail:  # "set up", "log in", "sign up": "set" is its own past tense
        forms |= {head}
    forms |= {k for k, v in IRREGULAR.items() if v == head}
    alt = "|".join(sorted(forms, key=len, reverse=True))
    return rf"\b(?:{alt})" + (rf"\s+{tail}\b" if tail else r"\b")


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------
def detect(message: str, context: str = "") -> list[Gap]:
    """Return every gap found in ``message`` (unsorted, unscored).

    ``context`` is earlier conversation the listener can also see. Names in it
    resolve pronouns and vague objects, and it softens back-references.
    """
    gaps: list[Gap] = []
    text = message

    back_weight = 1.3 * (0.5 if context.strip() else 1.0)
    for pattern, missing, question in BACK_REFERENCES:
        for m in re.finditer(pattern, text, re.I):
            gaps.append(Gap(m.group(0), m.start(), "back-reference", missing, question, back_weight))

    words = _words(text)
    initial_at = {o: init for o, _, init in words}
    for pattern, missing, question in VAGUE_NOUNS:
        for m in re.finditer(pattern, text, re.I):
            noun = m.group(m.lastindex)
            if m.lastindex == 2 and m.group(1):
                mod_start = m.start(1)
                if _is_named(m.group(1), initial_at.get(mod_start, False)):
                    continue  # "the Chase app" names the app
            after = text[m.end():]
            if re.match(r"\s*(?:called|named|titled)\b|\s*[\"'“(]", after, re.I):
                continue  # "the app called Lexi", "the file 'notes.txt'"
            if re.search(rf"\b[A-Z][\w.'-]*\s+{re.escape(noun)}\b", context) or \
                    re.search(rf"\b{re.escape(noun)}\s+(?:called|named)\b", context, re.I):
                continue  # the earlier conversation already named it
            phrase = re.sub(r"^(the|that|this) ", "", m.group(0), flags=re.I)
            gaps.append(Gap(m.group(0), m.start(), "vague-object",
                            [s.format(noun=noun) for s in missing],
                            question.format(noun=noun, phrase=phrase), 1.1))

    for base, (missing, question) in ACTION_SLOTS.items():
        for m in re.finditer(_verb_forms(base), text, re.I):
            weight = round(1.0 * _specificity_discount(text, m.start()), 2)
            gaps.append(Gap(m.group(0), m.start(), "hidden-details", missing, question, weight))

    for pattern, missing, question in FUZZY:
        for m in re.finditer(pattern, text, re.I):
            gaps.append(Gap(m.group(0), m.start(), "fuzzy", missing, question, 0.8))

    # Pronouns: skip ones already inside another gap, ones that don't point at
    # anything ("it's raining"), clause-introducing "that", and ones whose
    # referent was named earlier in the message or the conversation.
    covered = [s for g in gaps for s in g.spans]
    for m in re.finditer(PRONOUNS, text, re.I):
        word = m.group(0).lower()
        if any(a <= m.start() < b for a, b in covered):
            continue
        if word in EXPLETIVE_AFTER and EXPLETIVE_AFTER[word].match(text[m.end():]):
            continue
        if word in {"that", "this"}:
            if _followed_by_noun(text, m.end()):
                continue  # "that file" is handled as a vague object
            nxt = re.match(r"\s+(\w+)", text[m.end():])
            if word == "that" and (COMPLEMENTIZER_BEFORE.search(text[:m.start()]) or
                                   (nxt and nxt.group(1).lower() in SUBJECT_PRONOUNS)):
                continue  # "she said that ...", "the one that I sent"
        if word in {"it", "they", "them"} and _has_antecedent(text[:m.start()], context):
            continue
        if word == "there" and _has_antecedent(text[:m.start()], context):
            continue
        gaps.append(Gap(m.group(0), m.start(), "unresolved-reference",
                        [f"what '{word}' refers to"],
                        f"When you say '{word}', what exactly do you mean?", 1.2))

    return _dedupe(gaps)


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
            first.spans.extend(g.spans)
            first.weight = round(min(max(first.weight, g.weight) * 1.15, 2.0), 2)
        else:
            merged[key] = g
    return sorted(merged.values(), key=lambda g: g.start)
