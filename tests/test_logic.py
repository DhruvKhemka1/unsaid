import json
import shutil
from types import SimpleNamespace

import pytest

from unsaid.argument import extract
from unsaid.logic import (
    Argument,
    FormulaError,
    Statement,
    Worlds,
    check,
    evaluate,
    parse,
    run_lean,
    show,
)


def S(formula, text="", kind="stated"):
    return Statement(parse(formula), text or formula, kind)


def verdicts(text):
    return [c.verdict for c in check(extract(text)).checks]


# --- formulas -------------------------------------------------------------------

@pytest.mark.parametrize("src,shown", [
    ("A & ~B -> C", "A ∧ ¬B → C"),
    ("(A -> B) -> C", "(A → B) → C"),
    ("A -> B -> C", "A → B → C"),
    ("~(A | B) <-> C", "¬(A ∨ B) ↔ C"),
    ("A ∧ (B ∨ C)", "A ∧ (B ∨ C)"),
])
def test_parse_and_show_round_trip(src, shown):
    assert show(parse(src)) == shown
    assert show(parse(shown)) == shown


@pytest.mark.parametrize("bad", ["", "A &", "(A", "a -> b", "A B"])
def test_bad_formulas_are_rejected(bad):
    with pytest.raises(FormulaError):
        parse(bad)


def test_truth_table_semantics():
    f = parse("A -> B")
    assert [evaluate(f, {"A": a, "B": b}) for a, b in
            [(True, True), (True, False), (False, True), (False, False)]] == [True, False, True, True]
    assert len(Worlds(["A", "B", "C"]).all) == 8


# --- checking -------------------------------------------------------------------

def test_modus_ponens_and_tollens_follow():
    mp = Argument({"A": "a", "B": "b"}, [S("A -> B"), S("A")], [S("B")])
    mt = Argument({"A": "a", "B": "b"}, [S("A -> B"), S("~B")], [S("~A")])
    for arg in (mp, mt):
        c = check(arg).checks[0]
        assert c.verdict == "follows" and c.counterexample is None and c.relies_on == [0, 1]


def test_affirming_the_consequent_is_named_with_a_counterexample():
    arg = Argument({"A": "it rains", "B": "street wet"}, [S("A -> B"), S("B")], [S("A")])
    c = check(arg).checks[0]
    assert c.verdict == "does not follow"
    assert c.counterexample == {"A": False, "B": True}
    assert "affirming the consequent" in {f["type"] for f in c.flaws}
    assert [[show(s.formula) for s in g] for g in c.assumption_sets] == [["B → A"]]


def test_denying_the_antecedent_is_named():
    arg = Argument({"A": "study", "B": "pass"}, [S("A -> B"), S("~A")], [S("~B")])
    assert "denying the antecedent" in {f["type"] for f in check(arg).checks[0].flaws}


def test_contradictory_premises_are_reported():
    arg = Argument({"A": "a", "B": "b"}, [S("A"), S("~A")], [S("B")])
    r = check(arg)
    assert r.checks[0].verdict == "premises contradict"
    assert "contradiction" in {f["type"] for f in r.flaws}


def test_contradicted_conclusion_names_the_refuted_belief():
    arg = Argument({"A": "I installed it as you said", "B": "it works"},
                   [S("A", "I installed it as you said"), S("~B", "it doesn't work")], [S("B", "it should work")])
    c = check(arg).checks[0]
    assert c.verdict == "contradicted"
    assert "I installed it as you said" in c.flaws[0]["message"]


def test_circular_and_unsupported():
    circ = check(Argument({"A": "a"}, [S("A")], [S("A")])).checks[0]
    assert circ.verdict == "follows" and "circular" in {f["type"] for f in circ.flaws}
    bare = check(Argument({"A": "a"}, [], [S("A")])).checks[0]
    assert "unsupported" in {f["type"] for f in bare.flaws}


def test_assumptions_never_just_assume_the_conclusion():
    arg = Argument({"A": "a", "B": "b"}, [S("A")], [S("B")])
    for group in check(arg).checks[0].assumption_sets:
        assert all(show(s.formula) != "B" for s in group)


def test_context_assumptions_are_preferred_and_labelled():
    arg = Argument({"A": "Priya said so", "B": "meeting at 3pm", "C": "Priya is reliable"},
                   [S("A")], [S("B")],
                   candidates=[Statement(parse("A & C -> B"), "if a reliable Priya says so, it's true", "assumed", "context"),
                               Statement(parse("C"), "Priya is reliable", "assumed", "context")])
    sets = check(arg).checks[0].assumption_sets
    assert [sorted(show(s.formula) for s in g) for g in sets][0] == ["A ∧ C → B", "C"]
    assert all(s.origin == "context" for s in sets[0])


def test_valid_conclusions_chain_into_later_ones():
    arg = Argument({"A": "a", "B": "b", "C": "c"}, [S("A"), S("A -> B"), S("B -> C")], [S("B"), S("C")])
    assert [c.verdict for c in check(arg).checks] == ["follows", "follows"]


def test_undefined_atoms_and_too_many_atoms_are_errors():
    with pytest.raises(FormulaError):
        check(Argument({"A": "a"}, [S("A -> Z")], [S("A")]))
    atoms = {chr(65 + i): str(i) for i in range(17)}
    with pytest.raises(FormulaError):
        check(Argument(atoms, [S("A")], [S("B")]))


# --- extraction -------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("If the app is installed, it works. It doesn't work, so the app isn't installed.", ["follows"]),
    ("If it rains, the street is wet. The street is wet, so it rained.", ["does not follow"]),
    ("Either the router is off or the cable is loose. The router is not off. So the cable is loose.", ["follows"]),
    ("I installed it as you said, so it should work. It doesn't work, so you must have told me wrong.",
     ["contradicted", "does not follow"]),
    ("The meeting is at 3pm because Priya said so.", ["does not follow"]),
    ("Since the light is red, we stop.", ["does not follow"]),
    ("You'll fail unless you study. You won't study. Therefore you'll fail.", ["follows"]),
])
def test_extract_and_check(text, expected):
    assert verdicts(text) == expected


def test_negations_share_one_atom():
    arg = extract("It works. It doesn't work.")
    assert len(arg.atoms) == 1
    assert check(arg).flaws[0]["type"] == "contradiction"


def test_stemming_matches_tenses():
    arg = extract("If it rains, the street is wet. So it rained.")
    assert len(arg.atoms) == 2


def test_no_conclusion_is_reported():
    r = check(extract("I installed it as you said, and texted it to do the legal thing but it doesn't work"))
    assert r.checks == [] and r.flaws[0]["type"] == "no-conclusion"


def test_intensifier_so_is_not_a_conclusion():
    assert extract("It's so slow today.").conclusions == []


# --- Lean export --------------------------------------------------------------------

def test_lean_theorem_for_a_valid_argument():
    r = check(extract("If the app is installed, it works. It doesn't work, so the app isn't installed."))
    lean = r.lean
    assert "theorem c_the_app_isn_t_installed (A B : Bool)" in lean
    assert "(h1 : ((!A) || B) = true)" in lean and "(h2 : (!B) = true)" in lean
    assert "revert h1 h2; cases A <;> cases B <;> decide" in lean


def test_lean_counterexample_and_assumption_for_an_invalid_argument():
    lean = check(extract("If it rains, the street is wet. The street is wet, so it rained.")).lean
    assert "example : ((((!false) || true)) && true) = true ∧ false = false := by decide" in lean.replace(
        "(((!false) || true) && true)", "((((!false) || true)) && true)")
    assert "ASSUMED" in lean and "_if_assumed" in lean


def test_lean_theorem_names_are_unique():
    lean = check(extract("A is on, so B is on. A is on, so B is on.")).lean
    names = [line.split()[1] for line in lean.splitlines() if line.startswith("theorem ")]
    assert len(names) == len(set(names))


@pytest.mark.skipif(shutil.which("lean") is None, reason="Lean 4 is not installed")
def test_lean_accepts_generated_proofs():
    for text in ["If the app is installed, it works. It doesn't work, so the app isn't installed.",
                 "If it rains, the street is wet. The street is wet, so it rained.",
                 "I installed it as you said, so it should work. It doesn't work, so you must have told me wrong."]:
        result = run_lean(check(extract(text)).lean)
        assert result["ok"], result["output"]


def test_run_lean_returns_none_without_lean(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert run_lean("theorem t : True := trivial") is None


# --- Claude extraction (fake client) --------------------------------------------------

CLAUDE_LOGIC = {
    "atoms": [{"id": "A", "text": "Mom installed the Lexi app as told"},
              {"id": "B", "text": "the Lexi app works"},
              {"id": "C", "text": "the instructions were correct"}],
    "premises": [{"formula": "A", "text": "I installed it as you said"},
                 {"formula": "~B", "text": "it doesn't work"}],
    "assumptions": [{"formula": "A & C -> B", "text": "following correct instructions makes it work",
                     "why": "links installing to working"},
                    {"formula": "C", "text": "the instructions were correct", "why": "taken for granted"}],
    "conclusions": [{"formula": "~C", "text": "you told me wrong"}],
    "informal_flaws": [{"quote": "the legal thing", "problem": "unclear what task this is"}],
}


class FakeClient:
    def __init__(self, payload, stop_reason="end_turn"):
        self.calls = []
        self._resp = SimpleNamespace(stop_reason=stop_reason,
                                     content=[SimpleNamespace(type="text", text=json.dumps(payload))])
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        return self._resp


def test_claude_extraction_is_checked_by_the_engine():
    from unsaid.llm import extract_argument_with_claude
    fake = FakeClient(CLAUDE_LOGIC)
    arg = extract_argument_with_claude("I installed it as you said but it doesn't work, so you told me wrong",
                                       client=fake)
    assert fake.calls[0]["output_config"]["format"]["schema"]["required"][0] == "atoms"
    r = check(arg).to_dict()
    c = r["checks"][0]
    # ~C follows only with the context assumption "A & C -> B" (then ~B, A force ~C)
    assert c["verdict"] == "does not follow"
    assert [s["formula"] for s in c["assumption_sets"][0]] == ["A ∧ C → B"]
    assert r["informal_flaws"][0]["quote"] == "the legal thing"
    assert {x["formula"] for x in r["candidates"]} == {"A ∧ C → B", "C"}


def test_claude_extraction_with_bad_formulas_is_a_friendly_error():
    from unsaid.llm import ClaudeError, extract_argument_with_claude
    bad = dict(CLAUDE_LOGIC, premises=[{"formula": "A &", "text": "x"}])
    with pytest.raises(ClaudeError):
        extract_argument_with_claude("x", client=FakeClient(bad))


# --- API and CLI --------------------------------------------------------------------

def test_api_logic_rules_and_claude_gate():
    from unsaid.api import Api, ApiError
    r = Api().handle("/api/logic", {"message": "If it rains, the street is wet. The street is wet, so it rained."})
    assert r["checks"][0]["verdict"] == "does not follow" and r["source"] == "rules"
    with pytest.raises(ApiError) as e:
        Api().handle("/api/logic", {"message": "x", "claude": True})
    assert e.value.status == 403
    out = Api(claude=True, client=FakeClient(CLAUDE_LOGIC)).handle("/api/logic", {"message": "x", "claude": True})
    assert out["source"] == "claude"


def test_cli_logic(capsys, tmp_path):
    from unsaid.cli import main
    lean_file = tmp_path / "proof.lean"
    assert main(["logic", "If it rains, the street is wet. The street is wet, so it rained.",
                 "--lean", str(lean_file)]) == 0
    out = capsys.readouterr().out
    assert "Does not follow" in out and "affirming the consequent" in out and "B → A" in out
    assert lean_file.read_text().startswith("-- Generated by unsaid")
    assert main(["logic", "It rains, so it pours.", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["checks"][0]["verdict"] == "does not follow"
