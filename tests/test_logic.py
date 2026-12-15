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
    atoms = {f"A{i}": str(i) for i in range(201)}
    with pytest.raises(FormulaError):
        check(Argument(atoms, [S("A0")], [S("A1")]))


def test_big_problems_are_solved_by_search():
    # 30 statements in a chain: too many to list every world, so the solver searches instead
    ids = [f"A{i}" for i in range(30)]
    premises = [S(f"{a} -> {b}") for a, b in zip(ids, ids[1:], strict=False)] + [S("A0")]
    r = check(Argument({a: a for a in ids}, premises,
                       [S("A29"), S("~A29")]))
    assert [c.verdict for c in r.checks] == ["follows", "contradicted"]
    assert r.checks[1].counterexample is not None
    r = check(Argument({**{a: a for a in ids}, "B": "B"}, premises[:-1], [S("A29")]))
    assert [c.verdict for c in r.checks] == ["does not follow"] and r.checks[0].counterexample
    assert "bv_decide" in r.lean and "import Std.Tactic.BVDecide" in r.lean


def test_search_agrees_with_listing_every_world():
    import random

    from unsaid.logic import Worlds, evaluate, find_world
    rnd = random.Random(7)

    def formula(depth, ids):
        if depth == 0 or rnd.random() < .3:
            f = ("atom", rnd.choice(ids))
            return ("not", f) if rnd.random() < .3 else f
        return (rnd.choice(["and", "or", "imp", "iff"]), formula(depth - 1, ids), formula(depth - 1, ids))

    for _ in range(500):
        ids = list("ABCDEFG")[:rnd.randint(1, 7)]
        fs = [formula(3, ids) for _ in range(rnd.randint(1, 4))]
        world = find_world(fs, ids)
        assert (world is not None) == bool(Worlds(ids).models(fs))
        assert world is None or all(evaluate(f, world) for f in fs)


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
    monkeypatch.setattr(shutil, "which", lambda *_, **__: None)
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


@pytest.mark.parametrize("text,expected", [
    ("if 2<3, so 3>2", ["follows"]),
    ("2 < 3, so 3 > 2", ["follows"]),
    ("if two is less than three, then three is greater than 2", ["follows"]),
    ("x is at least 5, so x isn't less than 5", ["follows"]),
    ("x = y, so y = x", ["follows"]),
    ("2 = 3, so 3 = 2", ["premises contradict"]),   # "2 = 3" is false by arithmetic
    ("if 2 < 3 then 4 > 5", ["contradicted"]),      # "4 > 5" is false by arithmetic
    ("2 < 3, so 4 > 5", ["contradicted"]),
])
def test_equivalent_comparisons_share_one_statement(text, expected):
    assert verdicts(text) == expected


def test_comparisons_are_shown_in_one_standard_form():
    assert list(extract("three is greater than two, so 2 < 3").atoms.values()) == ["2 < 3"]
    assert list(extract("x >= 5, so x != 4").atoms.values()) == ["x < 5", "4 = x"]


def test_ordinary_more_than_sentences_are_not_comparisons():
    arg = extract("I like her more than him, so I am happy")
    assert "I like her more than him" in arg.atoms.values()


def test_a_lone_if_then_asks_whether_then_follows():
    r = check(extract("If it rains, the street is wet."))
    assert [c.verdict for c in r.checks] == ["does not follow"]


def test_lean_is_found_in_elan_bin_without_path(monkeypatch):
    import os

    from unsaid.logic import run_lean
    if not os.path.exists(os.path.expanduser("~/.elan/bin/lean")):
        pytest.skip("Lean is not installed with elan")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert run_lean("example : 1 + 1 = 2 := by decide")["ok"] is True


@pytest.mark.parametrize("text,expected", [
    ("if tomato is tastier than potato and potato is tastier than olives then tomato is tastier than olives",
     ["follows"]),
    ("Tomato is tastier than potato. Potato is tastier than olives. So olives are tastier than tomato.",
     ["contradicted"]),
    ("a < b and b < c, so a < c", ["follows"]),
    ("a < b, so b < a", ["contradicted"]),
    ("tomato is bigger than potato, so potato is bigger than tomato", ["contradicted"]),
    ("potato is less tasty than tomato, so tomato is more tasty than potato", ["follows"]),
    ("2 < 3, so 5 > 4", ["follows"]),
    ("Tomato is tastier than potato. So tomato is tastier than olives.", ["does not follow"]),
])
def test_comparatives_chain_by_their_meaning(text, expected):
    assert verdicts(text) == expected


def test_built_in_rules_are_visible_and_never_bridges():
    r = check(extract("tomato is tastier than potato and potato is tastier than olives, "
                      "so tomato is tastier than olives"))
    built_in = [p for p in r.argument.premises if p.kind == "background"]
    assert len(built_in) == 1 and '"tastier"' in built_in[0].text
    assert "BUILT IN:" in r.lean
    r = check(extract("Tomato is tastier than potato. So tomato is tastier than olives."))
    assert not any(p.kind == "background" for p in r.argument.premises)  # nothing to tie together



# --- "all", "every", "no" and named individuals -------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("All men are mortal. Socrates is a man. So Socrates is mortal.", ["follows"]),
    ("All men are mortal. Socrates is a man. So Socrates is not mortal.", ["contradicted"]),
    ("All men are mortal. Socrates is mortal. So Socrates is a man.", ["does not follow"]),
    ("All men are mortal. All Greeks are men. Therefore all Greeks are mortal.", ["follows"]),
    ("No managers work remotely. Dana is a manager. So Dana doesn't work remotely.", ["follows"]),
    ("Every student who studies passes the exam. Omar is a student. Omar studies. So Omar passes the exam.",
     ["follows"]),
    ("Every student who studies passes the exam. Omar studies. So Omar passes the exam.", ["does not follow"]),
    ("If someone is a pilot, then they can fly. Priya is a pilot. So Priya can fly.", ["follows"]),
    ("Everyone who exercises sleeps well. Leo exercises. So Leo sleeps well.", ["follows"]),
    ("People either walk to work or cycle to work. Mina does not walk to work. So Mina cycles to work.",
     ["follows"]),
    ("A tool is either sharp or blunt. All knives are tools. The Gerber is a knife. Therefore, "
     "the Gerber is sharp or blunt.", ["follows"]),
])
def test_rules_with_all_every_and_no_apply_to_named_people(text, expected):
    assert verdicts(text) == expected


def test_extra_detail_still_counts():
    text = ("If a senator is convicted of bribery, they lose their seat. Ana Ruiz was a senator in the state "
            "assembly from 2010 to 2014. Ana Ruiz was convicted of bribery in 2013. So Ana Ruiz lost her seat.")
    assert verdicts(text) == ["follows"]


def test_a_person_who_says_the_same_as_the_plain_verb():
    text = "All people who cook are patient. Sam is a person who cooks. So Sam is a person who is patient."
    assert verdicts(text) == ["follows"]


def test_not_x_and_y_means_not_both():
    assert verdicts("Kai is not a person who sings and a person who dances. So Kai does not sing.") == \
        ["does not follow"]


def test_initials_and_titles_do_not_end_sentences():
    arg = extract("Mr. J. Smith is a doctor. Dr. Smith works at St. Mary's. So Mr. J. Smith is a doctor.")
    assert [s.text for s in arg.conclusions] == ["Mr. J. Smith is a doctor"]


def test_real_prose_gets_no_false_confident_verdicts():
    """Arguments from The Federalist Papers (public domain) always leave something unsaid."""
    from pathlib import Path
    rows = [json.loads(line) for line in
            (Path(__file__).parent.parent / "data" / "federalist_arguments.jsonl").read_text().splitlines()]
    assert len(rows) == 20
    for row in rows:
        r = check(extract(row["text"]))
        assert all(c.verdict not in ("follows", "contradicted") for c in r.checks), row["text"]


# --- the reader -----------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    # some, not all, only, unless, there is
    ("Some cooks are poets. All poets are dreamers. So some cooks are dreamers.", ["follows"]),
    ("Some cooks are poets. Lena is a cook. So Lena is a poet.", ["does not follow"]),
    ("Not all roses are red. So some roses are not red.", ["follows"]),
    ("Only members can enter. Jo can enter. So Jo is a member.", ["follows"]),
    ("Only members can enter. Jo is a member. So Jo can enter.", ["does not follow"]),
    ("You can't vote unless you are 18. Mia is not 18. So Mia can't vote.", ["follows"]),
    ("There are no honest thieves. Max is an honest thief. So Max is rich.", ["premises contradict"]),
    ("There is no smoke without fire. There is smoke. So there is fire.", ["follows"]),
    # general statements without "all"
    ("Dogs bark. Rex is a dog. So Rex barks.", ["follows"]),
    ("A spider is not an insect. Boris is a spider. So Boris is not an insect.", ["follows"]),
    # verbs it has never heard of
    ("All blickets florp. Tom is a blicket. So Tom florps.", ["follows"]),
    ("Every wug zimbles. The Baxter is a wug. So the Baxter zimbles.", ["follows"]),
    ("No cats florp. Tom is a cat. So Tom doesn't florp.", ["follows"]),
    # descriptions come apart: "shipped from Peru", "working at the zoo"
    ("All parcels shipped from Peru are late. This box is a parcel. This box is shipped from Peru. "
     "So this box is late.", ["follows"]),
    ("Everyone working at the zoo loves animals. Kim is a nurse working at the zoo. So Kim loves animals.",
     ["follows"]),
    ("All teachers are patient. Ines is a retired teacher. So Ines is patient.", ["follows"]),
    ("All guns are dangerous. That thing is a toy gun. So that thing is dangerous.", ["does not follow"]),
    # or, either, neither, both
    ("Either the key is in my bag or it's in the car. It's not in my bag. So it's in the car.", ["follows"]),
    ("Neither Ana nor Ben came. So Cal came.", ["does not follow"]),
    ("Everyone is either a singer or a dancer. Kai is not a singer. So Kai is a dancer.", ["follows"]),
    # everyday wording
    ("Whenever it snows, school is cancelled. School isn't cancelled today, so it isn't snowing.", ["follows"]),
    ("The app crashes when it rains. It is raining. So the app crashes.", ["follows"]),
    ("If the server is down, the site is offline. The site is online. So the server isn't down.", ["follows"]),
    ("If Ana goes to the party, Ben goes. Ben isn't going. So Ana isn't going.", ["follows"]),
    ("It rained so the street is wet", ["does not follow"]),
    ("x > 5. So x > 3.", ["follows"]),
    ("x > 5. So x < 4.", ["contradicted"]),
    ("All cats are animals. Tom is a cat. Is Tom an animal?", ["follows"]),
])
def test_reading_everyday_arguments(text, expected):
    assert verdicts(text) == expected


def flaws(text):
    r = check(extract(text))
    return {f["type"] for c in r.checks for f in c.flaws} | {f["type"] for f in r.argument.informal_flaws}


@pytest.mark.parametrize("text,flaw", [
    ("All dogs are animals. All cats are animals. So all cats are dogs.", "shared trait"),
    ("All dogs are animals. So all animals are dogs.", "reversing the rule"),
    ("Some cooks are poets. Lena is a cook. So Lena is a poet.", "some isn't all"),
    ("It is a cat or it is a dog. It is a cat. So it is not a dog.", "affirming a disjunct"),
    ("Rex is a dog. Rex bites. So all dogs bite.", "hasty generalization"),
    ("My friend said so, so the restaurant is closed.", "appeal to authority"),
    ("Everyone is buying this phone, so it must be good.", "appeal to popularity"),
    ("We've already spent two years on this, so we should finish it.", "sunk cost"),
    ("Sales fell after the redesign, so the redesign caused it.", "after, so because"),
    ("The bridge is old, so we should close it.", "is to ought"),
])
def test_named_slips(text, flaw):
    assert flaw in flaws(text)


def needs(text):
    return [[s.text for s in g] for g in check(extract(text)).checks[0].assumption_sets]


def test_missing_assumptions_are_plain_sentences():
    assert needs("Every student who studies passes. Omar studies. So Omar passes.") == [["Omar is a student"]]
    assert needs("Everyone here is a singer. So Kai is a singer.") == [["Kai is here"]]
    assert needs("Sam is a politician. So Sam is a liar.") == [["anything that is a politician is a liar"]]
    assert needs("The street is wet. So it rained.") == [["if the street is wet, then it rained"]]
    assert needs("I'm having tea or coffee. I'm having tea. So I'm not having coffee.") == \
        [["the two options can't both be true"]]


def test_proofs_in_words():
    c = check(extract("All men are mortal. Socrates is a man. So Socrates is mortal.")).checks[0]
    assert [(s["do"], s["text"]) for s in c.steps] == [("given", "Socrates is a man"), ("so", "Socrates is mortal")]
    assert c.steps[1]["because"] == ["Socrates is a man"] and c.steps[1]["rule"] == "All men are mortal"
    cases = Argument({"A": "a", "B": "b", "C": "c"}, [S("A | B"), S("A -> C"), S("B -> C")], [S("C")])
    steps = check(cases).checks[0].steps
    assert steps and steps[0]["do"] in ("suppose", "case")


def test_proofs_use_only_what_they_need():
    c = check(extract("All men are mortal. Socrates is a man. Plato is a poet. It is raining. "
                      "So Socrates is mortal.")).checks[0]
    assert len(c.relies_on) == 2 and "raining" not in c.lean


def test_steps_always_end_at_the_conclusion_and_proofs_are_sound():
    """Every step follows from the premises and whatever is being supposed at that point."""
    import random

    from unsaid.logic import entails
    rnd = random.Random(3)

    def formula(d):
        if d == 0 or rnd.random() < .35:
            f = ("atom", rnd.choice("ABCDE"))
            return ("not", f) if rnd.random() < .35 else f
        return (rnd.choice(["and", "or", "imp", "imp"]), formula(d - 1), formula(d - 1))
    explained = 0
    for _ in range(400):
        arg = Argument({a: a for a in "ABCDE"}, [Statement(formula(2), "p") for _ in range(4)],
                       [Statement(formula(1), "g", "conclusion")])
        c = check(arg).checks[0]
        if c.verdict != "follows" or not c.steps:
            continue
        explained += 1
        if any(s["do"] in ("suppose", "case") for s in c.steps):
            continue
        fs = [p.formula for p in arg.premises]
        for s in c.steps:
            f = ("atom", s["atom"])
            assert entails(fs, f if s["value"] else ("not", f), list("ABCDE"))
    assert explained > 30


@pytest.mark.skipif(shutil.which("lean") is None, reason="Lean 4 is not installed")
def test_lean_accepts_every_kind_of_result():
    ids = [f"A{i}" for i in range(30)]
    big = Argument({a: a for a in ids}, [S(f"{a} -> {b}") for a, b in zip(ids, ids[1:], strict=False)] + [S("A0")],
                   [S("A29"), S("~A29")])
    args = [extract(t) for t in ("Not all roses are red. So some roses are not red.", "2 < 3, so 4 > 5",
                                 "It works. It doesn't work. So it is magic.",
                                 "Every student who studies passes. Omar studies. So Omar passes.")]
    for arg in [big, *args]:
        result = run_lean(check(arg).lean)
        assert result["ok"], result["output"]


def test_api_rechecks_an_edited_reading():
    from unsaid.api import Api, ApiError
    api = Api()
    r = api.handle("/api/logic", {"message": "The street is wet. So it rained.", "lean": False})
    arg = {"atoms": r["atoms"], "premises": r["premises"], "conclusions": [r["checks"][0]["conclusion"]]}
    granted = dict(arg, premises=arg["premises"] + [dict(r["checks"][0]["assumption_sets"][0][0], kind="assumed")])
    out = api.handle("/api/logic", {"argument": granted, "lean": False})
    assert out["checks"][0]["verdict"] == "follows"
    for bad in ("A ->", "Z", "<script>"):
        with pytest.raises(ApiError) as e:
            api.handle("/api/logic", {"argument": dict(arg, premises=[{"formula": bad, "text": "x"}]), "lean": False})
        assert e.value.status == 422
    # nothing marked as the conclusion: the person picks one
    r = api.handle("/api/logic", {"message": "The lights are on. Someone is home.", "lean": False})
    assert r["checks"] == []
    r = api.handle("/api/logic", {"message": "The lights are on. Someone is home.", "conclude": 1, "lean": False})
    assert r["checks"][0]["conclusion"]["text"] == "Someone is home"
