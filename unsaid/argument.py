"""Read plain text as an argument: what is claimed, and what is concluded from it.

This is the transparent, rule-based reader. It works in three steps:

1. **Roles.** Each sentence is split into premises and conclusions by its
   reasoning words ("so", "therefore", "because", "which proves", ...).
2. **Parsing.** Each clause becomes a small logical tree: and / or / not /
   if-then, "all", "some", and simple statements about a person or thing.
3. **Grounding.** "All", "no", "some" are applied to every person or thing the
   text names (plus an arbitrary one, x, when the conclusion is general), so the
   checker only ever sees plain true/false statements.

    if X (then) Y      X only if Y        Y unless X        X if and only if Y
    either X or Y      neither X nor Y    X, so Y           Y because X
    all / every / no / some / not all / only / there is / if someone ...
    2 < 3, "three is greater than two", "Ann is taller than Bo"

Step 3 is exact for statements of the form "all A are B", "some A are B", "x is A"
and their combinations. Reading English is the fallible part, which is why every
statement is shown with the words it came from. Messier conversations can use the
Claude reader (``unsaid.llm.extract_argument_with_claude``); both produce the same
:class:`~unsaid.logic.Argument`.
"""

from __future__ import annotations

import re

from .logic import Argument, Formula, Statement, conj
from .words import (
    ADVERBS,
    AUX,
    COPULA,
    PREPOSITIONS,
    PRONOUNS,
    article,
    clean,
    comparative,
    comparison,
    is_past,
    is_plural,
    is_verb,
    phrase_key,
    polarity,
    singular,
    stem,
    third_person,
)

# ---------------------------------------------------------------------------
# 1. Sentences and roles
# ---------------------------------------------------------------------------
CONCLUSION = (r"so|therefore|thus|hence|consequently|accordingly|which means(?: that)?|that means(?: that)?|"
              r"this means(?: that)?|meaning(?: that)?|that's why|that is why|which is why|"
              r"it (?:must )?follows?(?: from (?:this|that))? that|so that means(?: that)?|as a result|"
              r"(?:this|that|which) (?:proves|shows|implies|suggests|tells us|confirms)(?: that)?|"
              r"(?:in|to) conclu(?:sion|de)|we can conclude(?: that)?|i conclude(?: that)?|for (?:this|that) reason|"
              r"it must be (?:that|the case that)|ergo")
_STRONG = CONCLUSION.replace("so|", "", 1)

_KEEP = "․"   # stands in for a full stop that doesn't end a sentence
_ABBREVIATION = re.compile(r"\b(?:[A-Z]|Mr|Mrs|Ms|Dr|St|Jr|Sr|Prof|Gen|Gov|Sen|Rep|Inc|Ltd|Co|Corp|vs|etc|"
                           r"approx|No|U\.S|U\.K|e\.g|i\.e|F\.C)\.(?=\s|$)"
                           r"(?!\s+(?:If|So|Therefore|Thus|Hence|The|All|Every|No|Some|Then|But|This|That|It|A|An|"
                           r"Either|Because|Since|When|And)\b(?!\.))")


def _sentences(text: str) -> list[str]:
    # "Tiffany T. Alston", "Mr. Smith", "the U.S. government" and "Hooray!" inside quotes
    # don't end a sentence.
    text = _ABBREVIATION.sub(lambda m: m.group(0).replace(".", _KEEP), text.replace("’", "'"))
    text = re.sub(r"[\"“][^\"”]*[\"”]", lambda m: m.group(0).replace("!", "ǃ").replace("?", "ʔ")
                  .replace(".", _KEEP), text)
    parts = re.split(r"(?<=[.!?;])\s+|\n+", text)
    out = []
    for p in parts:
        asks = p.strip().endswith("?")
        p = p.strip().rstrip(".!?;").strip()
        if p:
            out.append(p.replace(_KEEP, ".").replace("ǃ", "!").replace("ʔ", "?") + ("?" if asks else ""))
    return out


def _question(sent: str) -> str | None:
    """"Is Socrates mortal?" -> "Socrates is mortal", the claim being asked about."""
    m = re.match(r"^(?:(?:and|so|then|but)\s+)?(is|are|was|were|does|do|did|can|will|must|has|have)\s+"
                 r"(.+)\?$", sent, re.I)
    if not m:
        return None
    verb, rest = m.group(1).lower(), m.group(2)
    words = rest.split()
    if verb in ("does", "do", "did", "can", "will", "must", "has", "have"):
        cut = next((i for i in range(1, len(words)) if is_verb(words[i])), None)
    else:
        name = re.match(r"^(?:the |my |your |this |that |every |all |each |a |an |some )?(?:[A-Z][\w.'-]*(?: [A-Z][\w.'-]*)*|\S+)", rest)
        cut = len(name.group(0).split()) if name else None
    if not cut or cut >= len(words):
        return None
    return " ".join(words[:cut] + [verb] + words[cut:])


def _roles(sents: list[str]) -> list[tuple[str, str]]:
    """(premise | conclusion, clause) for each part of each sentence."""
    out: list[tuple[str, str]] = []
    asked: list[str] = []
    for sent in sents:
        if sent.endswith("?"):
            claim = _question(sent)
            if claim:
                asked.append(claim)
            continue
        m = re.match(r"^(?:because|since|given that|as)\s+(.+?),\s*(?:then\s+)?(.+)$", sent, re.I)
        if m and not (sent.lower().startswith("as ") and not is_verb(m.group(1).split()[-1])
                      and len(m.group(1).split()) < 3):
            out += [("premise", m.group(1)), ("conclusion", m.group(2))]
            continue
        m = re.match(rf"^(.*?)(?:^|,\s*|;\s*|,?\s+and\s+)(?:{CONCLUSION})\b,?\s+(.+)$", sent, re.I) or \
            re.match(rf"^(.+?)\s+(?:{_STRONG})\b,?\s+(.+)$", sent, re.I) if not re.match(
                r"^(?:if|when)\b[^,]*$", sent, re.I) else None
        if not m:   # speech has no commas: "it rained so the street is wet"
            m = re.match(r"^(.+?(?<!said)(?<!say)(?<!says)(?<!think)(?<!hope)(?<!me)(?<!us)(?<!not)(?<!is)(?<!are)"
                         r"(?<!was)(?<!'s)(?<!ever))\s+so\s+((?:the|a|an|i|you|he|she|it|we|they|my|your|his|her|our|"
                         r"their|this|that|there|all|no|every|[A-Z][a-z]+)\b.+)$", sent)
            m = m if m and any(is_verb(w) for w in m.group(2).split()[1:6]) else None
        if m:
            if m.group(1).strip():
                out.append(("premise", m.group(1)))
            out.append(("conclusion", m.group(2)))
            continue
        # "It is therefore true that ...": the marker sits inside the conclusion
        m = re.match(r"^(\S+(?:\s+\S+){0,5}?\s+(?:is|are|was|were|must|will|can|should|cannot))\s+"
                     r"(?:therefore|thus|hence|consequently)\s+(.+)$", sent, re.I)
        if m:
            out.append(("conclusion", f"{m.group(1)} {m.group(2)}"))
            continue
        m = re.match(r"^(.+?),?\s+(?:because|since(?!\s+(?:\d|last|then|childhood|birth|the \d))|given that|"
                     r"after all,?|for the reason that)\s+(.+)$", sent, re.I)
        if m and not re.match(r"^(?:if|all|every|no)\b", sent, re.I):
            out += [("premise", m.group(2)), ("conclusion", m.group(1))]
            continue
        out.append(("premise", sent))
    if not any(k == "conclusion" for k, _ in out):
        out += [("conclusion", q) for q in asked]
    return out


# ---------------------------------------------------------------------------
# 2. Parsing: clauses -> logical trees
# ---------------------------------------------------------------------------
# A tree is ("and"|"or"|"imp"|"iff", a, b), ("not", a), ("all", cond, body), ("some", cond, body),
#   ("says", key, who, text)   a statement about one person or thing (who = VAR inside all/some)
#   ("flat", text)             anything else: the whole clause is one statement
VAR = "•"
Tree = tuple

_SOMEONE = r"you|someone|somebody|something|anyone|anybody|anything|a person|one|people|a thing|things|persons|any person"
_NOBODY = {"person", "people", "persons", "thing", "things", "one", "ones", "someone", "somebody", "something",
           "anyone", "anything", "individual", "individuals", "everyone", "everything", "those", "they", "he", "it"}
_SUBJECT_PRONOUN = r"you|they|he or she|he/she|she/he|he|she|it|who|that person|this person|that thing|the person"
_QUANTIFIED = re.compile(
    r"^(?:all|every|each|any|no(?!\s*,)|some|most|many|several|few|a few|only|none|everyone|everybody|everything|"
    r"anyone|anybody|anything|someone|somebody|something|nobody|nothing|no one|whoever|whatever|not all|not every|"
    r"not everyone|not everything|at least one|there (?:is|are|was|were|exists?|does not|do not|doesn't|don't))\b", re.I)
_NONSUBSECTIVE = {"fake", "former", "toy", "alleged", "potential", "imaginary", "counterfeit", "artificial", "non",
                  "ex", "fictional", "pretend", "supposed", "would-be", "unlicensed", "failed", "plastic", "stone"}
_ANTONYMS = {frozenset(p.split("/")) for p in (
    "open/closed alive/dead awake/asleep present/absent odd/even guilty/innocent legal/illegal possible/impossible "
    "true/false married/single on/off full/empty male/female safe/unsafe happy/unhappy healthy/unhealthy "
    "online/offline up/down hot/cold early/late rich/poor inside/outside honest/dishonest working/broken "
    "clean/dirty wet/dry quiet/loud expensive/cheap moral/immoral fair/unfair available/unavailable "
    "complete/incomplete correct/incorrect vegetarian/carnivore pass/fail win/lose").split()}
_ANTONYMS = {frozenset(stem(w) for w in p) for p in _ANTONYMS}


def _and(a: Tree | None, b: Tree | None) -> Tree | None:
    return ("and", a, b) if a and b else a or b


class _Reader:
    def __init__(self, exclusive_either: bool = False) -> None:
        self.exclusive = exclusive_either
        self.general = False              # does the text use all / every / no / some?
        self.known: set[str] = set()      # predicate keys seen so far, to find where phrases end
        self.names: dict[str, str] = {}   # normalized name -> name as written
        self.last: str | None = None      # who "he", "she", "it" or "they" refers to
        self.lower: set[str] = set()      # words the text also writes without a capital
        self.either: list[Tree] = []      # "either A or B" seen, for the "not both" reading

    # --- subjects -------------------------------------------------------------------
    def _name(self, np: str) -> str:
        """Normalize a name; "Alston" is "Tiffany T. Alston" once she's been introduced."""
        np = re.sub(r"^(?:the|this|that)\s+", "", clean(np), flags=re.I)
        low = np.lower()
        if low in self.names:
            return low
        for known in self.names:
            if " " in known and known.split()[-1] == low or " " in low and low.split()[-1] == known and np[0].isupper():
                return known
        self.names[low] = np
        return low

    def _split(self, text: str, start: int = 1) -> int | None:
        """Index of the word where the subject ends and what is said about it begins."""
        words = text.split()
        best, score = None, 0.0
        in_relative = False
        rel_at = next((j + 1 for j, x in enumerate(words) if x.lower() in ("who", "that", "which")), 0)
        for i in range(start, len(words)):
            w = words[i].lower().strip(",")
            prev = words[i - 1].lower()
            if prev in ("who", "that", "which") or (prev in PREPOSITIONS and prev != "to") or prev in ("a", "an", "the"):
                continue
            if w in ("who", "that", "which"):
                in_relative = True
                continue
            if i > start and (prev in ADVERBS or prev.endswith("ly")) and prev not in ("not", "only", "all"):
                continue                                    # the split is before "regularly", not after it
            if prev in ("not", "never", "to", "and", "or", "nor") or prev in AUX or words[i - 1].endswith(","):
                if not (in_relative and w in AUX):
                    continue
            s = 0.0
            if w in AUX:
                s = 3.0
            elif w in ("either", "neither", "both", "always", "never", "often", "usually", "also") or w.endswith("ly"):
                after = words[i + 1].lower() if i + 1 < len(words) else ""
                s = 3.1 if after in AUX or w in ("either", "neither", "both") else 2.2 if is_verb(after) else 0
            elif is_verb(w) and not w.endswith("ing") and i < len(words):
                plural = is_plural(words[i - 1]) or prev in ("people",)
                s = 1.6 if (plural != w.endswith("s")) or is_past(w) else 0.7
            if s and phrase_key(" ".join(words[i:])) in self.known:
                s += 4
            if s and rel_at and phrase_key(" ".join(words[rel_at:i])) in self.known:
                s += 2
            if s > score + (0.05 if not in_relative else 0):
                best, score = i, s
        return best

    def _subject(self, clause: str) -> tuple[str, str, str] | None:
        """(kind, subject, rest). kind: pronoun | name | a | plural."""
        words = clause.split()
        if len(words) < 2:
            return None
        m = re.match(rf"^({_SUBJECT_PRONOUN})\s+(.+)$", clause, re.I)
        if m:
            return "pronoun", m.group(1), m.group(2)
        for known in sorted(self.names, key=len, reverse=True):
            m = re.match(rf"^(?:the\s+|this\s+|that\s+)?{re.escape(known)}\s+(.+)$", clause, re.I)
            if m and m.group(1).split()[0].lower() not in PREPOSITIONS | {"and", "or"} \
                    and (is_verb(m.group(1).split()[0]) or m.group(1).split()[0].lower() in ADVERBS
                         or m.group(1).split()[0].endswith("ly") or self.names[known][0].isupper()):
                return "name", known, m.group(1)
        run = re.match(r"^(?:[Tt]he\s+)?((?:[A-Z0-9][\w'’.&\-]*)(?:\s+(?:[A-Z0-9][\w'’.&\-]*|of(?= [A-Z])|de|van|von))*)"
                       r"\s+(?=[a-z])", clause)
        if run and len(run.group(1).split()) > 1 and not is_plural(run.group(1).split()[0]):
            cut = len(run.group(0).split())
            if is_verb(words[cut]) or words[cut].lower() in ADVERBS or words[cut].endswith("ly"):
                return "name", " ".join(words[:cut]), " ".join(words[cut:])
        i = self._split(clause)
        if not i:   # an unfamiliar verb: "Tom purrs", "the cat purrs"
            at = len(run.group(1).split()) + (words[0].lower() == "the") if run else \
                2 if words[0].lower() in ("the", "my", "this", "that") else 0
            if at and len(words) > at and words[at].islower() and words[at].endswith("s") and words[at] not in PREPOSITIONS:
                i = at
        if not i:
            return None
        np, rest = " ".join(words[:i]), " ".join(words[i:])
        if len(np.split()) > 18 or re.match(r"^(?:not|then|if|its|his|her|their)\b", np, re.I) or "," in np:
            return None
        if re.match(r"^(?:a|an)\s+", np, re.I):
            return "a", np.split(None, 1)[1], rest
        head = re.split(r"\s+(?:who|that|which|in|on|at|from|of|with|born|working|living)\b", np)[0].split()[-1]
        mine = re.match(r"^(?:the|this|that|my|your|his|her|our|their|these|those)\b", np, re.I)
        if is_plural(head) and not mine and (np.split()[0][0].islower() or is_plural(np.split()[0])
                                             or not np.split()[-1][0].isupper()) and not rest.split()[0].endswith("s"):
            return "plural", np, rest
        if np.split()[0].lower() in _NOBODY | {"there", "what", "when", "where", "how", "we", "i", "you"} \
                or re.search(r"\b(?:and|or|if)\b", np):
            return None
        return "name", np, rest

    # --- what is said about a subject --------------------------------------------------
    def _class(self, np: str, who: str) -> Tree | None:
        """"employees who work late" said of x: x is an employee, and x works late."""
        np = clean(re.sub(r"^(?:the|a|an|of the|of)\s+", "", clean(np), flags=re.I))
        m = re.match(r"^(.*?)\s*\b(?:who|that|which)\s+(.+)$", np, re.I)
        if m:
            return _and(self._class(m.group(1), who) if m.group(1) else None, self.vp(m.group(2), who))
        if not np or np.lower() in _NOBODY:
            return None
        m = re.match(r"^(?:people|persons?|things?|ones?|those|individuals?)\s+(.+)$", np, re.I)
        if m:
            return self.vp("is " + m.group(1), who)
        if is_verb(np.split()[0]) and np.split()[0].lower().endswith(("ed", "ing")) or is_past(np.split()[0]):
            return self.vp("is " + np, who)                 # "all displayed on the homepage"
        cut = self._head(np)
        if cut:
            words = np.split()
            return _and(self._class(" ".join(words[:cut]), who), self.vp("is " + " ".join(words[cut:]), who))
        both = re.match(r"^(\S+) and (\S+)$", np)
        if both and is_plural(both.group(1)) and is_plural(both.group(2)):
            return ("or", self._class(both.group(1), who), self._class(both.group(2), who))
        return self._says(who, "is " + article(singular(np)))

    @staticmethod
    def _head(np: str) -> int | None:
        """Where the noun ends and its description begins: "products | shipped from China"."""
        words = np.split()
        for i in range(1, len(words)):
            w = words[i].lower()
            if w in PREPOSITIONS - {"of", "than", "as", "per"} and i > 1 and is_plural(words[i - 2]) \
                    and not is_plural(words[i - 1]) and words[i - 2].lower() not in PREPOSITIONS:
                return i - 1                                # "students | good at maths"
            if i + 1 < len(words) and w.endswith("ed") and words[i + 1].lower() in PREPOSITIONS:
                return i                                    # "payment card | issued by a bank"
            if w in PREPOSITIONS - {"of", "to", "than", "as", "per", "about"} or w == "born" or (
                    i + 1 < len(words) and (w.endswith("ing") or is_past(w)) and is_verb(w)
                    and (is_plural(words[i - 1]) or words[i + 1].lower() in PREPOSITIONS | {"a", "the"})) or (
                    i + 1 < len(words) and words[i + 1].lower() == "than"):
                if w.endswith("ly") or words[i - 1].lower() in ("more", "less"):
                    i -= 1
                j = i - 1 if i > 1 and words[i - 1].lower().endswith("ly") else i
                return j or None
            if w in ("that", "who", "which", "of"):
                return None
        return None

    def _says(self, who: str, text: str) -> Tree | None:
        """One simple statement about ``who``."""
        key, negated, positive = polarity(text)
        # "is a person who jokes" says the same as "jokes"; "is a man who jokes" is two statements
        m = re.match(r"^(?:(?:is|are|was|were|be)\s+)?(?:(?:a|an|the|one|some)\s+)?(.*?)\s*\b(?:who|that|which)\s+(.+)$",
                     positive, re.I)
        verb = re.sub(r"^(?:\w+ly|often|always|also)\s+", "", m.group(2)).split()[0].lower() if m else ""
        if m and len(m.group(1).split()) <= 3 and (is_verb(verb) or verb in ("either", "neither", "both", "not")) \
                and re.match(r"^(?:is|are|was|were|be|a|an|the|one|someone|somebody|something|people|those)\b",
                             positive, re.I):
            noun = m.group(1)
            t = _and(None if noun.lower() in _NOBODY or not noun else self._class(noun, who), self.vp(m.group(2), who))
            return ("not", t) if negated and t else t
        plain = re.sub(r"^((?:is|are|was|were|be)\s+)?(?:a|an|the)\s+(?:person|thing|one|individual)\s+(?=\S)", r"\1",
                       positive, flags=re.I)
        plain = re.sub(r"^(?:is|are)\s+with\s+(?=(?:a|an|the|no)\b)", "has ", plain, flags=re.I)
        noun = re.match(r"^(is|are|was|were)\s+(?:(?:a|an)\s+)?(.+)$", plain, re.I)
        if noun:
            np = noun.group(2)
            indefinite = re.match(r"^\S+\s+(?:a|an)\s", plain, re.I)
            end = next((i for i, w in enumerate(np.split()) if i and w.lower() in PREPOSITIONS), len(np.split()))
            heads = np.split()[:end]
            if indefinite or (is_plural(heads[-1]) and not re.match(r"^(?:the|my|your|his|her|our|their|its)\b", np, re.I)
                              and not is_verb(heads[0]) and not heads[0].endswith("ly")):
                cut = self._head(np)
                if cut:     # "is a teacher working at a pool": a teacher, and working at a pool
                    w = np.split()
                    t = _and(self._says(who, "is " + article(singular(" ".join(w[:cut])))),
                             self.vp("is " + " ".join(w[cut:]), who))
                    return ("not", t) if negated and t else t
                plain = f"{noun.group(1)} {article(singular(np))}"
        key = phrase_key(plain)
        if not key:
            return None
        self.known.add(key)
        if re.match(r"^(?:a|an)\s", plain, re.I) or (plain.split()[0].lower() not in AUX and not is_verb(plain.split()[0])
                                                     and not plain.split()[0].endswith("ly")
                                                     and plain.split()[0].lower() not in ADVERBS):
            plain = "is " + plain
        t = ("says", key, who, third_person(plain))
        return ("not", t) if negated else t

    def _joins(self, left: str, right: str) -> str | None:
        """If "left and right" is two statements, the second one in full; None if it's one phrase."""
        r0 = right.split()[0].lower()
        bare = re.sub(rf"^(?:{_SUBJECT_PRONOUN})\s+", "", right, flags=re.I)
        if bare != right:
            return bare
        if r0 in AUX | {"either", "neither", "both", "not"} or phrase_key(right) in self.known:
            return right
        lw = left.split()
        if r0.endswith("ing") and any(w.endswith("ing") for w in lw[1:]):
            return None                                     # "enjoys reading and cooking"
        # "produced in China or the US", "played as a half back and an inside left"
        shared = re.match(r"^(.*\b(?:in|at|from|by|as|to|on|for|with)\s+)(?:(?:a|an|the)\s+)?[\w'-]+(?:\s+[\w'-]+)?$", left, re.I)
        if shared and not is_verb(r0) and (right[0].isupper() or r0 in ("a", "an", "the") or len(right.split()) == 1) \
                and len(right.split()) <= 3 and not (lw[0].lower() in ("a", "an") or (
                    lw[0].lower() in COPULA and len(lw) > 1 and lw[1].lower() in ("a", "an"))):
            return shared.group(1) + right
        copular = lw[0].lower() in COPULA | {"a", "an", "not"} or not is_verb(lw[0]) and lw[0].lower() not in ADVERBS
        if r0 in ("a", "an", "the", "his", "her", "their") and not copular:
            verb = re.match(r"^((?:\w+ly\s+)?\S+)\s+(?:a|an|the|his|her|their|at least)\b", left, re.I)
            return f"{verb.group(1)} {right}" if verb else None
        if copular:
            rest = lw[1:] if lw[0].lower() in COPULA else lw
            if any(w.lower() in PREPOSITIONS | {"that"} for w in rest) and r0 not in ("a", "an") and not (
                    is_verb(r0) and r0.endswith("s")):
                return None
            return right
        if is_verb(r0) or (r0.endswith("ly") and len(right.split()) > 1 and is_verb(right.split()[1])):
            # "attends and plays": same verb form on both sides
            return right if (r0.endswith("s") == lw[0].lower().endswith("s")) or r0.endswith("ed") or \
                r0.endswith("ly") else None
        return None

    @staticmethod
    def _finite(phrase: str, helper: str) -> bool:
        """Does the phrase bring its own verb, so "are either ..." shouldn't be copied onto it?"""
        w = next((x.lower() for x in phrase.split() if not x.lower().endswith("ly") and x.lower() not in ADVERBS), "")
        if w in AUX:
            return True
        if not is_verb(w) or w.endswith(("ed", "ing")) or is_past(w):
            return False
        return helper.strip().lower() not in COPULA or w.endswith("s") == (helper.strip().lower() in ("is", "was"))

    def vp(self, text: str, who: str) -> Tree | None:
        """What is said about ``who``, with any and / or / not / either / neither inside."""
        t = clean(text)
        t = re.sub(rf"^(?:{_SUBJECT_PRONOUN})\s+(?=\S)", "", t, flags=re.I)
        if not t:
            return None
        be = re.match(r"^(is|are|was|were|will be|will|can|does|do|must|should|has|have)\s+(?=(?:either|neither|both)\b)",
                      t, re.I)
        carried = ""
        if be:
            carried = "" if be.group(1).lower() in ("does", "do") else be.group(1) + " "
            t = t[be.end():]

        def part(x: str) -> Tree | None:
            x = clean(x)
            first = x.split()[0].lower() if x else ""
            needs = carried and first not in ("either", "neither", "both") and not self._finite(x, carried)
            return self.vp(carried + x if needs else x, who)

        m = re.match(r"^neither (.+?),? nor (.+)$", t, re.I)
        if m:
            a, b = part(m.group(1)), part(m.group(2))
            return ("and", ("not", a), ("not", b)) if a and b else None
        m = re.match(r"^either (.+)$", t, re.I)
        if m:
            body = m.group(1)
            cut = re.search(r",\s*or\s+", body) or re.search(r"\s+or\s+(?=neither\b)", body) or re.search(r"\s+or\s+", body)
            if cut:
                a, b = part(body[:cut.start()]), part(body[cut.end():])
                return self._or(a, b, True)
            t = body
        m = re.match(r"^both (.+?),? and (.+)$", t, re.I)
        if m:
            return _and(part(m.group(1)), part(m.group(2)))
        # "is not X and Y" / "does not both X and Y": not both, unless the second part has its own verb
        m = re.match(r"^((?:is|are|was|were|does|do|did|can|will|has|have|should|must)\s+not|isn't|aren't|wasn't|weren't|"
                     r"doesn't|don't|didn't|can't|cannot|won't|not)\s+(both\s+|either\s+)?(.+?)(,?\s+(?:and|or)\s+)(.+)$",
                     t, re.I)
        if m and (m.group(2) or not (m.group(5).split()[0].lower() in AUX
                                     or (is_verb(m.group(5).split()[0]) and m.group(5).split()[0].endswith("s")))):
            verb = re.sub(r"\s*not$", "", m.group(1), flags=re.I)
            verb = {"isn't": "is", "aren't": "are", "wasn't": "was", "weren't": "were"}.get(verb.lower(), verb)
            lead = verb + " " if verb.lower() in COPULA else ""
            right = m.group(5) if m.group(2) else self._joins(lead + m.group(3), m.group(5))
            if right:
                a = self.vp(lead + m.group(3), who)
                b = self.vp(lead + right if lead and right.split()[0].lower() not in AUX and not (
                    is_verb(right.split()[0]) and right.split()[0].endswith("s")) else right, who)
                inner = ("or" if "or" in m.group(4) else "and", a, b)
                return ("not", inner) if a and b else None
        for op, word in (("or", "or"), ("and", "and"), ("and", "but")):
            for cut in re.finditer(rf",?\s+{word}\s+(?:also\s+|then\s+)?", t, re.I):
                left, right = t[:cut.start()], t[cut.end():]
                if not left or not right or re.search(r"\b(?:between|both)\b[^,]*$", left, re.I):
                    continue
                full = self._joins(left, right)
                if full is None:
                    continue
                if ("," in left and left.split()[0].lower() in COPULA | {"a", "an"}
                        and all(len(x.split()) <= 4 for x in left.split(","))):   # "is tall, dark and handsome"
                    be2 = left.split()[0] + " " if left.split()[0].lower() in COPULA else ""
                    items = [x.strip() for x in left[len(be2):].split(",") if x.strip()] + [right]
                    parts = [self.vp(be2 + x if x.split()[0].lower() not in AUX else x, who) for x in items]
                    out = parts[0]
                    for x in parts[1:]:
                        out = (op, out, x) if out and x else out or x
                    return out
                lead = left.split()[0].lower()
                a = self.vp(left, who)
                if lead in COPULA and full.split()[0].lower() not in AUX and not (
                        is_verb(full.split()[0]) and (full.split()[0].endswith("s") or not full.split()[0].endswith("ed"))
                        and phrase_key(full) not in self.known):
                    full = f"{left.split()[0]} {full}"
                b = self.vp(full, who)
                if a and b:
                    return self._or(a, b) if op == "or" else ("and", a, b)
        return self._says(who, carried + t)

    def _or(self, a: Tree | None, b: Tree | None, either: bool = False) -> Tree | None:
        if not (a and b):
            return a or b
        self.either.append((a, b))
        if self.exclusive and either and not (b[0] == "and" and b[1][0] == "not"):
            return ("and", ("or", a, b), ("not", ("and", a, b)))
        return ("or", a, b)

    # --- whole clauses ------------------------------------------------------------------
    def clause(self, text: str) -> Tree | None:
        t = clean(text)
        if not t:
            return None
        m = re.match(r"^(?:it is not the case that|it's not the case that|it is not true that|it's not true that|"
                     r"it is false that|it isn't true that)\s+(.+)$", t, re.I)
        if m:
            inner = self.clause(m.group(1))
            return ("not", inner) if inner else None
        m = None if self.general else re.match(r"^(there(?:'s| is| are| was| were))\s+no\s+(?!one\b)(.+)$", t, re.I)
        if m and not re.search(r"\bwithout\b", t):
            return ("not", ("flat", f"{m.group(1)} {m.group(2)}"))
        t = re.sub(r"^(?:whenever|when|as long as|provided that|in case)\s+(?=.+,)", "if ", t, flags=re.I)
        m = re.match(r"^if (.+?),?\s+then\s+(.+)$", t, re.I) or re.match(r"^if ([^,]+),\s*(.+)$", t, re.I)
        if not m and re.match(r"^if\b", t, re.I):
            m = re.match(r"^if (.+),\s*(.+)$", t, re.I)
        if m:
            return self._if(m.group(1), m.group(2))
        m = re.match(r"^(.+?),?\s+(?:if and only if|iff|exactly when|just in case)\s+(.+)$", t, re.I)
        if m:
            a, b = self.clause(m.group(1)), self.clause(m.group(2))
            return ("iff", a, b) if a and b else None
        m = re.match(r"^(.+?)\s+only (?:if|when)\s+(.+)$", t, re.I)
        if m:
            return self._if(m.group(1), m.group(2))
        m = re.match(r"^(.+?)\s+(?:implies|means|entails|guarantees)(?: that)?\s+(.+)$", t, re.I)
        if m and is_verb(m.group(2).split()[min(1, len(m.group(2).split()) - 1)]) and len(m.group(1).split()) > 1:
            return self._if(m.group(1), m.group(2))
        m = re.match(r"^(.+?),?\s+unless\s+(.+)$", t, re.I) or None
        if m:
            return self._if(m.group(1), m.group(2), unless=True)
        m = re.match(r"^unless\s+(.+?),\s*(.+)$", t, re.I)
        if m:
            return self._if(m.group(2), m.group(1), unless=True)
        m = re.match(r"^(?:there(?:'s|\s+is|\s+can be|\s+are)\s+)?no\s+(\S+)\s+without\s+(\S+)$", t, re.I)
        if m:   # "no smoke without fire"
            return ("imp", ("flat", f"there is {m.group(1)}"), ("flat", f"there is {m.group(2)}"))
        m = re.match(r"^(.{6,}?)\s+(?:if|whenever|when|as long as|provided that)\s+(.{4,})$", t, re.I)
        if m and re.search(r"\bwhen\s+" + re.escape(m.group(2)), t) and any(is_past(w) for w in t.split()):
            m = None
        if m and not re.search(r"\b(?:ask|asked|wonder|wondered|know|check|checked|see|tell|told)\s*$", m.group(1), re.I):
            return self._if(m.group(2), m.group(1))
        if self.general:
            g = self._general(t)
            if g:
                return g
        else:
            m = re.match(r"^either (.+?),? or (.+)$", t, re.I)
            if m:
                return self._or(self.clause(m.group(1)), self.clause(m.group(2)), True)
            m = re.match(r"^neither (.+?),? nor (.+)$", t, re.I)
            if m:
                a, b = self.clause(m.group(1)), self.clause(m.group(2))
                return ("and", ("not", a), ("not", b)) if a and b else None
            for word, op in (("or", "or"), ("and", "and"), ("but", "and")):
                parts = re.split(rf",?\s+{word}\s+", t, maxsplit=1, flags=re.I)
                if len(parts) == 2:
                    parts = self._share(*parts)
                if len(parts) == 2 and all(len(p.split()) >= 2 for p in parts):
                    a, b = self.clause(parts[0]), self.clause(parts[1])
                    return (self._or(a, b) if op == "or" else (op, a, b)) if a and b else a or b
        return ("flat", re.sub(r"^(?:if|given that|assuming(?: that)?)\s+", "", t, flags=re.I))

    @staticmethod
    def _share(left: str, right: str) -> list[str]:
        """"I have tea or coffee" is "I have tea or I have coffee"; [] if it's one phrase, not two claims."""
        lw, rw = left.split(), right.split()
        if comparison(left) or comparison(right):
            return [left, right]
        verb = next((i for i in range(1, len(lw)) if is_verb(lw[i])), None)
        if verb is None:
            return []                                       # "Ann and Bo left"
        first = next((w for w in rw if w.lower() not in ADVERBS and not w.lower().endswith("ly")), rw[0])
        if is_verb(first) and not is_plural(first):
            return [left, " ".join(lw[:verb]) + " " + right]
        if not any(is_verb(w) for w in rw[1:]) and lw[verb].lower() not in ("said", "says"):
            return [left, " ".join(lw[:verb + 1]) + " " + right]
        return [left, right]

    def _if(self, cond: str, then: str, unless: bool = False) -> Tree | None:
        cond, then = clean(cond), clean(then)

        def imp(a: Tree | None, b: Tree | None) -> Tree | None:
            if not (a and b):
                return None
            return ("imp", ("not", b), a) if unless else ("imp", a, b)

        if self.general:
            # "if someone is a pilot, they can fly" is about everyone
            head = then if unless else cond
            tail = cond if unless else then
            m = re.match(rf"^({_SOMEONE})\s+(.+)$", head, re.I)
            np, said = (None, m.group(2)) if m else (None, None)
            if not m:
                s = self._subject(head)
                if s and s[0] in ("a", "plural"):
                    np, said = s[1], s[2]
            if said:
                about = self._subject(tail)
                noun = stem(np.split()[-1].lower()) if np else ""
                if about and (about[0] == "pronoun" or (about[0] in ("a", "plural", "name") and np
                                                        and stem(about[1].split()[-1].lower()) == noun)):
                    a, b = self.vp(said, VAR), self.vp(about[2], VAR)
                    body = imp(b, a) if unless else imp(a, b)
                    cls = self._class(np, VAR) if np else None
                    if body:
                        return ("all", _and(cls, body[1]), body[2])
                if not unless and about and about[0] != "pronoun":
                    some = ("some", self._class(np, VAR) if np else None, self.vp(said, VAR))
                    return imp(some, self.clause(then))
        a = self.clause(cond)
        b = self.clause(then)
        return imp(a, b)

    def _general(self, t: str) -> Tree | None:
        """Clauses in a text that uses all / every / no / some."""
        low = t.lower()
        # comparisons first: "olives are tastier than figs" is about two things, not about every olive
        if not _QUANTIFIED.match(t) and (comparison(polarity(t)[2]) or comparative(polarity(t)[2])) \
                and not re.match(r"^(?:a|an)\s", low):
            return None
        m = re.match(r"^either\s+(.+?),?\s+or\s+(.+)$", t, re.I)
        if m and (is_verb(m.group(1).split()[0]) or m.group(1).split()[0].lower() in PREPOSITIONS
                  or not any(is_verb(w) for w in m.group(1).split()[1:])) and not m.group(1)[0].isupper():
            body = self.vp(t if is_verb(m.group(1).split()[0]) else f"either is {m.group(1)} or is {m.group(2)}", VAR)
            return ("all", None, body) if body else None
        both = self._two_clauses(t)
        if both:
            return both
        if _QUANTIFIED.match(t):
            return self._quantified(t)
        s = self._subject(t)
        if not s:
            return None
        kind, subject, rest = s
        if kind == "pronoun":
            if not self.last:
                return None
            return self.vp(rest, self.last)
        if kind == "name":
            who = self._name(subject)
            self.last = who
            return self.vp(rest, who)
        first = rest.split()[0]
        if kind == "a" and is_past(first) and first.lower() not in COPULA:     # "a man wrote a book"
            return ("some", self._class(subject, VAR), self.vp(rest, VAR))
        return self._every(subject, rest)

    def _every(self, np: str, rest: str) -> Tree | None:
        if is_plural(np.split()[0]) or np.split()[0].lower() in self.lower:
            np = np[0].lower() + np[1:]
        body = self.vp(rest, VAR)
        return ("all", self._class(np, VAR), body) if body else None

    def _two_clauses(self, t: str) -> Tree | None:
        """"Ann is a nurse and Bo is a doctor": both halves have their own subject."""
        lead = re.match(r"^either\s+", t, re.I)
        body = t[lead.end():] if lead else t
        for word, op in (("or", "or"), ("and", "and"), ("but", "and"), ("while", "and")):
            for cut in re.finditer(rf",?\s+{word}\s+", body, re.I):
                left, right = body[:cut.start()], body[cut.end():]
                if len(left.split()) < 2 or len(right.split()) < 2:
                    continue
                own = _QUANTIFIED.match(right) and not re.match(r"^(?:some|any|each|all|no|many|most)\s+\S+$", right, re.I)
                s = None if own else self._subject(right)
                named = s and s[0] == "name" and (s[1] in self.names or s[1].split()[0][0].isupper()
                                                  or re.match(r"^(?:the|my|this)\b", s[1], re.I))
                ls = self._subject(left) or _QUANTIFIED.match(left)
                if (own or named) and ls:
                    a, b = self.clause(left), self.clause(right)
                    if a and b:
                        return self._or(a, b, bool(lead)) if op == "or" else (op, a, b)
        return None

    def _quantified(self, t: str) -> Tree | None:
        m = re.match(r"^there\s+(?:is|are|was|were|exists?|does|do|doesn't|don't|isn't|aren't)\s*(not|no|n't)?\s*"
                     r"(?:exists?\s+)?(no|not|a|an|some|any|at least one|many|several|one)?\s*(.+)$", t, re.I)
        if m:
            denied = bool(m.group(1)) or (m.group(2) or "").lower() in ("no", "not") or \
                re.match(r"^there\s+(?:doesn't|don't|isn't|aren't)", t, re.I)
            np = m.group(3)
            rel = re.match(r"^(.+?)\s+(?:who|that|which)\s+(.+)$", np, re.I)
            cls, body = (rel.group(1), rel.group(2)) if rel else (np, None)
            named = re.match(r"^(.+?) that ([A-Z]\S*) (.+)$", np)
            some = ("some", self._class(np if named else cls, VAR), self.vp(body, VAR) if body and not named else None)
            return ("not", some) if denied else some
        m = re.match(r"^(not all|not every|not each)\s+(.+)$", t, re.I)
        if m:
            whole = self._quantified("all " + m.group(2))
            return ("not", whole) if whole else None
        m = re.match(r"^not (everyone|everybody|everything)\s+(.+)$", t, re.I)
        if m:
            whole = self._quantified(f"{m.group(1)} {m.group(2)}")
            return ("not", whole) if whole else None
        m = re.match(r"^(everyone|everybody|everything|anyone|anybody|anything|whoever|whatever|no one|nobody|nothing|"
                     r"someone|somebody|something)\s+(.+)$", t, re.I)
        if m:
            word, body = m.group(1).lower(), m.group(2)
            np, rest = None, body
            rel = re.match(r"^(?:who|that|which)\s+", body, re.I)
            if rel or word in ("whoever", "whatever"):
                inner = body[rel.end():] if rel else body
                i = self._split(inner, 1 if inner.split()[0].lower() not in AUX else 2)
                if not i:
                    return None
                np, rest = "things that " + " ".join(inner.split()[:i]), " ".join(inner.split()[i:])
            elif body.split()[0].lower() in PREPOSITIONS | {"born", "here", "there"} or body.split()[0].lower().endswith("ing"):
                i = self._split(body)
                if not i:
                    return None
                np, rest = "people " + " ".join(body.split()[:i]), " ".join(body.split()[i:])
            return self._quantify({"no one": "no", "nobody": "no", "nothing": "no"}.get(
                word, "some" if word.startswith("some") else "all"), np, rest)
        m = re.match(r"^(all|every|each|any|no|some|most|many|several|a few|at least one|only|none of|few)\s+"
                     r"(?:of\s+)?(?:the\s+|these\s+|those\s+)?(.+)$", t, re.I)
        if not m:
            return None
        word, body = m.group(1).lower(), m.group(2)
        if word == "few":
            return None
        start = 1
        rel = re.search(r"\b(?:who|that|which)\b", body)
        if rel and not any(w.lower() in AUX for w in body[:rel.start()].split()):   # "All people who ..."
            start = len(body[:rel.start()].split()) + 2
        i = self._split(body, start)
        if not i and not rel:   # an unfamiliar verb: "all cats purr", "every cat purrs"
            many = [j for j, w in enumerate(body.split()[:-1]) if is_plural(w)]
            i = many[0] + 1 if many and word not in ("every", "each") else 1
        if not i or i >= len(body.split()):
            return None
        np, rest = " ".join(body.split()[:i]), " ".join(body.split()[i:])
        return self._quantify({"every": "all", "each": "all", "any": "all", "none of": "no"}.get(
            word, word if word in ("all", "no", "only") else "some"), np, rest)

    def _quantify(self, kind: str, np: str | None, rest: str) -> Tree | None:
        body = self.vp(rest, VAR)
        cls = self._class(np, VAR) if np else None
        if not body:
            return None
        if kind == "only":
            return ("all", body, cls) if cls else None
        if kind == "some":
            return ("some", cls, body)
        return ("all", cls, ("not", body)) if kind == "no" else ("all", cls, body)


# ---------------------------------------------------------------------------
# 3. Grounding: trees -> formulas over plain true/false statements
# ---------------------------------------------------------------------------
class _Builder:
    def __init__(self) -> None:
        self.atoms: dict[str, str] = {}      # id -> text
        self.by_key: dict[str, str] = {}     # normalized key -> id
        self.positive_seen: set[str] = set()
        self.relations: dict[str, tuple[str, str, str]] = {}   # id -> (relation, x, y): x relation y
        self.nominal: dict[str, bool] = {}   # id -> is it "is a(n) ..."?
        self.alias: dict[str, str] = {}      # "it work" -> "app work", once "it" is clear
        self.domain: list[str] = []
        self.names: dict[str, str] = {}

    def _add(self, key: str, text: str, prefer: bool = True) -> str:
        if key not in self.by_key:
            n = len(self.atoms)
            self.by_key[key] = chr(ord("A") + n) if n < 26 else f"A{n - 25}"
            self.atoms[self.by_key[key]] = text
        aid = self.by_key[key]
        if prefer and aid not in self.positive_seen:
            self.atoms[aid] = text          # prefer the speaker's own positive wording
            self.positive_seen.add(aid)
        return aid

    def flat(self, text: str) -> Formula | None:
        """A whole clause as one statement."""
        key, negated, positive = polarity(text)
        key = polarity(re.sub(r"\s+every (?:morning|day|night|evening|time)$", "", text, flags=re.I))[0]
        if not key:
            return None
        cmp, rel = comparison(positive), None
        shown = positive
        if cmp:
            key, flip, shown = cmp
            negated ^= flip
            parts = key.split()
            rel = (parts[2], parts[1], parts[3])
        else:
            comp = comparative(positive)
            if comp:
                name, x, y, key = comp
                rel = (name, x, y)
        key = self.alias.get(key, key)
        aid = self._add(key, shown if cmp else (positive if negated else clean(text)), prefer=not negated)
        if rel:
            self.relations[aid] = rel
        f = ("atom", aid)
        return ("not", f) if negated else f

    def says(self, key: str, who: str, text: str) -> Formula:
        name = self.names.get(who, who)
        comp = comparative(f"{name} {text}")
        if comp and who != "x":
            rel, x, y, k = comp
            aid = self._add(k, f"{name} {text}", prefer=True)
            self.relations[aid] = (rel, x, y)
            return ("atom", aid)
        aid = self._add(f"{key} @{who.replace(' ', '_')}", f"{name} {text}", prefer=True)
        self.nominal[aid] = bool(re.match(r"^(?:is|are|was|were)\s+(?:a|an)\s", text, re.I))
        return ("atom", aid)

    def ground(self, t: Tree | None, who: str | None = None) -> Formula | None:
        if t is None:
            return None
        kind = t[0]
        if kind == "flat":
            return self.flat(t[1])
        if kind == "says":
            return self.says(t[1], who if t[2] == VAR and who else t[2], t[3])
        if kind == "not":
            inner = self.ground(t[1], who)
            return ("not", inner) if inner else None
        if kind in ("all", "some"):
            parts = [self.instance(t, one) for one in self.domain]
            parts = [p for p in parts if p]
            if not parts:
                return None
            if kind == "all":
                return conj(parts)
            out = parts[0]
            for p in parts[1:]:
                out = ("or", out, p)
            return out
        a, b = self.ground(t[1], who), self.ground(t[2], who)
        return (kind, a, b) if a and b else a or b

    def instance(self, t: Tree, who: str) -> Formula | None:
        """An "all" or "some" statement applied to one person or thing."""
        a, b = self.ground(t[1], who), self.ground(t[2], who)
        if a and b:
            return ("imp" if t[0] == "all" else "and", a, b)
        return a or b


def _has(t: Tree | None, kind: str) -> bool:
    return bool(t) and (t[0] == kind or any(isinstance(x, tuple) and _has(x, kind) for x in t[1:]))


def _people(t: Tree | None) -> list[str]:
    if not t:
        return []
    if t[0] == "says":
        return [] if t[2] == VAR else [t[2]]
    return [p for x in t[1:] if isinstance(x, tuple) for p in _people(x)]


def extract(text: str, exclusive_either: bool = False, conclude: int | None = None) -> Argument:
    """Read ``text`` into premises and conclusions.

    ``exclusive_either`` reads "A or B" as "one or the other, not both".
    ``conclude`` is the index of the clause to treat as the conclusion (``Statement.source``).
    """
    sents = _sentences(text)
    roles = _roles(sents)
    if conclude is not None and 0 <= conclude < len(roles):
        roles[conclude] = ("conclusion", roles[conclude][1])
    if not any(k == "conclusion" for k, _ in roles) and roles:
        last = clean(roles[-1][1])
        m = re.match(r"^(?:if|when|whenever) (.+?),?\s+then\s+(.+)$", last, re.I) or \
            re.match(r"^(?:if|when|whenever) ([^,]+),\s*(.+)$", last, re.I)
        if len(roles) == 1 and m:
            # A message that is one "if X then Y" asks whether Y follows from X.
            roles = [("premise", m.group(1)), ("conclusion", m.group(2))]
        elif len(roles) > 1 and (re.match(r"^\S+(?:\s+\S+){0,3}\s+must(?:n't| not)?\s+(?:be|have)\b",
                                                          last, re.I)):
            roles[-1] = ("conclusion", roles[-1][1])

    trees, reader = _parse(roles, exclusive_either)
    b = _Builder()
    b.names = reader.names
    b.alias = _pronoun_aliases(trees)

    goals = [t for (k, _), t in zip(roles, trees, strict=True) if k == "conclusion"]
    general_goal = any(_has(g, "all") or _has(g, "some") for g in goals)
    people = list(dict.fromkeys(p for t in trees for p in _people(t)))
    b.domain = [p for p in people if p != "x"]
    quantified = any(_has(t, "all") or _has(t, "some") for t in trees)
    if quantified and (general_goal or not b.domain):
        b.domain.append("x")
    # "Some dogs are brown" introduces a dog we know nothing else about
    witnesses: dict[int, str] = {}
    if general_goal:
        for i, ((k, _), t) in enumerate(zip(roles, trees, strict=True)):
            if k == "premise" and t and (t[0] == "some" or (t[0] == "not" and t[1][0] == "all")):
                w = f"w{len(witnesses) + 1}" if sum(1 for (k2, _), t2 in zip(roles, trees, strict=True) if k2 == "premise"
                                                    and t2 and (t2[0] == "some" or t2[0] == "not" and t2[1][0] == "all")) > 1 else "w"
                witnesses[i] = w
                b.domain.append(w)
                b.names[w] = w

    premises: list[Statement] = []
    conclusions: list[Statement] = []
    for i, ((kind, clause), tree) in enumerate(zip(roles, trees, strict=True)):
        words = clean(clause)
        quant = tree[0] if tree and tree[0] in ("all", "some") else \
            {"all": "some", "some": "all"}.get(tree[1][0], "") if tree and tree[0] == "not" else ""
        if kind == "conclusion":
            f = b.ground(tree)
            if f:
                note = "x stands for anyone or anything" if quant and "x" in b.domain else ""
                conclusions.append(Statement(f, words, "conclusion", note=note, quant=quant, source=i))
        elif tree and tree[0] == "all":
            for who in b.domain:
                f = b.instance(tree, who)
                if f:
                    premises.append(Statement(f, words, "stated", note=f"applied to {b.names.get(who, who)}",
                                              quant="all", source=i))
        elif i in witnesses:
            inner = tree if tree[0] == "some" else tree[1]
            f = b.instance(inner, witnesses[i])
            if f:
                premises.append(Statement(f if tree[0] == "some" else ("not", f), words, "stated",
                                          note=f"call one of them {witnesses[i]}", quant="some", source=i))
        elif tree and (tree[0] == "some" or (tree[0] == "not" and tree[1][0] == "all")) and quantified:
            # true of someone, but not of anyone in particular: it can't support a claim about a named person
            continue
        else:
            f = b.ground(tree)
            if f:
                premises.append(Statement(f, words, "stated", source=i))

    candidates = []
    if not exclusive_either:
        for x, y in reader.either:
            if VAR in str(x):
                continue
            fa, fb = b.ground(x), b.ground(y)
            if fa and fb and fa[0] in ("atom", "not") and fb[0] in ("atom", "not"):
                candidates.append(Statement(("not", ("and", fa, fb)), "the two options can't both be true",
                                            "assumed", "either"))
    arg = Argument(b.atoms, premises + _meaning_rules(b), conclusions, candidates,
                   informal_flaws=_patterns(text, roles), source="rules")
    skipped = [clean(c) for (k, c), t in zip(roles, trees, strict=True)
               if k == "premise" and t and quantified and not general_goal and (
                   t[0] == "some" or (t[0] == "not" and t[1][0] == "all"))]
    arg.unused = skipped
    return arg


def _parse(roles: list[tuple[str, str]], exclusive: bool) -> tuple[list[Tree | None], _Reader]:
    clauses = [clean(c) for _, c in roles]
    r = _Reader(exclusive)
    r.lower = {w for c in clauses for w in re.findall(r"\b[a-z][\w-]*", c)}
    clauses_q = [c for c in clauses if not re.match(r"^(?:there.{0,8}\s)?no\s+\S+\s+without\s+\S+$|^there(?:'s| is| are) no \S+$", c, re.I)]
    strong = any(re.match(r"^(?:people|those) (?:who|either|will|can|cannot|must|should|are|have|always|never|do|don't)\b",
                          c, re.I) for c in clauses) or any(_QUANTIFIED.match(c) and not re.match(r"^there (?:is|are|was|were)\b(?! (?:no|some|a|an|at)\b)", c, re.I)
                 for c in clauses_q)
    for c in clauses:
        m = re.match(rf"^(?:if|when|whenever|unless)\s+(?:{_SOMEONE})\s+.+?,\s*(?:then\s+)?(?:{_SUBJECT_PRONOUN})\b", c, re.I)
        n = re.match(rf"^(?:if|when|whenever)\s+(?:an?)\s+([a-z][\w-]*)\s+.+?,\s*(?:then\s+)?"
                     rf"(?:(?:{_SUBJECT_PRONOUN})\b|(?:the|that|an?)\s+\1\b)", c, re.I)
        p = re.match(r"^(?:if|when|whenever)\s+([a-z][\w-]*s)\s+.+?,\s*(?:then\s+)?(?:they)\b", c, re.I)
        strong = strong or bool(m or n or p) or bool(re.search(r"\b(?:only if|unless) (?:they|someone)\b", c, re.I))
    r.general = strong
    if not strong:
        # "Dogs bark. Rex is a dog.": a bare plural or "a dog ..." is general when someone is said to be one
        probe = _Reader(exclusive)
        probe.general = True
        trees = [probe.clause(c) for c in clauses]
        classes = [{k for k in _keys(t[1])} for t in trees if t and t[0] == "all" and t[1]]
        said = {k for t in trees if t for k in _keys(t, named=True)}
        linked = any(c & said for c in classes) or any(
            c & {k for t in trees if t and t[0] == "all" for k in _keys(t[2])} for c in classes)
        r.general = linked
    if r.general:   # a first pass learns the phrases and names; the second uses them
        for _ in range(2):
            r.either = []
            r.last = None
            for c in clauses:
                r.clause(c)
        r.either, r.last = [], None
    return [r.clause(c) for c in clauses], r


def _keys(t: Tree | None, named: bool = False) -> list[str]:
    if not t:
        return []
    if t[0] == "says":
        return [] if named and t[2] == VAR else [t[1]]
    return [k for x in t[1:] if isinstance(x, tuple) for k in _keys(x, named)]


def _pronoun_aliases(trees: list[Tree | None]) -> dict[str, str]:
    """"it works" means "the app works" when only one thing is ever said to work."""
    keys: set[str] = set()

    def walk(t):
        if t and t[0] == "flat":
            keys.add(polarity(t[1])[0])
        elif t:
            for x in t[1:]:
                if isinstance(x, tuple):
                    walk(x)
    for t in trees:
        walk(t)
    out = {}
    for k in keys:
        first, _, rest = k.partition(" ")
        if first in PRONOUNS and rest:
            full = [o for o in keys if o != k and o.endswith(" " + rest) and o.split()[0] not in PRONOUNS
                    and len(o.split()) - len(rest.split()) <= 3 and "if" not in o.split()]
            if len(full) == 1:
                out[k] = full[0]
        words = k.split()
        if words[-1] in ("go", "come", "pass", "win", "lose", "fail", "join", "enter", "leave", "attend"):
            longer = [o for o in keys if o.startswith(k + " ")]
            if len(longer) == 1:
                out[k] = longer[0]
    return out


# ---------------------------------------------------------------------------
# What words mean: shown as "built in" premises, never hidden
# ---------------------------------------------------------------------------
_DETAIL = (PREPOSITIONS - {"of", "than", "to", "as", "about", "without", "against"}) | {
    "today", "yesterday", "tomorrow", "every", "often", "now", "regularly"}


def _number(t: str) -> float | None:
    return float(t) if re.fullmatch(r"-?\d+(?:\.\d+)?", t) else None


def _meaning_rules(b: _Builder) -> list[Statement]:
    """What the comparisons and descriptions mean, as visible "background" premises.

    Only rules that tie together statements the message actually makes.
    """
    rules: list[Statement] = []

    def add(f: Formula, text: str) -> None:
        rules.append(Statement(f, text, "background"))

    by_id = {aid: key.split() for key, aid in b.by_key.items()}
    for a, wa in by_id.items():
        for c, wc in by_id.items():
            if a == c:
                continue
            same_person = wa[-1].startswith("@") and wa[-1] == wc[-1]
            if same_person and len(wa) > len(wc) > 1:
                pa, pc = wa[:-1], wc[:-1]
                # "convicted of bribery in 2013" includes "convicted of bribery"
                longer = pa[:len(pc)] == pc and pa[len(pc)] in _DETAIL
                # "is a talented Spanish poet" includes "is a talented poet" and "is a poet"
                kind_of = b.nominal.get(a) and b.nominal.get(c) and pa[-1] == pc[-1] and set(pc) <= set(pa) \
                    and not set(pa) & (_NONSUBSECTIVE | _DETAIL | {"of", "to"})
                inner = b.nominal.get(a) and b.nominal.get(c) and not longer and not kind_of and any(
                    w in _DETAIL | {"of"} for w in pa) and pa[:next(
                        j for j, w in enumerate(pa) if w in _DETAIL | {"of"})][-len(pc):] == pc \
                    and not set(pa) & _NONSUBSECTIVE
                if longer or kind_of or inner:
                    add(("imp", ("atom", a), ("atom", c)), f'"{b.atoms[a]}" includes "{b.atoms[c]}"')
            if a < c and len(wa) == len(wc):
                differ = [(x, y) for x, y in zip(wa, wc, strict=True) if x != y]
                if len(differ) == 1 and frozenset(differ[0]) in _ANTONYMS:
                    add(("not", ("and", ("atom", a), ("atom", c))),
                        f'"{b.atoms[a]}" and "{b.atoms[c]}" can\'t both be true')
    rel = b.relations

    def says(name: str, x: str, y: str) -> str:
        return f"{x} {name} {y}" if name in "<=" else f"{x} is {name} than {y}"

    for aid, (name, x, y) in rel.items():
        nx, ny = _number(x), _number(y)
        if nx is not None and ny is not None and name in "<=":
            true = nx < ny if name == "<" else nx == ny
            add(("atom", aid) if true else ("not", ("atom", aid)),
                f"{says(name, x, y)} is {'true' if true else 'false'} by arithmetic")
    for a, (name, x, y) in rel.items():
        for c, (name2, y2, z) in rel.items():
            if name == "<" and name2 == "<" and x == y2 and a != c:
                # x < 3 and 5 < x: compare the numbers
                hi, lo = _number(y), None
                if hi is not None and (lo := _number(z)) is not None and hi < lo:
                    add(("imp", ("atom", a), ("atom", c)), f"if {x} < {y} then {x} < {z}, since {y} < {z}")
            if name == "<" and name2 == "<" and y == z and a != c:
                lo1, lo2 = _number(x), _number(y2)
                if lo1 is not None and lo2 is not None and lo1 > lo2:
                    add(("imp", ("atom", a), ("atom", c)), f"if {x} < {y} then {y2} < {y}, since {y2} < {x}")
            if name == "<" and name2 == "<" and y == y2 and a != c:
                lo1, hi1 = _number(x), _number(z)
                if lo1 is not None and hi1 is not None and lo1 >= hi1:
                    add(("not", ("and", ("atom", a), ("atom", c))), f"{y} can't be above {x} and below {z}")
            if name == "=" or name2 != name or y2 != y or c == a:
                continue
            for d, (name3, x3, z3) in rel.items():
                if name3 == name and x3 == x and z3 == z and d not in (a, c):
                    add(("imp", ("and", ("atom", a), ("atom", c)), ("atom", d)),
                        f"if {says(name, x, y)} and {says(name, y, z)}, then {says(name, x, z)} "
                        f'(that is what "{name}" means)')
            for e, (name4, z4, x4) in rel.items():
                if name4 == name and z4 == z and x4 == x and z != x and e not in (a, c) and a < c < e:
                    add(("not", ("and", ("and", ("atom", a), ("atom", c)), ("atom", e))),
                        f"{says(name, x, y)}, {says(name, y, z)} and {says(name, z, x)} "
                        f"can't all be true: it would go round in a circle")
            if z == x and a < c:
                add(("not", ("and", ("atom", a), ("atom", c))),
                    f"{says(name, x, y)} and {says(name, y, x)} can't both be true")
    return rules


# ---------------------------------------------------------------------------
# Patterns worth questioning: spotted in the wording, not proven
# ---------------------------------------------------------------------------
def _patterns(text: str, roles: list[tuple[str, str]]) -> list[dict]:
    out: list[dict] = []
    premises = [clean(c) for k, c in roles if k == "premise"]
    goals = [clean(c) for k, c in roles if k == "conclusion"]

    def flag(kind: str, quote: str, problem: str) -> None:
        if not any(f["type"] == kind for f in out):
            out.append({"type": kind, "quote": quote, "problem": problem})

    for p in premises:
        if re.search(r"\b(?:said so|says so|told me so|told us so)\b", p, re.I) or re.match(
                r"^(?:my|the|an?|some) (?:\w+ )?(?:doctor|teacher|boss|expert|experts|scientist|celebrity|friend|"
                r"professor|article|book|news)\b.*\b(?:say|says|said|claims?|claimed|told)\b", p, re.I):
            flag("appeal to authority", p, "Someone saying it isn't the same as it being true. How would they know?")
        if re.match(r"^(?:everyone|everybody|most people|lots of people|millions(?: of people)?|all my friends|nobody|"
                    r"no one)\b.*\b(?:\w+ing|knows?|says?|thinks?|believes?|agrees?|does|do|is doing|uses?|buys?|loves?)\b", p, re.I) \
                and goals:
            flag("appeal to popularity", p, "Many people believing or doing something doesn't make it true or right.")
        if re.search(r"\b(?:already (?:spent|invested|put|paid|come)|too much (?:time|money) (?:to|into))\b", p, re.I):
            flag("sunk cost", p, "What's already spent is gone either way. Does going on make sense from here?")
        if re.search(r"^(?:either|it's either|you're either|you are either)\b.*\bor\b", p, re.I):
            flag("two options only", p, "Are these really the only two options? If there's a third, the reasoning breaks.")
        if re.search(r"\b(?:always|never)\b", p, re.I) and re.match(r"^(?:you|he|she|they|we|i|my)\b", p, re.I):
            flag("always / never", p, "One exception makes this false. Is it really every time?")
    for g in goals:
        if re.search(r"\b(?:caused?|because of|due to|thanks to|made (?:me|him|her|it|them|us)|is to blame|to blame)\b",
                     g, re.I) and any(re.search(r"\b(?:after|before|then|when|since|right after|as soon as|increase[sd]?|"
                                                r"rose|fell|went (?:up|down))\b", p, re.I) for p in premises):
            flag("after, so because", g, "Happening together, or one after the other, doesn't show that one caused the other.")
        if re.match(r"^(?:we|you|they|i|he|she|people|everyone|\w+ \w+|\w+)\s+(?:should|shouldn't|ought|must not|"
                    r"need to|have to|has to)\b", g, re.I) and not re.match(r"^it should\b", g, re.I) and not any(
                        re.search(r"\b(?:should|ought|must|right|wrong|good|bad|better|best|need|duty|fair)\b", p, re.I)
                        for p in premises):
            flag("is to ought", g, "The reasons say how things are; the conclusion says what to do. "
                                   "Something about what matters is missing in between.")
        if re.search(r"\b(?:will (?:eventually |soon )?(?:lead to|end up)|next thing you know|before you know it)\b", g, re.I):
            flag("slippery slope", g, "Each step from here to there needs its own reason.")
    return out
