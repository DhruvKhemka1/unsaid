"""Propositional logic: does the conclusion actually follow from what was said?

A message is turned into atoms (plain statements that are either true or false,
like "the app is installed") and formulas over them ("if the app is installed,
it works" is A -> B). This module then decides, exactly:

- whether the stated premises force the conclusion to be true (validity),
- if not, a counterexample: a world where everything said is true but the
  conclusion is false,
- which extra assumptions, none of them stated, would make it follow,
- structural flaws: contradictions, circular reasoning, classic fallacies.

Propositional logic is decidable, so checking every true/false combination of
the atoms is a complete proof method, not a heuristic. Every check can also be
exported as a Lean 4 theorem (see :func:`to_lean`) and verified by Lean.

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

MAX_ATOMS = 16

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
    kind: str = "stated"   # stated | assumed | derived | conclusion
    origin: str = ""       # for assumptions: context | bridge | fact

    def to_dict(self) -> dict:
        return {"formula": show(self.formula), "text": self.text, "kind": self.kind,
                **({"origin": self.origin} if self.origin else {})}


@dataclass
class Argument:
    atoms: dict[str, str]                     # id -> plain statement that is true or false
    premises: list[Statement]                 # what the speaker actually said
    conclusions: list[Statement]              # what they drew from it
    candidates: list[Statement] = field(default_factory=list)  # unstated background assumptions
    informal_flaws: list[dict] = field(default_factory=list)   # from Claude, not proven
    source: str = "rules"

    def validate(self) -> None:
        used = set().union(*(atoms_of(s.formula) for s in self.premises + self.conclusions + self.candidates)) \
            if (self.premises or self.conclusions or self.candidates) else set()
        missing = used - set(self.atoms)
        if missing:
            raise FormulaError(f"formula uses undefined atoms: {', '.join(sorted(missing))}")
        if len(self.atoms) > MAX_ATOMS:
            raise FormulaError(f"too many statements to check exactly ({len(self.atoms)} > {MAX_ATOMS})")


# ---------------------------------------------------------------------------
# Checking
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


@dataclass
class Check:
    conclusion: Statement
    verdict: str                      # follows | does not follow | contradicted | premises contradict
    relies_on: list[int]              # indexes of premises the conclusion needs
    counterexample: dict | None       # world where all premises hold and the conclusion fails
    assumption_sets: list[list[Statement]]
    flaws: list[dict]
    lean: str = ""

    def to_dict(self, atoms: dict[str, str]) -> dict:
        return {
            "conclusion": self.conclusion.to_dict(),
            "verdict": self.verdict,
            "relies_on": self.relies_on,
            "counterexample": self.counterexample,
            "assumption_sets": [[s.to_dict() for s in group] for group in self.assumption_sets],
            "flaws": self.flaws,
            "lean": self.lean,
        }


def _equivalent(w: Worlds, f: Formula, g: Formula) -> bool:
    return all(evaluate(f, x) == evaluate(g, x) for x in w.all)


def _bridges(arg: Argument, premises: list[Statement], goal: Statement) -> list[Statement]:
    """Unstated "if ... then ..." links that would connect what was said to the conclusion."""
    out = []
    for p in premises:
        if p.formula[0] != "imp":
            out.append(Statement(("imp", p.formula, goal.formula),
                                 f'if "{p.text}" then "{goal.text}"', "assumed", "bridge"))
    if len(premises) > 1:
        out.append(Statement(("imp", conj([p.formula for p in premises]), goal.formula),
                             "if everything stated is true, then " + f'"{goal.text}"', "assumed", "bridge"))
    return out


def _facts(arg: Argument, goal: Statement) -> list[Statement]:
    out = []
    for a, text in arg.atoms.items():
        out.append(Statement(("atom", a), f'"{text}" is true', "assumed", "fact"))
        out.append(Statement(("not", ("atom", a)), f'"{text}" is false', "assumed", "fact"))
    return out


def _find_assumptions(w: Worlds, premises: list[Statement], goal: Statement,
                      candidates: list[Statement], max_size: int = 2, limit: int = 3) -> list[list[Statement]]:
    """Smallest sets of unstated assumptions that make the conclusion follow.

    An assumption set is only accepted if it is consistent with what was said,
    and if it does not simply assume the conclusion (a set that makes the
    conclusion true on its own explains nothing).
    """
    base = w.models([p.formula for p in premises])
    found: list[list[Statement]] = []
    seen: set[str] = set()
    for size in range(1, max_size + 1):
        for combo in itertools.combinations(candidates, size):
            fs = [c.formula for c in combo]
            key = " ; ".join(sorted(show(f) for f in fs))
            if key in seen:
                continue
            seen.add(key)
            if any(set(show(f) for f in fs) >= set(show(g) for g in s) for s in
                   ([x.formula for x in grp] for grp in found)):
                continue  # a smaller set already works
            if w.entails(fs, goal.formula):
                continue  # this just assumes the answer
            models = w.models(fs, base)
            if models and all(evaluate(goal.formula, m) for m in models):
                found.append(list(combo))
                if len(found) >= limit:
                    return found
        if found:
            return found
    return found


def check_conclusion(arg: Argument, goal: Statement, premises: list[Statement], w: Worlds) -> Check:
    fs = [p.formula for p in premises]
    flaws: list[dict] = []
    base = w.models(fs)

    if premises and not base:
        return Check(goal, "premises contradict", [], None, [], [{
            "type": "contradiction",
            "message": "The statements contradict each other, so they can't all be true. "
                       "Logically anything would then 'follow', which means the reasoning proves nothing."}])

    if any(_equivalent(w, p.formula, goal.formula) for p in premises):
        flaws.append({"type": "circular",
                      "message": "The conclusion just restates something already said, so it gives no new support."})
    if all(evaluate(goal.formula, x) for x in w.all):
        flaws.append({"type": "empty", "message": "The conclusion is true no matter what, so it says nothing."})

    if all(evaluate(goal.formula, m) for m in base):
        needed = [i for i, _ in enumerate(premises)
                  if not w.entails([f for j, f in enumerate(fs) if j != i], goal.formula)]
        if not premises:
            needed = []
        return Check(goal, "follows", needed, None, [], flaws)

    counter = next(m for m in base if not evaluate(goal.formula, m))
    if all(not evaluate(goal.formula, m) for m in base):
        verdict = "contradicted"
        msg = ("What was said actually rules this conclusion out: whenever the statements "
               "are all true, the conclusion is false.")
        refuted = [b for b in _bridges(arg, premises, goal)
                   if b.origin == "bridge" and not w.models(fs + [b.formula])]
        if refuted:
            msg += (f" So the unstated belief behind it, {refuted[0].text}, is shown to be false "
                    "by the other statements. Something about it is not as assumed.")
        flaws.append({"type": "contradicted", "message": msg})
    else:
        verdict = "does not follow"
        if not premises:
            flaws.append({"type": "unsupported", "message": "This is asserted with no reasons given."})
        flaws += _named_fallacies(w, premises, goal)

    sets: list[list[Statement]] = []
    if verdict == "does not follow":
        context = [c for c in arg.candidates if c.formula != goal.formula]
        sets = _find_assumptions(w, premises, goal, context, max_size=2)
        bridges = _bridges(arg, premises, goal)
        for group in (bridges[:-1] if len(premises) > 1 else bridges, bridges[-1:]):
            if not sets:
                sets = _find_assumptions(w, premises, goal, context + group, max_size=1)
        if not sets:
            sets = _find_assumptions(w, premises, goal, _facts(arg, goal), max_size=2)
        if sets:
            flaws.append({"type": "hidden-assumption",
                          "message": "The conclusion only follows if you also accept something that was never said "
                                     "(see the assumptions below)."})
    return Check(goal, verdict, [], counter, sets, flaws)


def _named_fallacies(w: Worlds, premises: list[Statement], goal: Statement) -> list[dict]:
    out = []
    fs = [p.formula for p in premises]
    for p in premises:
        if p.formula[0] != "imp":
            continue
        ante, cons = p.formula[1], p.formula[2]
        if _equivalent(w, goal.formula, ante) and w.entails(fs, cons):
            out.append({"type": "affirming the consequent",
                        "message": f'From "if {show(ante)} then {show(cons)}" and {show(cons)} being true, '
                                   f"it doesn't follow that {show(ante)} is true: {show(cons)} could have another cause."})
        if _equivalent(w, goal.formula, neg(cons)) and w.entails(fs, neg(ante)):
            out.append({"type": "denying the antecedent",
                        "message": f'From "if {show(ante)} then {show(cons)}" and {show(ante)} being false, '
                                   f"it doesn't follow that {show(cons)} is false: it could be true for another reason."})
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
            "atoms": [{"id": k, "text": v} for k, v in a.atoms.items()],
            "premises": [p.to_dict() for p in a.premises],
            "candidates": [c.to_dict() for c in a.candidates],
            "checks": [c.to_dict(a.atoms) for c in self.checks],
            "flaws": self.flaws,
            "informal_flaws": a.informal_flaws,
            "lean": self.lean,
            "lean_result": self.lean_result,
        }


def check(arg: Argument) -> Report:
    """Check every conclusion against everything stated.

    A conclusion that follows is added as a derived premise for later ones, so
    chains of reasoning ("A, so B. B, so C") are checked step by step.
    """
    arg.validate()
    w = Worlds(list(arg.atoms))
    flaws: list[dict] = []
    if arg.premises and not w.models([p.formula for p in arg.premises]):
        flaws.append({"type": "contradiction",
                      "message": "Some of the statements contradict each other: they can't all be true at once."})
    checks: list[Check] = []
    derived: list[Statement] = []
    for goal in arg.conclusions:
        c = check_conclusion(arg, goal, arg.premises + derived, w)
        c.lean = to_lean(arg, c, arg.premises + derived)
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


def to_lean(arg: Argument, c: Check, premises: list[Statement]) -> str:
    """One Lean 4 declaration for this check.

    Each statement is a Bool, so the proof is a case split over every
    true/false combination: the same method the Python checker uses, run
    independently by Lean's kernel.
    """
    name = "c_" + (re.sub(r"\W+", "_", c.conclusion.text.lower()).strip("_")[:40] or "conclusion")
    ids = sorted(arg.atoms)
    if c.verdict == "follows":
        used = premises
        lines = [f"/-- \"{_comment(c.conclusion.text)}\" follows from what was said. -/",
                 f"theorem {name} ({' '.join(ids)} : Bool)"]
        for i, p in enumerate(used, 1):
            lines.append(f"    (h{i} : {_lean_expr(p.formula)} = true)  -- {_comment(p.text)}")
        hyps = " ".join(f"h{i}" for i in range(1, len(used) + 1))
        lines.append(f"    : {_lean_expr(c.conclusion.formula)} = true := by")
        revert = f"revert {hyps}; " if hyps else ""
        lines.append(f"  {revert}" + " <;> ".join(f"cases {a}" for a in ids) + " <;> decide")
        return "\n".join(lines)
    if c.verdict == "premises contradict":
        return f"-- \"{_comment(c.conclusion.text)}\": the premises contradict each other; nothing to prove."
    world = c.counterexample
    body = " && ".join(_lean_expr(p.formula, world) for p in premises) or "true"
    values = ", ".join(f"{a} = {str(world[a]).lower()}" for a in ids)
    out = [f"/-- \"{_comment(c.conclusion.text)}\" does NOT follow. Counterexample: {values}:",
           "    everything stated is true, yet the conclusion is false. -/",
           f"example : ({body}) = true ∧ {_lean_expr(c.conclusion.formula, world)} = false := by decide"]
    for group in c.assumption_sets[:1]:
        hyp_start = len(premises)
        lines = [f"/-- With the unstated assumption(s) below, \"{_comment(c.conclusion.text)}\" would follow. -/",
                 f"theorem {name}_if_assumed ({' '.join(ids)} : Bool)"]
        for i, p in enumerate(premises, 1):
            lines.append(f"    (h{i} : {_lean_expr(p.formula)} = true)  -- {_comment(p.text)}")
        for j, s in enumerate(group, hyp_start + 1):
            lines.append(f"    (h{j} : {_lean_expr(s.formula)} = true)  -- ASSUMED: {_comment(s.text)}")
        hyps = " ".join(f"h{i}" for i in range(1, hyp_start + len(group) + 1))
        lines.append(f"    : {_lean_expr(c.conclusion.formula)} = true := by")
        lines.append(f"  revert {hyps}; " + " <;> ".join(f"cases {a}" for a in ids) + " <;> decide")
        out += ["", *lines]
    return "\n".join(out)


def lean_file(arg: Argument, checks: list[Check]) -> str:
    header = ["-- Generated by unsaid (https://github.com/DhruvKhemka1/unsaid).",
              "-- Each statement is a Bool: true or false. Check with:  lean this_file.lean",
              ""]
    header += [f"-- {a} : {_comment(t)}" for a, t in arg.atoms.items()]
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
    return "\n".join(header) + "\n\n" + "\n\n".join(blocks) + "\n"


def run_lean(source: str, timeout: int = 60) -> dict | None:
    """Verify ``source`` with the `lean` executable, if it is installed. None if it isn't."""
    import shutil
    import subprocess
    import tempfile
    exe = shutil.which("lean")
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
