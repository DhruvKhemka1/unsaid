import json

import pytest

from unsaid import analyze, detect
from unsaid.cli import main

MOM = "I installed it as you said, and texted it to do the legal thing but it doesn't work"


def categories(msg, **kw):
    return {g.category for g in analyze(msg, **kw).gaps}


def phrases(msg, **kw):
    return {g.phrase.lower() for g in analyze(msg, **kw).gaps}


def test_motivating_example_flags_every_kind_of_gap():
    assert categories(MOM) == {
        "unresolved-reference", "back-reference", "vague-object", "hidden-details", "fuzzy"}
    assert {"it", "as you said", "the legal thing", "installed", "texted"} <= phrases(MOM)


def test_repeated_pronoun_is_merged_and_weighted_up():
    its = [g for g in detect(MOM) if g.phrase.lower() == "it"]
    assert len(its) == 1 and its[0].count == 3 and its[0].weight > 1.2


def test_specific_message_is_clear():
    msg = "Can you send me the PDF of my March 3 lease renewal from the Gmail thread with Mr. Patel?"
    r = analyze(msg)
    assert r.gaps == [] and r.clarity == 100.0


def test_requests_are_not_treated_as_reports():
    # "can you install" asks the listener to choose; nothing hidden by the speaker
    assert "hidden-details" not in categories("Can you install the update tonight?")


def test_named_specifics_reduce_hidden_details():
    vague = analyze("I texted it.").gaps
    specific = analyze("I texted 'summarize my lease' to Claude on my iPhone using the Sonnet model.")
    texted_vague = next(g for g in vague if g.phrase == "texted")
    assert all(g.phrase != "texted" for g in specific.gaps)  # dropped to "probably fine"
    assert texted_vague.score > 0.5


def test_in_person_setting_forgives_pointing_words():
    remote, near = analyze(MOM), analyze(MOM, setting="in-person", shared="high")
    assert near.clarity > remote.clarity
    assert "it" in {g.phrase.lower() for g in near.fine}


def test_ai_setting_ranks_back_references_first():
    r = analyze("I installed it as you said and asked it about the lease", setting="ai")
    assert r.gaps[0].category == "back-reference"


@pytest.mark.parametrize("msg,expected", [
    ("Same as last time, the app is broken again.", {"back-reference", "vague-object", "fuzzy"}),
    ("I'll do it later.", {"fuzzy", "unresolved-reference"}),
    ("I paid them already", {"hidden-details", "unresolved-reference"}),
    ("I clicked the button and something happened", {"hidden-details", "vague-object"}),
])
def test_patterns(msg, expected):
    assert expected <= categories(msg)


def test_bad_arguments():
    with pytest.raises(ValueError):
        analyze("hi", setting="telepathy")


def test_cli_json(capsys):
    assert main([MOM, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["clarity"] < 50 and len(out["top_questions"]) == 3


def test_seed_dataset_runs():
    from pathlib import Path
    rows = [json.loads(l) for l in Path(__file__).parent.parent.joinpath(
        "data", "examples.jsonl").read_text().splitlines() if l.strip()]
    assert len(rows) >= 10
    for row in rows:
        analyze(row["message"], row.get("setting", "remote"))
