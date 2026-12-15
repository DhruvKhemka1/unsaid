"""Propositional logic: does the conclusion actually follow from what was said?

A message is turned into atoms (plain statements that are either true or false,
like "the app is installed") and formulas over them ("if the app is installed,
it works" is A -> B). This module then decides, exactly:

- whether the stated premises force the conclusion to be true (validity),
- if not, a counterexample: a world where everything said is true but the
  conclusion is false,
- which extra assumptions, none of them stated, would make it follow,
- structural flaws: contradictions, circular reasoning, classic fallacies.

Propositional logic is decidable: either some true/false combination makes the
premises true and the conclusion false, or none does, and the solver here finds
out which. That is a complete proof method, not a heuristic. Every result is also
exported as Lean 4 (see :func:`to_lean`) and can be verified by Lean.

Formula syntax (used by the extractors and by Claude):
    A, B, C1        atoms
    ~A  or  ¬A      not
    A & B  or  A ∧ B    and
    A | B  or  A ∨ B    or
    A -> B  or  A → B   if A then B
    A <-> B  or  A ↔ B  A exactly when B
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

from .words import PRONOUNS, is_plural, is_verb, negate_text

MAX_ATOMS = 200         # statements in one argument
MAX_CASES = 8           # up to here Lean splits into every case; beyond, it runs its own SAT solver

Formula = tuple  # ("atom", "A") | ("not", f) | ("and"|"or"|"imp"|"iff", f, g)


# ---------------------------------------------------------------------------
# Parsing and printing
# ---------------------------------------------------------------------------
_TOKEN = re.compile(r"\s*(<->|↔|->|→|[~¬!]|[&∧]|[|∨]|\(|\)|[A-Z][A-Z0-9_]*)")


class FormulaError(ValueError):
    pass


def parse(text: str) -> Formula:
    """Parse a formula like ``A & ~B -> C``."""
    tokens: list[str] = []
    pos, text = 0, text.strip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise FormulaError(f"can't read formula {text!r} at {text[pos:pos + 10]!r}")
        tokens.append(m.group(1))
        pos = m.end()
        while pos < len(text) and text[pos].isspace():
            pos += 1
    if not tokens:
        raise FormulaError("empty formula")
    f, rest = _iff(tokens)
    if rest:
        raise FormulaError(f"unexpected {rest[0]!r} in {text!r}")
    return f


def _iff(t):
    left, t = _imp(t)
    while t and t[0] in ("<->", "↔"):
        right, t = _imp(t[1:])
        left = ("iff", left, right)
    return left, t


def _imp(t):
    left, t = _or(t)
    if t and t[0] in ("->", "→"):
        right, t = _imp(t[1:])  # right-associative
        return ("imp", left, right), t
    return left, t


def _or(t):
    left, t = _and(t)
    while t and t[0] in ("|", "∨"):
        right, t = _and(t[1:])
        left = ("or", left, right)
    return left, t


def _and(t):
    left, t = _not(t)
    while t and t[0] in ("&", "∧"):
        right, t = _not(t[1:])
        left = ("and", left, right)
    return left, t


def _not(t):
    if not t:
        raise FormulaError("formula ends too early")
    if t[0] in ("~", "¬", "!"):
        inner, t = _not(t[1:])
        return ("not", inner), t
    if t[0] == "(":
        inner, t = _iff(t[1:])
        if not t or t[0] != ")":
            raise FormulaError("missing )")
        return inner, t[1:]
    if re.fullmatch(r"[A-Z][A-Z0-9_]*", t[0]):
        return ("atom", t[0]), t[1:]
    raise FormulaError(f"unexpected {t[0]!r}")


_SYMBOL = {"and": " ∧ ", "or": " ∨ ", "imp": " → ", "iff": " ↔ "}
_PREC = {"atom": 5, "not": 4, "and": 3, "or": 2, "imp": 1, "iff": 0}


def show(f: Formula, parent: int = -1) -> str:
    """Pretty-print with ¬ ∧ ∨ → ↔ and only the brackets that are needed."""
    kind = f[0]
    if kind == "atom":
        return f[1]
    if kind == "not":
        return "¬" + show(f[1], _PREC["not"])
    out = show(f[1], _PREC[kind] + (kind == "imp")) + _SYMBOL[kind] + show(f[2], _PREC[kind])
    return f"({out})" if _PREC[kind] < parent else out


def atoms_of(f: Formula) -> set[str]:
    if f[0] == "atom":
        return {f[1]}
    return set().union(*(atoms_of(g) for g in f[1:]))


def evaluate(f: Formula, world: dict[str, bool]) -> bool:
    kind = f[0]
    if kind == "atom":
        return world[f[1]]
    if kind == "not":
        return not evaluate(f[1], world)
    a, b = evaluate(f[1], world), evaluate(f[2], world)
    return {"and": a and b, "or": a or b, "imp": (not a) or b, "iff": a == b}[kind]


def neg(f: Formula) -> Formula:
    return f[1] if f[0] == "not" else ("not", f)


def conj(fs: list[Formula]) -> Formula:
    out = fs[0]
    for g in fs[1:]:
        out = ("and", out, g)
    return out


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------
@dataclass
class Statement:
    """A premise, assumption or conclusion: a formula plus the words it came from."""

    formula: Formula
    text: str
    # "background" = true by the meaning of the words, never by guesswork: a comparison
    # between two numbers, or a comparative like "tastier than" chaining (a > b > c).
    kind: str = "stated"   # stated | background | assumed | derived | conclusion
    origin: str = ""       # for assumptions: context | link | bridge | fact | either
    note: str = ""         # how a general statement was used: "applied to Socrates"
    quant: str = ""        # all | some, if the words were general
    source: int = -1       # which clause of the text it came from

    def to_dict(self) -> dict:
        out = {"formula": show(self.formula), "tree": self.formula, "text": self.text, "kind": self.kind}
        for k in ("origin", "note", "quant"):
            if getattr(self, k):
                out[k] = getattr(self, k)
        if self.source >= 0:
            out["source"] = self.source
        return out


@dataclass
class Argument:
    atoms: dict[str, str]                     # id -> plain statement
    premises: list[Statement]                 # what the speaker actually said
    conclusions: list[Statement]              # what they drew from it
    candidates: list[Statement] = field(default_factory=list)  # unstated background assumptions
    informal_flaws: list[dict] = field(default_factory=list)   # patterns in the wording, not proven
    source: str = "rules"
    unused: list[str] = field(default_factory=list)            # said, but can't bear on the conclusion

    def validate(self) -> None:
        used = set().union(*(atoms_of(s.formula) for s in self.premises + self.conclusions + self.candidates)) \
            if (self.premises or self.conclusions or self.candidates) else set()
        missing = used - set(self.atoms)
        if missing:
            raise FormulaError(f"formula uses undefined atoms: {', '.join(sorted(missing))}")
        if len(self.atoms) > MAX_ATOMS:
            raise FormulaError(f"too many statements to check ({len(self.atoms)} > {MAX_ATOMS})")


def argument_from_dict(data: dict, source: str = "edited") -> Argument:
    """An Argument from plain JSON: {"atoms": [{id, text}], "premises": [{formula, text}], ...}.

    Raises FormulaError if a formula can't be read or uses an unknown statement.
    """
    def statements(name: str, kind: str, origin: str = "") -> list[Statement]:
        return [Statement(parse(str(d["formula"])), str(d.get("text", ""))[:500],
                          d.get("kind", kind) if d.get("kind") in ("stated", "background", "assumed") else kind,
                          str(d.get("origin", origin))[:20], str(d.get("note", ""))[:200], str(d.get("quant", ""))[:4],
                          int(d.get("source", -1))) for d in data.get(name, [])]
    try:
        arg = Argument({str(a["id"]).strip(): str(a["text"]).strip()[:500] for a in data.get("atoms", [])},
                       statements("premises", "stated"), statements("conclusions", "conclusion"),
                       statements("assumptions", "assumed", "context") + statements("candidates", "assumed", "context"),
                       list(data.get("informal_flaws", [])), source=source,
                       unused=[str(u)[:500] for u in data.get("unused", [])])
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise e if isinstance(e, FormulaError) else FormulaError(f"can't read the argument: {e}") from e
    if any(not re.fullmatch(r"[A-Z][A-Z0-9_]*", a) for a in arg.atoms):
        raise FormulaError("statement ids must look like A, B or C1")
    arg.validate()
    return arg


def say(f: Formula, atoms: dict[str, str]) -> str:
    """A formula in words: "if it rains, then the street is wet"."""
    kind = f[0]
    if kind == "atom":
        return atoms.get(f[1], f[1])
    if kind == "not":
        if f[1][0] == "atom":
            return negate_text(atoms.get(f[1][1], f[1][1]))
        if f[1][0] == "not":
            return say(f[1][1], atoms)
        if f[1][0] == "or":
            return f"neither {say(f[1][1], atoms)} nor {say(f[1][2], atoms)}"
        if f[1][0] == "and":
            return f"not both {say(f[1][1], atoms)} and {say(f[1][2], atoms)}"
        return f"it is not true that {say(f[1], atoms)}"
    a, b = say(f[1], atoms), say(f[2], atoms)
    return {"and": f"{a} and {b}", "or": f"{a} or {b}", "imp": f"if {a}, then {b}",
            "iff": f"{a} exactly when {b}"}[kind]


# ---------------------------------------------------------------------------
# Deciding
# ---------------------------------------------------------------------------
class Worlds:
    """Every true/false assignment to the atoms, so entailment can be decided exactly."""

    def __init__(self, atom_ids: list[str]):
        self.ids = atom_ids
        self.all = [dict(zip(atom_ids, bits, strict=True))
                    for bits in itertools.product([True, False], repeat=len(atom_ids))]

    def models(self, fs: list[Formula], within: list[dict] | None = None) -> list[dict]:
        return [w for w in (self.all if within is None else within) if all(evaluate(f, w) for f in fs)]

    def entails(self, fs: list[Formula], goal: Formula, within: list[dict] | None = None) -> bool:
        return all(evaluate(goal, w) for w in self.models(fs, within))


def find_world(fs: list[Formula], ids: list[str]) -> dict[str, bool] | None:
    """A true/false assignment that makes every formula true, or None if there is none.

    The formulas are turned into clauses (Tseitin's method) and solved with
    DPLL: unit propagation plus backtracking. Exact, and fast for the few
    dozen statements a conversation produces.
    """
    var = {a: i + 1 for i, a in enumerate(ids)}
    clauses: list[list[int]] = []
    count = [len(ids)]

    def lit(f: Formula) -> int:
        kind = f[0]
        if kind == "atom":
            return var[f[1]]
        if kind == "not":
            return -lit(f[1])
        a, b = lit(f[1]), lit(f[2])
        if kind == "imp":
            a = -a
        count[0] += 1
        v = count[0]
        if kind == "and":
            clauses.extend([[-v, a], [-v, b], [v, -a, -b]])
        elif kind in ("or", "imp"):
            clauses.extend([[-v, a, b], [v, -a], [v, -b]])
        else:  # iff
            clauses.extend([[-v, -a, b], [-v, a, -b], [v, a, b], [v, -a, -b]])
        return v

    for f in fs:
        clauses.append([lit(f)])
    model = _dpll(clauses, {})
    if model is None:
        return None
    return {a: model.get(var[a], False) for a in ids}


def _dpll(clauses: list[list[int]], assign: dict[int, bool]) -> dict[int, bool] | None:
    assign = dict(assign)
    while True:  # unit propagation
        unit = None
        for c in clauses:
            undecided, satisfied = [], False
            for x in c:
                v = assign.get(abs(x))
                if v is None:
                    undecided.append(x)
                elif v == (x > 0):
                    satisfied = True
                    break
            if satisfied:
                continue
            if not undecided:
                return None          # a clause is false: dead end
            if len(undecided) == 1:
                unit = undecided[0]
                break
        if unit is None:
            break
        assign[abs(unit)] = unit > 0
    for c in clauses:
        if not any(assign.get(abs(x)) == (x > 0) for x in c):
            x = next(x for x in c if abs(x) not in assign)
            for value in (x > 0, x < 0):
                found = _dpll(clauses, {**assign, abs(x): value})
                if found is not None:
                    return found
            return None
    return assign


def entails(fs: list[Formula], goal: Formula, ids: list[str]) -> bool:
    return find_world([*fs, ("not", goal)], ids) is None


def _minimal(fs: list[Formula], goal: Formula, ids: list[str], order: list[int]) -> list[int]:
    """Indexes of a smallest-by-removal set of premises that still forces the goal."""
    keep = list(range(len(fs)))
    for i in order:
        rest = [j for j in keep if j != i]
        if entails([fs[j] for j in rest], goal, ids):
            keep = rest
    return keep


def _relevant(fs: list[Formula], goal: Formula) -> set[str]:
    """Atoms connected to the goal through some premise; the rest can't affect it."""
    seen, sets = set(atoms_of(goal)), [set(atoms_of(f)) for f in fs]
    grew = True
    while grew:
        grew = False
        for s in sets:
            if s & seen and not s <= seen:
                seen |= s
                grew = True
    return seen


@dataclass
class Check:
    conclusion: Statement
    verdict: str                      # follows | does not follow | contradicted | premises contradict
    relies_on: list[int]              # indexes of premises the verdict needs
    counterexample: dict | None       # world where all premises hold and the conclusion fails
    assumption_sets: list[list[Statement]]
    flaws: list[dict]
    lean: str = ""
    steps: list[dict] = field(default_factory=list)      # the proof in words
    relevant: list[str] = field(default_factory=list)    # atoms that bear on this conclusion

    def to_dict(self, atoms: dict[str, str]) -> dict:
        return {
            "conclusion": self.conclusion.to_dict(),
            "verdict": self.verdict,
            "relies_on": self.relies_on,
            "counterexample": self.counterexample,
            "assumption_sets": [[s.to_dict() for s in group] for group in self.assumption_sets],
            "flaws": self.flaws,
            "steps": self.steps,
            "relevant": self.relevant,
            "lean": self.lean,
        }


def _same(f: Formula, g: Formula, ids: list[str]) -> bool:
    return f == g or find_world([("not", ("iff", f, g))], ids) is None


def _mid(text: str) -> str:
    """A sentence as it reads inside another one: "The street is wet" -> "the street is wet"."""
    plain = re.match(r"(?:the|a|an|it|he|she|they|we|you|there|this|that|these|my|your|his|her|our|their|everyone|"
                     r"all|every|some|no|most|if|since|because)\b", text, re.I)
    return text[0].lower() + text[1:] if plain else text


def _bridges(premises: list[Statement], goal: Statement) -> list[Statement]:
    """Unstated "if ... then ..." links that would connect what was said to the conclusion."""
    out = []
    premises = [p for p in premises if p.kind != "background"]
    for p in premises:
        if p.formula[0] != "imp":
            out.append(Statement(("imp", p.formula, goal.formula),
                                 f"if {_mid(p.text)}, then {_mid(goal.text)}", "assumed", "bridge"))
    if len(premises) > 1:
        out.append(Statement(("imp", conj([p.formula for p in premises]), goal.formula),
                             f"if everything you said is true, then {_mid(goal.text)}", "assumed", "bridge"))
    return out


def _about(text: str) -> str:
    """The subject of a plain statement: "Sam is a liar" is about Sam."""
    words = text.split()
    cut = next((i for i in range(1, len(words)) if is_verb(words[i])), 0)
    who = " ".join(words[:cut])
    return "" if not cut or cut > 4 or who.lower() in PRONOUNS | {"i", "we", "you", "there", "this", "that"} else who


def _links(arg: Argument, fs: list[Formula], goal: Formula, ids: list[str]) -> list[Statement]:
    """The general rule that is missing: "anything that is a politician is a liar".

    Offered when the conclusion and something already known are about the same person or thing.
    """
    given, want = ([goal[1]], goal[2]) if goal[0] == "imp" else ([], goal)
    target = want[1] if want[0] == "not" else want
    if target[0] != "atom":
        return []
    text = arg.atoms[target[1]]
    who = _about(text)
    if not who:
        return []
    out = []
    for a in ids:
        known = arg.atoms[a]
        if a == target[1] or not known.lower().startswith(who.lower() + " ") or not entails([*fs, *given], ("atom", a), ids):
            continue
        lead = "nothing" if want[0] == "not" else "anything"
        if is_plural(who.split()[-1]):              # "vaccines contain chemicals": speak of things, not a thing
            if want[0] == "not":
                return []
            lead = "things"
        out.append(Statement(("imp", ("atom", a), want),
                             f"{lead} that {known[len(who) + 1:]} {text[len(who) + 1:]}", "assumed", "link"))
    return out


def _find_assumptions(premises: list[Formula], goal: Formula, candidates: list[Statement], ids: list[str],
                      max_size: int = 1, limit: int = 3) -> list[list[Statement]]:
    """Smallest sets of unstated assumptions that make the conclusion follow.

    An assumption set is only accepted if it is consistent with what was said,
    and if it does not simply assume the conclusion (a set that makes the
    conclusion true on its own explains nothing).
    """
    found: list[list[Statement]] = []
    for size in range(1, max_size + 1):
        for combo in itertools.combinations(candidates, size):
            fs = [c.formula for c in combo]
            if (not entails([*premises, *fs], goal, ids) or entails(fs, goal, ids)
                    or find_world([*premises, *fs], ids) is None):
                continue
            found.append(list(combo))
            if len(found) >= limit:
                return found
        if found:
            return found
    return found


def check_conclusion(arg: Argument, goal: Statement, premises: list[Statement]) -> Check:
    from .explain import explain

    ids = list(arg.atoms)
    every = [p.formula for p in premises]
    if premises and find_world(every, ids) is None:
        clash = _minimal(every, ("and", ("atom", ids[0]), ("not", ("atom", ids[0]))), ids,
                         _drop_order(premises))
        return Check(goal, "premises contradict", clash, None, [], [{
            "type": "contradiction",
            "message": "The statements contradict each other, so they can't all be true. "
                       "Logically anything would then 'follow', which means the reasoning proves nothing."}],
                     relevant=sorted(set().union(*(atoms_of(every[i]) for i in clash)), key=ids.index))

    near = _relevant(every, goal.formula)
    local = [i for i, p in enumerate(premises) if atoms_of(p.formula) & near]
    near_ids = [a for a in ids if a in near]
    fs = [every[i] for i in local]
    order = _drop_order([premises[i] for i in local])
    flaws: list[dict] = []

    if any(_same(p.formula, goal.formula, near_ids) for p in premises
           if p.kind in ("stated", "derived") and atoms_of(p.formula) <= near):
        flaws.append({"type": "circular",
                      "message": "The conclusion just restates something already said, so it gives no new support."})
    if entails([], goal.formula, near_ids):
        flaws.append({"type": "empty", "message": "The conclusion is true no matter what, so it says nothing."})

    if entails(fs, goal.formula, near_ids):
        core = [local[i] for i in _minimal(fs, goal.formula, near_ids, order)]
        return Check(goal, "follows", core, None, [], flaws, relevant=near_ids,
                     steps=explain([premises[i] for i in core], core, goal.formula, arg.atoms))

    counter = find_world([*every, ("not", goal.formula)], ids)
    if find_world([*fs, goal.formula], near_ids) is None:
        core = [local[i] for i in _minimal(fs, neg(goal.formula), near_ids, order)]
        msg = ("What was said actually rules this conclusion out: whenever the statements "
               "are all true, the conclusion is false.")
        refuted = [b for b in _bridges(premises, goal) if find_world([*every, b.formula], ids) is None]
        if refuted:
            msg += (f" So the unstated belief behind it, {refuted[0].text}, is shown to be false "
                    "by the other statements. Something about it is not as assumed.")
        flaws.append({"type": "contradicted", "message": msg})
        return Check(goal, "contradicted", core, counter, [], flaws, relevant=near_ids,
                     steps=explain([premises[i] for i in core], core, neg(goal.formula), arg.atoms))

    if not premises:
        flaws.append({"type": "unsupported", "message": "This is asserted with no reasons given."})
    flaws += _named_fallacies(arg, [premises[i] for i in local], goal, near_ids)

    context = [c for c in arg.candidates if c.formula != goal.formula]
    facts = [Statement(f, say(f, arg.atoms), "assumed", "fact") for a in near_ids
             if not re.match(r"^(?:x|w\d*) ", arg.atoms[a]) for f in (("atom", a), ("not", ("atom", a)))]
    links = _links(arg, every, goal.formula, ids)
    bridges = _bridges(premises, goal)
    sets = _find_assumptions(every, goal.formula, context, ids, max_size=2) \
        or _find_assumptions(fs, goal.formula, facts, near_ids) \
        or _find_assumptions(every, goal.formula, links, ids) \
        or _find_assumptions(every, goal.formula, bridges[:-1] if len(bridges) > 1 else bridges, ids) \
        or _find_assumptions(every, goal.formula, bridges[-1:], ids) \
        or (_find_assumptions(fs, goal.formula, facts, near_ids, max_size=2) if len(facts) <= 24 else [])
    if sets:
        flaws.append({"type": "hidden-assumption",
                      "message": "The conclusion only follows if you also accept something that was never said "
                                 "(see the assumptions below)."})
    # show what else is known too: "Sam is a politician" belongs in the picture of why he may not be a liar
    shown = ids if len(ids) <= 8 else [a for a in ids if a in near | set().union(
        *(atoms_of(s.formula) for g in sets for s in g), set())]
    return Check(goal, "does not follow", [], counter, sets, flaws, relevant=shown)


def _drop_order(premises: list[Statement]) -> list[int]:
    """Try to do without built-in rules first, then without the latest statements."""
    n = range(len(premises))
    return [i for i in n if premises[i].kind == "background"] + \
        [i for i in reversed(n) if premises[i].kind != "background"]


def _named_fallacies(arg: Argument, premises: list[Statement], goal: Statement, ids: list[str]) -> list[dict]:
    out: list[dict] = []
    fs = [p.formula for p in premises]
    g = goal.formula

    def told(f: Formula) -> str:
        return say(f, arg.atoms)

    def add(kind: str, message: str) -> None:
        if kind not in {f["type"] for f in out}:
            out.append({"type": kind, "message": message})

    rules = [p.formula for p in premises if p.formula[0] == "imp" and p.kind != "background"]
    for _, ante, cons in rules:
        rule = told(("imp", ante, cons))
        if _same(g, ante, ids) and entails(fs, cons, ids):
            add("affirming the consequent",
                f'"{rule[0].upper() + rule[1:]}" doesn\'t work backwards. '
                f"That {told(cons)} doesn't show that {told(ante)}: it could have another cause.")
        if _same(g, neg(cons), ids) and entails(fs, neg(ante), ids):
            add("denying the antecedent",
                f'"{rule[0].upper() + rule[1:]}" says nothing about the other case. '
                f"Even though {told(neg(ante))}, {told(cons)} could still be true for another reason.")
        if g[0] == "imp" and _same(g[1], cons, ids) and _same(g[2], ante, ids):
            add("reversing the rule", "The rule was turned around. All A being B doesn't make all B into A.")
        if g[0] == "imp" and _same(g[1], neg(ante), ids) and _same(g[2], neg(cons), ids):
            add("negating the rule", "A rule about one group says nothing about everyone outside it.")
    ends = {}
    for _, ante, cons in rules:
        ends.setdefault(show(cons), []).append(ante)
    for cons, antes in ends.items():
        if len(antes) > 1:
            pair = (g[1], g[2]) if g[0] == "imp" else None
            if pair and any(_same(pair[0], a, ids) for a in antes) and any(_same(pair[1], a, ids) for a in antes):
                add("shared trait", "Two groups having something in common doesn't make one part of the other.")
            for a in antes:
                if _same(g, a, ids) and any(entails(fs, b, ids) for b in antes if b != a):
                    add("shared trait", f"Both lead to \"{told(parse(cons))}\", but sharing that doesn't make them the same.")
    for p in premises:
        f = p.formula
        if f[0] == "or":
            for a, b in ((f[1], f[2]), (f[2], f[1])):
                if _same(g, neg(b), ids) and entails(fs, a, ids):
                    add("affirming a disjunct", f"\"{told(f)}\" allows both. One being true doesn't rule out the other.")
        if f[0] == "not" and f[1][0] == "and":
            for a, b in ((f[1][1], f[1][2]), (f[1][2], f[1][1])):
                if _same(g, b, ids) and entails(fs, neg(a), ids):
                    add("denying a conjunct", "Not both being true doesn't mean one of them has to be.")
    if arg.unused and g[0] != "imp":
        add("some isn't all", f'"{arg.unused[0]}" doesn\'t say which ones.')
    said = [p for p in premises if p.kind == "stated"]
    if goal.quant == "all" and g[0] != "not" and said and not any(p.quant == "all" for p in said):
        add("hasty generalization", "A few examples can't show that something holds for all of them.")
    return out


@dataclass
class Report:
    argument: Argument
    checks: list[Check]
    flaws: list[dict]
    lean: str = ""
    lean_result: dict | None = None

    def to_dict(self) -> dict:
        a = self.argument
        return {
            "source": a.source,
            "atoms": [{"id": k, "text": v, "negated": negate_text(v)} for k, v in a.atoms.items()],
            "premises": [p.to_dict() for p in a.premises],
            "candidates": [c.to_dict() for c in a.candidates],
            "checks": [c.to_dict(a.atoms) for c in self.checks],
            "flaws": self.flaws,
            "informal_flaws": a.informal_flaws,
            "unused": a.unused,
            "lean": self.lean,
            "lean_result": self.lean_result,
        }


def check(arg: Argument) -> Report:
    """Check every conclusion against everything stated.

    A conclusion that follows is added as a derived premise for later ones, so
    chains of reasoning ("A, so B. B, so C") are checked step by step.
    """
    arg.validate()
    ids = list(arg.atoms)
    flaws: list[dict] = []
    if arg.premises and find_world([p.formula for p in arg.premises], ids) is None:
        flaws.append({"type": "contradiction",
                      "message": "Some of the statements contradict each other: they can't all be true at once."})
    checks: list[Check] = []
    derived: list[Statement] = []
    for goal in arg.conclusions:
        premises = arg.premises + derived
        c = check_conclusion(arg, goal, premises)
        c.lean = to_lean(arg, c, premises)
        checks.append(c)
        if c.verdict == "follows":
            derived.append(Statement(goal.formula, goal.text, "derived"))
    if not arg.conclusions:
        flaws.append({"type": "no-conclusion",
                      "message": "No conclusion was found, so there is nothing to check. Words like "
                                 "'so', 'therefore' or 'because' mark what is supposed to follow from what."})
    return Report(arg, checks, flaws, lean_file(arg, checks))


# ---------------------------------------------------------------------------
# Lean 4 export
# ---------------------------------------------------------------------------
def _lean_expr(f: Formula, world: dict[str, bool] | None = None) -> str:
    """A Bool expression in Lean 4 core syntax (no Mathlib needed)."""
    kind = f[0]
    if kind == "atom":
        return ("true" if world[f[1]] else "false") if world is not None else f[1]
    if kind == "not":
        return f"(!{_lean_expr(f[1], world)})"
    a, b = _lean_expr(f[1], world), _lean_expr(f[2], world)
    return {"and": f"({a} && {b})", "or": f"({a} || {b})",
            "imp": f"((!{a}) || {b})", "iff": f"({a} == {b})"}[kind]


def _comment(text: str) -> str:
    return text.replace("\n", " ").replace("-/", "- /")[:120]


def _theorem(name: str, doc: str, ids: list[str], hyps: list[tuple[Formula, str]], goal: Formula) -> str:
    """One Lean theorem over Bools. Few statements: split into every case and let the
    kernel compute. Many: `bv_decide`, Lean's own SAT solver with a checked certificate."""
    used = sorted(set().union(atoms_of(goal), *(atoms_of(f) for f, _ in hyps)), key=ids.index)
    lines = [f"/-- {doc} -/", f"theorem {name} ({' '.join(used)} : Bool)"]
    lines += [f"    (h{i} : {_lean_expr(f)} = true)  -- {note}" for i, (f, note) in enumerate(hyps, 1)]
    lines.append(f"    : {_lean_expr(goal)} = true := by")
    if len(used) > MAX_CASES:
        lines.append("  bv_decide")
    else:
        revert = f"revert {' '.join(f'h{i}' for i in range(1, len(hyps) + 1))}; " if hyps else ""
        lines.append(f"  {revert}" + " <;> ".join(f"cases {a}" for a in used) + " <;> decide")
    return "\n".join(lines)


def to_lean(arg: Argument, c: Check, premises: list[Statement]) -> str:
    """Lean 4 for this check: a theorem if it follows (or is ruled out), an example
    of a counterexample if it doesn't, and what would hold with the missing assumption."""
    name = "c_" + (re.sub(r"\W+", "_", c.conclusion.text.lower(), flags=re.ASCII).strip("_")[:40] or "conclusion")
    ids = list(arg.atoms)
    said = _comment(c.conclusion.text)
    goal = c.conclusion.formula
    core = [(premises[i].formula, _premise_note(premises[i])) for i in c.relies_on]
    if c.verdict == "follows":
        return _theorem(name, f'"{said}" follows from what was said.', ids, core, goal)
    if c.verdict == "premises contradict":
        return _theorem(f"{name}_clash", "These statements can't all be true: together they prove a falsehood.",
                        ids, core, ("and", ("atom", c.relevant[0]), ("not", ("atom", c.relevant[0]))))
    world = c.counterexample
    body = " && ".join(_lean_expr(p.formula, world) for p in premises) or "true"
    values = ", ".join(f"{a} = {str(world[a]).lower()}" for a in c.relevant)
    out = [f"/-- \"{said}\" does NOT follow. Counterexample: {values}:",
           "    everything stated is true, yet the conclusion is false. -/",
           f"example : ({body}) = true ∧ {_lean_expr(goal, world)} = false := by decide"]
    if c.verdict == "contradicted":
        out += ["", _theorem(f"{name}_is_false", f'What was said rules out "{said}".', ids, core, ("not", goal))]
    for group in c.assumption_sets[:1]:
        fs = [p.formula for p in premises]
        extra = [s.formula for s in group]
        keep = _minimal([*extra, *fs], goal, ids, [i + len(extra) for i in _drop_order(premises)])
        hyps = [(fs[i - len(extra)], _premise_note(premises[i - len(extra)])) for i in keep if i >= len(extra)]
        hyps += [(s.formula, f"ASSUMED: {_comment(s.text)}") for s in group]
        out += ["", _theorem(f"{name}_if_assumed",
                             f'With the unstated assumption(s) below, "{said}" would follow.', ids, hyps, goal)]
    return "\n".join(out)


def _premise_note(p: Statement) -> str:
    return ("BUILT IN: " if p.kind == "background" else "") + _comment(p.text) + (f" ({p.note})" if p.note else "")


def lean_file(arg: Argument, checks: list[Check]) -> str:
    names: dict[str, int] = {}
    blocks = []
    for c in checks:
        block = c.lean
        for m in re.finditer(r"(?:theorem) (\w+)", block):  # keep theorem names unique
            nm = m.group(1)
            names[nm] = names.get(nm, 0) + 1
            if names[nm] > 1:
                block = block.replace(f"theorem {nm} ", f"theorem {nm}_{names[nm]} ", 1)
        blocks.append(block)
    body = "\n\n".join(blocks)
    header = ["-- Generated by unsaid (https://github.com/DhruvKhemka1/unsaid).",
              "-- Each statement is a Bool: true or false. Check with:  lean this_file.lean"]
    if "bv_decide" in body:
        header.append("import Std.Tactic.BVDecide")
    header.append("")
    header += [f"-- {a} : {_comment(t)}" for a, t in arg.atoms.items()]
    return "\n".join(header) + "\n\n" + body + "\n"


def _comment(text: str) -> str:
    return text.replace("\n", " ").replace("-/", "- /")[:120]


def run_lean(source: str, timeout: int = 60) -> dict | None:
    """Verify ``source`` with the `lean` executable, if it is installed. None if it isn't."""
    import os
    import shutil
    import subprocess
    import tempfile
    # elan installs to ~/.elan/bin, which isn't on PATH for servers started outside a login shell
    exe = shutil.which("lean") or shutil.which("lean", path=os.path.expanduser("~/.elan/bin"))
    if not exe:
        return None
    with tempfile.TemporaryDirectory() as d:
        path = f"{d}/unsaid_check.lean"
        with open(path, "w", encoding="utf-8") as f:
            f.write(source)
        try:
            p = subprocess.run([exe, path], capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"ok": False, "output": f"Lean took longer than {timeout}s"}
    return {"ok": p.returncode == 0, "output": (p.stdout + p.stderr).strip()[:4000]}
