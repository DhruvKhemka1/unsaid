"""Word-level knowledge for the reader: stems, verbs, number words, comparisons,
and small pieces of English grammar (singulars, third person, negation).

Nothing here decides what follows from what. It only decides when two phrases
say the same thing ("drinks coffee" / "drank coffee") and how to word a
statement about one person or thing.
"""

from __future__ import annotations

import re

CONTRACTIONS = {
    "can't": "can", "cannot": "can", "won't": "will", "don't": "do", "doesn't": "does", "didn't": "did",
    "isn't": "is", "aren't": "are", "wasn't": "was", "weren't": "were", "hasn't": "has",
    "haven't": "have", "hadn't": "had", "shouldn't": "should", "wouldn't": "would", "couldn't": "could",
    "mustn't": "must", "ain't": "is",
}
# Words that don't change which statement it is ("it should work" ~ "it works").
FILLER = {
    "is", "are", "was", "were", "be", "been", "being", "am", "do", "does", "did", "will", "would",
    "should", "must", "can", "could", "may", "might", "shall", "has", "have", "had", "the", "a", "an",
    "really", "actually", "still", "just", "definitely", "probably", "then", "also", "surely", "clearly",
    "obviously", "certainly", "well", "um", "uh", "able", "indeed", "simply", "any",
    "today", "now", "currently", "tonight",
}
PRONOUNS = {"they", "he", "she", "it", "them", "their", "his", "her", "its", "he/she", "his/her", "theirs",
            "themselves", "himself", "herself", "itself", "him"}
AUX = {"will", "would", "are", "is", "were", "was", "am", "can", "cannot", "could", "must", "should", "do",
       "does", "did", "have", "has", "had", "may", "might", "shall", *CONTRACTIONS}
COPULA = {"is", "are", "was", "were", "am", "be", "isn't", "aren't", "wasn't", "weren't"}
ADVERBS = {"often", "always", "never", "also", "usually", "sometimes", "rarely", "seldom", "still", "only",
           "just", "either", "neither", "both", "not", "now", "already", "all", "each", "ever", "once"}
_HOW_OFTEN = {"regularly", "often", "always", "frequently", "usually", "daily", "sometimes", "constantly"}
PREPOSITIONS = {"in", "on", "at", "from", "during", "for", "with", "by", "since", "until", "before", "after",
                "near", "inside", "outside", "of", "to", "into", "about", "under", "over", "through", "between",
                "among", "without", "within", "against", "across", "behind", "than", "as", "per", "via"}

_PAST = {
    "lose": "lost", "make": "made", "take": "took taken", "give": "gave given", "get": "got gotten",
    "go": "went gone goes", "come": "came", "see": "saw seen", "run": "ran", "win": "won", "pay": "paid",
    "say": "said", "write": "wrote written", "buy": "bought", "sell": "sold", "leave": "left",
    "find": "found", "hold": "held", "keep": "kept", "tell": "told", "think": "thought",
    "bring": "brought", "become": "became", "begin": "began begun", "eat": "ate eaten",
    "drink": "drank drunk", "fly": "flew flown", "meet": "met", "send": "sent", "spend": "spent",
    "build": "built", "teach": "taught", "catch": "caught", "fight": "fought", "choose": "chose chosen",
    "drive": "drove driven", "ride": "rode ridden", "speak": "spoke spoken", "steal": "stole stolen",
    "break": "broke broken", "fall": "fell fallen", "grow": "grew grown", "know": "knew known",
    "throw": "threw thrown", "sleep": "slept", "feel": "felt", "stand": "stood", "sit": "sat",
    "lead": "led", "hear": "heard", "wear": "wore worn", "forget": "forgot forgotten", "sing": "sang sung",
    "swim": "swam swum", "wake": "woke woken", "draw": "drew drawn", "shake": "shook shaken",
    "understand": "understood", "lend": "lent", "lie": "lay lain", "rise": "rose risen", "show": "shown",
    "hide": "hid hidden", "bite": "bit bitten", "freeze": "froze frozen", "ring": "rang rung",
}
_PAST_FORMS = {p: b for b, ps in _PAST.items() for p in ps.split()}
_PLURALS = {"men": "man", "women": "woman", "people": "person", "children": "child", "mice": "mouse",
            "feet": "foot", "teeth": "tooth", "geese": "goose", "wolves": "wolf", "knives": "knife",
            "lives": "life", "leaves": "leaf", "halves": "half", "selves": "self", "oxen": "ox",
            "shelves": "shelf", "thieves": "thief", "loaves": "loaf", "wives": "wife", "criteria": "criterion",
            "phenomena": "phenomenon", "humans": "human", "germans": "german", "romans": "roman"}
_IRREGULAR = {**_PLURALS, **_PAST_FORMS, "slower": "slower"}

# Verbs, so the reader can tell where "every student who studies" ends and "passes" begins.
VERBS = set("""
accept achieve act present add admire admit adopt advise affect afford agree aim allow amuse announce annoy answer
apologize appear apply approve argue arise arrange arrive ask assist assume attack attend avoid award bake bark base
beat become beg begin behave believe belong bend bet bite blame bleed blow boil book borrow bounce break breathe
breed bring build burn buy calculate call camp care carry catch cause celebrate challenge change charge chase chat
cheat check cheer choose claim clean climb close collect come command compare compete complain complete compose
concern conduct confuse connect consider consist consume contain continue contribute control cook copy cost cough
count cover crash create criticize cross cry cut cycle dance deal decide declare decorate deliver demand deny depend
describe deserve design destroy develop die dig direct disagree disappear discover discuss dislike dive divide do
draw dream dress drink drive drop drown earn eat educate elect employ encourage end enjoy enter erupt escape evolve
examine exercise exist expect experience explain explode explore express extend fail fall fear feed feel fight file
fill find finish fire fit fix float flow fly focus follow force forget forgive form found freeze gain gather get give
glow go govern graduate grow guarantee guard guess guide handle happen harm hate have heal hear heat help hide hit
hold hope host hunt hurt identify ignore illustrate imagine imply import improve include increase indicate influence
inform injure insist inspire install intend interest introduce invent invest invite involve jog joke judge jump keep
kick kill kiss know lack land last laugh launch lay lead lean learn leave lend let lie lift light like limit link
listen live look lose love maintain make manage manufacture march marry match matter mean measure meet melt mention
migrate mind miss move murder name need notice obey observe obtain occur offer open operate oppose order organize
originate outperform owe own paint park participate pass pay perform permit persuade photosynthesize pick plan plant
play please point possess post pour practice praise pray predict prefer prepare preserve prevent print produce
program promise promote protect prove provide publish pull punish purchase push put qualify quit rain raise reach
react read realize receive recognize recommend record reduce refer reflect refuse regret reject relate relax release
rely remain remember remind remove rent repair repeat replace reply report represent request require rescue research
resign respect respond rest retire return reveal ride ring rise risk roar roll rule run rush sail save say schedule
score scream search see seek seem sell send serve set settle shake share shine ship shoot shop shout show shut sign
sing sink sit ski sleep slide slow smell smile smoke solve sound speak specialize spend spread stand star start
state stay steal sting stop store strike struggle study succeed suffer suggest supply support suppose survive swear
sweat sweep swim swing take talk taste teach tear tell tend thank think threaten throw touch train translate travel
treat trust try turn understand unite update upload use vary visit voluteer volunteer vote wait wake walk want warn
wash waste watch wear weigh whisper win wish wonder work worry write yell chaperone compute conserve digest
download excel fund purr meow growl howl hiss chirp snore sneeze yawn crawl leap hop bloom rust rot shrink dissolve
evaporate orbit whistle gossip brag exaggerate donate gamble betray rebel protest negotiate commute leak creak bother hibernate inherit photograph reproduce rotate shed speed spin sponsor swallow tour tweet wag
""".split())
# Verbs spelled with a final e that "-ing" and "-ed" drop ("making" -> "make").
_E_VERBS = {v for v in VERBS if v.endswith("e") and not v.endswith(("ee", "oe", "ye"))}
_ING_NOUNS = {"thing", "king", "ring", "wing", "spring", "string", "nothing", "something", "anything", "everything",
              "evening", "morning", "during", "ceiling", "bring", "sing", "swing", "sting", "building", "wedding"}


def stem(word: str) -> str:
    """One form for "schedule", "schedules", "scheduled", "scheduling"; for "knives" and "knife"."""
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if word in _ING_NOUNS or len(word) < 4:
        return word
    for suffix in ("ing", "ied", "ies", "ed", "es", "s"):
        if not word.endswith(suffix) or len(word) - len(suffix) < 2 or word.endswith(("ss", "us", "is")):
            continue
        base = word[: -len(suffix)]
        if suffix in ("ied", "ies"):
            return base + "y" if len(base) > 1 else base + "ie"
        if suffix == "es":
            if not re.search(r"(?:[sxz]|ch|sh|o)$", base):
                continue                                    # "employees" keeps its e
            return base
        if suffix == "s":
            return _plain(base)
        if not re.search(r"[aeiouy]", base):
            return word                                     # "bed", "string"
        if base + "e" in _E_VERBS:
            return _plain(base + "e")
        if len(base) > 2 and base[-1] == base[-2] and base[-1] not in "lsez":   # stopped -> stop
            base = base[:-1]
        return _plain(base)
    return _plain(word)


def _plain(base: str) -> str:
    if base.endswith("ie") and len(base) > 4:
        return base[:-2] + "y"                              # "movie" meets "movies"
    if len(base) > 5 and base.endswith("e") and not base.endswith("ee") and base not in _E_VERBS:
        return base[:-1]
    return base


_VERB_STEMS = {stem(v) for v in VERBS}


def is_verb(word: str) -> bool:
    w = word.lower().strip(".,;")
    return w in AUX or stem(w) in _VERB_STEMS


def is_past(word: str) -> bool:
    w = word.lower()
    if w in VERBS:
        return False                                        # "succeed", "need"
    return w in ("was", "were", "had", "did") or (w in _PAST_FORMS and w != "goes") or (w.endswith("ed") and is_verb(w))


def clean(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" ,;:-\"'“”")
    text = re.sub(r"^(?:and|but|then|also|plus|well|ok|okay|so|yet|moreover|furthermore|besides|additionally|"
                  r"in addition|however|nevertheless|of course|in fact|obviously|clearly)\b,?\s+", "", text, flags=re.I)
    return re.sub(r"^(?:suppose|assume|assuming|given|imagine|say|note|we know|i know|i think|i believe|it is true|"
                  r"it's true|the fact is)(?: that)?\s+(?=\S+\s+\S)", "", text, flags=re.I).strip(" ,")


def polarity(clause: str) -> tuple[str, bool, str]:
    """(key, negated, positive_text) for a simple clause."""
    text = clause.replace("’", "'")
    negated = False
    words = []
    for w in text.split():
        lw = w.lower().strip(".,!?")
        if lw in CONTRACTIONS:
            negated = not negated
            words.append(CONTRACTIONS[lw])
        elif lw in ("not", "never"):
            negated = not negated
        elif lw == "longer" and words and words[-1].lower() == "no":
            words.pop()
            negated = not negated
        else:
            words.append(w)
    positive = " ".join(words)
    return key_of(positive), negated, clean(positive)


def key_of(positive: str) -> str:
    """Which statement this is: stems of the words that carry meaning."""
    t = positive.lower().replace("’", "'")
    t = t.replace("'re", " are").replace("'ll", " will").replace("'ve", " have").replace("'d", " would")
    t = re.sub(r"\b(it|he|she|that|there|what|who)'s\b", r"\1 is", t)
    t = re.sub(r"'s\b", "", t)
    t = re.sub(r"\b(?:is|are|was|were|am) going to (?=[a-z]+)", "", t)          # "is going to rain"
    t = re.sub(r"\b(?:at the moment|right now|these days)\b", "", t)
    tokens = re.findall(r"[a-z0-9]+(?:[.'-][a-z0-9]+)*", t)
    kept = [stem(x) for x in tokens if x not in FILLER]
    if "able" in tokens:
        kept = [x for i, x in enumerate(kept) if not (x == "to" and i == 0)]
    return " ".join(kept) or " ".join(tokens)


def phrase_key(text: str) -> str:
    """Like polarity()'s key, without pronouns: what is said, not about whom.

    "regularly drinks tea" and "drinks tea regularly" are the same, so how-often words go last.
    """
    key = [t for t in polarity(text)[0].split() if t not in PRONOUNS]
    return " ".join([t for t in key if t not in _HOW_OFTEN] + [t for t in key if t in _HOW_OFTEN])


# --- wording a statement about one person or thing ---------------------------------

def singular(noun_phrase: str) -> str:
    """"employees in the company" -> "employee in the company"."""
    words = noun_phrase.split()
    end = next((i for i, w in enumerate(words) if i and w.lower() in PREPOSITIONS), len(words))
    head = next((i for i in range(end - 1, -1, -1) if is_plural(words[i])), end - 1)
    w = words[head]
    low = w.lower()
    if low in _PLURALS:
        one = _PLURALS[low]
    elif low.endswith("ies") and len(low) > 4 and low not in ("movies", "cookies", "zombies", "species", "series"):
        one = low[:-3] + "y"
    elif re.search(r"(?:[sxz]|ch|sh)es$", low):
        short = low.endswith(("ses", "zes")) and not low.endswith(("sses", "zzes", "buses", "viruses", "gases"))
        one = low[:-1] if short else low[:-2]
    elif low.endswith("s") and not low.endswith(("ss", "us", "is")) and low not in ("species", "series", "news"):
        one = low[:-1]
    else:
        return noun_phrase
    words[head] = one.capitalize() if w[0].isupper() else one
    return " ".join(words)


def is_plural(word: str) -> bool:
    w = word.lower()
    return w in _PLURALS or (w.endswith("s") and not w.endswith(("ss", "us", "is", "'s")) and len(w) > 3)


def article(noun_phrase: str) -> str:
    if re.match(r"(?:the|a|an|one|my|your|his|her|our|their)\b", noun_phrase, re.I):
        return noun_phrase
    an = re.match(r"(?:[aeio]|u(?!s\b|ni|se|s[ae]|k)|hour|honest|honou?r|heir)", noun_phrase, re.I)
    return f"{'an' if an else 'a'} {noun_phrase}"


_THIRD = {"are": "is", "have": "has", "do": "does", "were": "was", "don't": "doesn't", "aren't": "isn't",
          "haven't": "hasn't", "weren't": "wasn't", "go": "goes"}


def third_person(verb_phrase: str) -> str:
    """"regularly drink coffee" -> "regularly drinks coffee", for a statement about one person."""
    words = verb_phrase.split()
    if len(words) > 1 and words[0].lower() in ("do", "does") and words[1].lower() in VERBS:
        words = words[1:]                                   # "does attend" -> "attends"
        verb_phrase = " ".join(words)
    for i, w in enumerate(words[:3]):
        low = w.lower()
        if low in _THIRD:
            words[i] = _THIRD[low]
            return " ".join(words)
        if low in AUX or low in PREPOSITIONS or is_past(low) or low.endswith("ing"):
            return verb_phrase
        if low in ADVERBS or low.endswith("ly"):
            continue
        if low in VERBS:
            words[i] = (w[:-1] + "ies" if re.search(r"[^aeiou]y$", w) else
                        w + "es" if re.search(r"(?:[sxz]|ch|sh|o)$", w) else w + "s")
        return " ".join(words)
    return verb_phrase


def base_form(verb: str) -> str:
    low = verb.lower()
    if low in _PAST_FORMS:
        return _PAST_FORMS[low]
    if low in VERBS:
        return low
    for cut, add in (("ies", "y"), ("ied", "y"), ("es", ""), ("s", ""), ("ed", "e"), ("ed", ""), ("d", "")):
        if low.endswith(cut) and low[: -len(cut)] + add in VERBS:
            return low[: -len(cut)] + add
    return stem(low)


def negate_text(text: str) -> str:
    """"Omar is a student" -> "Omar is not a student"; "it works" -> "it doesn't work"."""
    m = re.match(r"^(\S+) ([<=]) (\S+)$", text)
    if m:
        return f"{m.group(1)} {'≥' if m.group(2) == '<' else '≠'} {m.group(3)}"
    words = text.split()
    for i, w in enumerate(words):
        low = w.lower()
        if i and low in AUX and low not in CONTRACTIONS:
            if low in ("has", "have", "had", "do", "does", "did") and not (
                    i + 1 < len(words) and (is_past(words[i + 1]) or words[i + 1].lower() in VERBS | {"been"})):
                helper = "didn't" if low in ("had", "did") else "don't" if low in ("have", "do") else "doesn't"
                base = "do" if low in ("do", "does", "did") else "have"
                return " ".join(words[:i] + [helper, base] + words[i + 1:])
            return " ".join(words[:i] + (["cannot"] if low == "can" else [w, "not"]) + words[i + 1:])
    for i, w in enumerate(words):
        low = w.lower()
        if i and is_verb(low) and not low.endswith("ing") and (low not in VERBS or low in ("cost", "put", "cut", "hit")):
            helper = "didn't" if is_past(low) else "doesn't"
            return " ".join(words[:i] + [helper, base_form(low)] + words[i + 1:])
    for i, w in enumerate(words):
        if i and w.lower() in VERBS:
            return " ".join(words[:i] + ["don't", w] + words[i + 1:])
    return f"it is not true that {text}"


# --- comparisons --------------------------------------------------------------------

NUMBER_WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty".split())}
NUMBER_WORDS.update({"thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70",
                     "eighty": "80", "ninety": "90", "hundred": "100", "a hundred": "100", "thousand": "1000"})
# Longest phrases first, so "less than or equal to" wins over "less than".
_RELATIONS = [
    (r"(?:is\s+)?(?:less|smaller|fewer|lower)\s+than\s+or\s+equal\s+to|(?:is\s+)?at\s+most|(?:is\s+)?no\s+more\s+than|<=|≤", "<="),
    (r"(?:is\s+)?(?:greater|more|bigger|larger|higher)\s+than\s+or\s+equal\s+to|(?:is\s+)?at\s+least|(?:is\s+)?no\s+less\s+than|>=|≥", ">="),
    (r"(?:is\s+)?(?:less|smaller|fewer|lower)\s+than|<", "<"),
    (r"(?:is\s+)?(?:greater|more|bigger|larger|higher)\s+than|>", ">"),
    (r"!=|≠", "!="),
    (r"(?:is\s+)?equal\s+to|equals|is\s+the\s+same\s+as|==|=", "="),
]
_MATH_WORDS = re.compile(r"[<>=≤≥≠]|greater|less|equal|at least|at most|no more|no less", re.I)
_NOT_COMPARATIVE = {"other", "rather", "either", "neither", "whether", "under", "over", "after", "ever",
                    "never", "however", "later", "sooner", "together", "number", "order", "per"}
_COMPARATIVE = re.compile(r"^(.+?)\s+(?:is|are|was|were|tastes?|looks?|feels?|seems?|runs?)?\s*"
                          r"(?:(more|less)\s+([a-z]+)|([a-z]{3,}er))\s+than\s+(.+)$", re.I)
_RELATION = re.compile(r"^(.+?)\s*(" + "|".join(f"(?:{r})" for r, _ in _RELATIONS) + r")\s*(.+)$", re.I)


def operand(text: str) -> tuple[str, bool] | None:
    """(normalized operand, is_number), or None if it isn't a short term."""
    t = re.sub(r"\s+", " ", text.lower()).strip(" ,.")
    if " " in t:  # "the price" -> "price", but a lone "a" is a name ("a < b")
        t = re.sub(r"\b(?:the|a|an|is|are|was|were)\b", " ", t)
        t = re.sub(r"\s+", " ", t).strip(" ,.")
    if not t:
        return None
    if t in NUMBER_WORDS:
        return NUMBER_WORDS[t], True
    if re.fullmatch(r"-?\d+(?:\.\d+)?", t):
        n = float(t)
        return (str(int(n)) if n.is_integer() else str(n)), True
    if len(t.split()) <= 3 and re.fullmatch(r"[a-z_][a-z0-9_' ]*", t):
        return t, False
    return None


def comparison(text: str) -> tuple[str, bool, str] | None:
    """A comparison in one standard form: (key, negated, display).

    Every comparison becomes "x < y" or "x = y", possibly negated, so "3 > 2",
    "2 < 3" and "two is less than three" are one statement, and "x >= 5" is
    "not x < 5". Only short terms qualify (numbers, or single words on both
    sides), so "I like her more than him" is left alone.
    """
    m = _RELATION.match(text.strip())
    if not m:
        return None
    left, right = operand(m.group(1)), operand(m.group(3))
    if not left or not right:
        return None
    (a, a_num), (b, b_num) = left, right
    if not (a_num or b_num) and (" " in a or " " in b or not _MATH_WORDS.search(m.group(2))):
        return None  # "tomato is bigger than potato" is a comparative, handled by comparative
    rel = next(op for r, op in _RELATIONS if re.fullmatch(r, m.group(2).strip(), re.I))
    negated = rel in ("<=", ">=", "!=")
    if rel in ("<", ">=", "<=", ">"):
        x, y = (a, b) if rel in ("<", ">=") else (b, a)
        return f"cmp {x} < {y}", negated, f"{x} < {y}"
    x, y = sorted((a, b))
    return f"cmp {x} = {y}", negated, f"{x} = {y}"


def comparative(text: str) -> tuple[str, str, str, str] | None:
    """("tastier", x, y, key) for "x is tastier than y"; "x is less tasty than y" is y more tasty than x."""
    m = _COMPARATIVE.match(text.strip())
    if not m:
        return None
    word = (m.group(4) or "").lower()
    if word and word in _NOT_COMPARATIVE:
        return None
    left, right = operand(m.group(1)), operand(m.group(5))
    if not left or not right:
        return None
    x, y = left[0], right[0]
    if m.group(2):
        name = "more " + m.group(3).lower()
        if m.group(2).lower() == "less":
            x, y = y, x
    else:
        name = word
    return name, x, y, f"rel {name} {x} {y}"
