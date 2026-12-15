"""A proof in words: the short chain of steps from what was said to the conclusion.

The solver only says *whether* a conclusion follows. This module finds *why*, the
way a person would argue it: use a rule whose conditions are met, note what that
gives, repeat. If that isn't enough it supposes the opposite and looks for a
clash, or looks at the two possible cases.
"""

from __future__ import annotations

from .logic import Formula, Statement, atoms_of, conj, neg, say

Literal = tuple[str, bool]


def _clauses(f: Formula, positive: bool = True) -> list[frozenset[Literal]] | None:
    """Conjunctive normal form by distribution; None if it would get large."""
    kind = f[0]
    if kind == "atom":
        return [frozenset({(f[1], positive)})]
    if kind == "not":
        return _clauses(f[1], not positive)
    if kind == "iff":
        a, b = f[1], f[2]
        both = ("and", ("imp", a, b), ("imp", b, a))
        return _clauses(both if positive else ("and", ("or", a, b), ("or", ("not", a), ("not", b))), True)
    left = _clauses(f[1], not positive if kind == "imp" else positive)
    right = _clauses(f[2], positive)
    if left is None or right is None:
        return None
    if (kind == "and") == positive:
        return left + right
    out = [a | b for a in left for b in right]
    out = [c for c in out if not any((x, not v) in c for x, v in c)]
    return out if len(out) <= 64 else None


class _Proof:
    def __init__(self, premises: list[Statement], indexes: list[int], atoms: dict[str, str]):
        self.premises, self.indexes, self.atoms = premises, indexes, atoms
        self.rules: list[tuple[frozenset[Literal], int]] = []
        for i, p in enumerate(premises):
            for c in _clauses(p.formula) or []:
                self.rules.append((c, i))

    def run(self, supposed: list[Literal], goal: Literal | None) -> list[dict] | None:
        """Unit propagation with reasons. Reaches ``goal``, or a clash if goal is None."""
        why: dict[Literal, tuple[int, list[Literal]]] = {lit: (-1, []) for lit in supposed}
        if goal and goal in why:
            return []
        moved = True
        while moved:
            moved = False
            for clause, i in self.rules:
                if any(lit in why for lit in clause):
                    continue
                left = [(a, v) for a, v in clause if (a, not v) not in why]
                used = sorted((a, not v) for a, v in clause if (a, not v) in why)
                if not left:
                    if goal is None:
                        return self._trace(why, used) + [self._clash(i, used)]
                    continue
                if len(left) == 1:
                    why[left[0]] = (i, used)
                    moved = True
                    if goal == left[0]:
                        return self._trace(why, [goal])
        return None

    def _trace(self, why: dict, ends: list[Literal]) -> list[dict]:
        need, order = set(), []

        def visit(lit: Literal) -> None:
            if lit in need:
                return
            need.add(lit)
            for x in why[lit][1]:
                visit(x)
            order.append(lit)
        for e in ends:
            visit(e)
        return [self._step(lit, *why[lit]) for lit in order if why[lit][0] >= 0]

    def _words(self, lit: Literal) -> str:
        f = ("atom", lit[0])
        return say(f if lit[1] else ("not", f), self.atoms)

    def _source(self, i: int) -> dict:
        p = self.premises[i]
        return {"premise": self.indexes[i], "rule": p.text, "kind": p.kind, **({"note": p.note} if p.note else {})}

    def _step(self, lit: Literal, i: int, used: list[Literal]) -> dict:
        return {"do": "so" if used else "given", "text": self._words(lit), "atom": lit[0], "value": lit[1],
                "because": [self._words(x) for x in used], **self._source(i)}

    def _clash(self, i: int, used: list[Literal]) -> dict:
        return {"do": "clash", "text": "That can't be", "because": [self._words(x) for x in used], **self._source(i)}


def _literal(f: Formula) -> Literal | None:
    if f[0] == "atom":
        return f[1], True
    if f[0] == "not" and f[1][0] == "atom":
        return f[1][1], False
    return None


def _literals(f: Formula) -> list[Literal] | None:
    """The literals of a plain conjunction, else None."""
    lit = _literal(f)
    if lit:
        return [lit]
    if f[0] == "and":
        a, b = _literals(f[1]), _literals(f[2])
        return a + b if a and b else None
    cs = _clauses(f)
    if cs and all(len(c) == 1 for c in cs):
        return [next(iter(c)) for c in cs]
    return None


def _prove(p: _Proof, goal: Formula, given: list[Literal], depth: int) -> list[dict] | None:
    lits = _literals(goal)
    if lits:
        out: list[dict] = []
        for lit in lits:
            part = p.run(given, lit)
            if part is None:
                out = []
                break
            out += [s for s in part if s not in out]
        if out or all(x in given for x in lits):
            return out
    elif goal[0] == "and":
        a, b = _prove(p, goal[1], given, depth), _prove(p, goal[2], given, depth)
        if a is not None and b is not None:
            return a + [s for s in b if s not in a]
    elif goal[0] == "imp":
        start = _literals(goal[1])
        if start:
            rest = _prove(p, goal[2], given + start, depth)
            if rest is not None:
                return [{"do": "suppose", "text": say(goal[1], p.atoms)}, *rest]
    elif goal[0] == "or":
        for side in (goal[1], goal[2]):
            direct = _prove(p, side, given, 0)
            if direct is not None and not any(s["do"] in ("suppose", "case") for s in direct):
                return direct
    against = _literals(neg(goal)) or _literals(("not", goal))
    if against:
        clash = p.run(given + against, None)
        if clash is not None:
            return [{"do": "suppose", "text": say(conj([("atom", a) if v else ("not", ("atom", a)) for a, v in against]),
                                                  p.atoms), "opposite": True}, *clash]
    if depth:
        for a in sorted(set().union(*(atoms_of(x.formula) for x in p.premises), set())):
            if (a, True) in given or (a, False) in given:
                continue
            cases = []
            for v in (True, False):
                got = _prove(p, goal, [*given, (a, v)], depth - 1)
                if got is None:
                    got = p.run([*given, (a, v)], None)
                if got is None:
                    break
                cases.append([{"do": "case", "text": p._words((a, v))}, *got])
            if len(cases) == 2:
                return cases[0] + cases[1]
    return None


def explain(premises: list[Statement], indexes: list[int], goal: Formula, atoms: dict[str, str]) -> list[dict]:
    """Steps from ``premises`` to ``goal``; empty if there is no short explanation."""
    steps = _prove(_Proof(premises, indexes, atoms), goal, [], 2) or []
    return steps if len(steps) <= 24 else []
