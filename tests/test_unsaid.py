import json
import threading
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from unsaid import analyze, detect
from unsaid.cli import ask_loop, highlight, main
from unsaid.server import handle_api

MOM = "I installed it as you said, and texted it to do the legal thing but it doesn't work"
DATA = Path(__file__).parent.parent / "data" / "examples.jsonl"


def categories(msg, **kw):
    return {g.category for g in analyze(msg, **kw).gaps}


def phrases(msg, **kw):
    return {g.phrase.lower() for g in analyze(msg, **kw).gaps}


# --- core behaviour ---------------------------------------------------------

def test_motivating_example_flags_every_kind_of_gap():
    assert categories(MOM) == {
        "unresolved-reference", "back-reference", "vague-object", "hidden-details", "fuzzy"}
    assert {"it", "as you said", "the legal thing", "installed", "texted"} <= phrases(MOM)


def test_repeated_pronoun_is_merged_and_weighted_up():
    its = [g for g in detect(MOM) if g.phrase.lower() == "it"]
    assert len(its) == 1 and its[0].count == 3 and its[0].weight > 1.2
    assert len(its[0].spans) == 3
    assert all(MOM[a:b].lower() == "it" for a, b in its[0].spans)


def test_specific_message_is_clear():
    msg = "Can you send me the PDF of my March 3 lease renewal from the Gmail thread with Mr. Patel?"
    r = analyze(msg)
    assert r.gaps == [] and r.clarity == 100.0 and r.verdict == "clear"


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


# --- false positives fixed in 0.2 -------------------------------------------

@pytest.mark.parametrize("msg", [
    "It's raining so I stayed home.",
    "It seems the train is late.",
    "There is a problem with my order #4412.",
    "She said that the meeting moved to 3pm Tuesday.",
])
def test_pronouns_that_point_at_nothing_are_ignored(msg):
    assert "unresolved-reference" not in categories(msg)


def test_pronoun_with_named_antecedent_is_resolved():
    assert "it" not in phrases("I downloaded the Chase app and it crashes when I open it.")
    assert "it" in phrases("I downloaded the app and it crashes when I open it.")


def test_abbreviation_is_not_a_sentence_start():
    # "Rao's" follows "Dr." but is still a name, so "they" has an antecedent
    assert "they" not in phrases("I called Dr. Rao's office and they moved my appointment to Friday.")


def test_named_modifier_makes_object_specific():
    assert "vague-object" not in categories("Open the Chase app on your phone.")
    assert "vague-object" not in categories("Open the app called Lexi.")
    assert "vague-object" in categories("Open the app on your phone.")


def test_relative_that_is_not_a_pronoun():
    assert "that" not in phrases("The file that I sent is wrong")


# --- conversation context ---------------------------------------------------

def test_context_resolves_pronouns_and_objects():
    msg = "I opened the app and it crashed."
    alone = analyze(msg)
    with_ctx = analyze(msg, context=["Install the Chase app from the App Store."])
    assert {"it", "the app"} <= {g.phrase for g in alone.gaps}
    assert not {"it", "the app"} & {g.phrase for g in with_ctx.gaps}
    assert with_ctx.clarity > alone.clarity


def test_context_softens_back_references():
    msg = "Do it like you showed me"
    assert analyze(msg, context="Step 1: tap Settings.").clarity > analyze(msg).clarity


# --- clarify / ask ----------------------------------------------------------

def test_clarify_inserts_answers_after_phrases():
    r = analyze(MOM)
    q = r.top_questions()
    clarified = r.clarify({q[0]: "the Lexi app", q[2]: "the lease summary"})
    assert "it [the Lexi app]" in clarified
    assert "the legal thing [the lease summary]" in clarified
    assert analyze(clarified).clarity > r.clarity


def test_clarify_ignores_blank_answers():
    r = analyze(MOM)
    assert r.clarify({q: "  " for q in r.top_questions()}) == MOM


def test_ask_loop_collects_answers():
    r = analyze("I paid them already")
    answers = iter(["Ravi, the plumber", "$120 by Venmo"])
    printed = []
    clarified = ask_loop(r, inp=lambda _: next(answers), out=printed.append)
    assert "[Ravi, the plumber]" in clarified and "[$120 by Venmo]" in clarified
    assert "Clarified message" in printed[-1]


# --- CLI ----------------------------------------------------------------------

def test_bad_arguments():
    with pytest.raises(ValueError):
        analyze("hi", setting="telepathy")


def test_cli_json(capsys):
    assert main([MOM, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["clarity"] < 50 and len(out["top_questions"]) == 3
    assert out["verdict"] == "hard to act on"
    assert all("spans" in g for g in out["gaps"])


def test_cli_context_file(tmp_path, capsys):
    f = tmp_path / "ctx.txt"
    f.write_text("Download the Chase app.")
    assert main(["I opened the app and it crashed.", "--context-file", str(f), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "the app" not in {g["phrase"] for g in out["gaps"]}


def test_cli_text_output_has_no_color_when_piped(capsys):
    assert main([MOM]) == 0
    out = capsys.readouterr().out
    assert "\033[" not in out and "[it]" in out and "Best questions" in out


def test_highlight_uses_only_flagged_spans():
    msg = "It's raining and I sent it."
    r = analyze(msg)
    assert highlight(msg, r.gaps).startswith("It's raining")  # expletive "It" not bracketed


# --- web server -----------------------------------------------------------------

def test_handle_api_analyze_and_clarify():
    r = handle_api("/api/analyze", {"message": MOM, "setting": "ai"})
    assert r["setting"] == "ai" and r["gaps"]
    c = handle_api("/api/clarify", {"message": "I paid them already",
                                    "answers": {r2: "Ravi" for r2 in
                                                analyze("I paid them already").top_questions()}})
    assert "[Ravi]" in c["clarified"] and c["after"] > c["before"]
    from unsaid.server import ApiError
    with pytest.raises(ApiError):
        handle_api("/api/nope", {"message": "x"})


def test_http_server_end_to_end():
    from http.server import ThreadingHTTPServer

    from unsaid.server import Handler
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        page = urllib.request.urlopen(base + "/").read().decode()
        assert "<title>unsaid</title>" in page
        logo = urllib.request.urlopen(base + "/favicon.svg")
        assert logo.headers["Content-Type"] == "image/svg+xml"
        req = urllib.request.Request(base + "/api/analyze", data=json.dumps({"message": MOM}).encode(),
                                     headers={"Content-Type": "application/json"})
        out = json.loads(urllib.request.urlopen(req).read())
        assert out["clarity"] < 50
        bad = urllib.request.Request(base + "/api/analyze", data=b'{"message": "x", "setting": "telepathy"}',
                                     headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(bad)
        assert e.value.code == 400
        # a plain form post (what another website could send) is refused
        form = urllib.request.Request(base + "/api/analyze", data=b"message=x")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(form)
        assert e.value.code == 415
        cfg = json.loads(urllib.request.urlopen(base + "/api/config").read())
        assert cfg == {"claude": False, "model": None}
    finally:
        httpd.shutdown()
        httpd.server_close()


# --- Claude pass (with a fake client; no network) --------------------------------

class FakeClient:
    def __init__(self, text, stop_reason="end_turn"):
        self.calls = []
        resp = SimpleNamespace(stop_reason=stop_reason,
                               content=[SimpleNamespace(type="text", text=text)])
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self._resp = resp

    def _create(self, **kw):
        self.calls.append(kw)
        return self._resp


CLAUDE_REPLY = json.dumps({"gaps": [{"phrase": "it", "missing": ["which app"], "why_it_matters": "x"}],
                           "questions": ["Which app?"], "clarity": 40,
                           "feedback": "Say which app.", "suggested_rewrite": "I installed [which app]"})


def test_claude_pass_sends_schema_and_context():
    from unsaid.llm import analyze_with_claude
    fake = FakeClient(CLAUDE_REPLY)
    out = analyze_with_claude(MOM, "my mom", "remote", context="We set up Lexi.", client=fake)
    assert out["questions"] == ["Which app?"]
    kw = fake.calls[0]
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert "We set up Lexi." in kw["messages"][0]["content"]
    assert "my mom" in kw["messages"][0]["content"]
    assert "transcribed" not in kw["messages"][0]["content"]
    assert {"feedback", "suggested_rewrite"} <= set(kw["output_config"]["format"]["schema"]["required"])


def test_spoken_messages_tell_claude_to_ignore_fillers():
    from unsaid.llm import analyze_with_claude
    fake = FakeClient(CLAUDE_REPLY)
    analyze_with_claude("um so I like installed it", spoken=True, client=fake)
    assert "transcribed" in fake.calls[0]["messages"][0]["content"]


def test_claude_endpoint_is_off_unless_enabled():
    from unsaid.server import Api, ApiError
    with pytest.raises(ApiError) as e:
        Api().handle("/api/claude", {"message": MOM})
    assert e.value.status == 403


def test_claude_endpoint_passes_spoken_flag_and_reports_errors():
    from unsaid.server import Api, ApiError
    fake = FakeClient(CLAUDE_REPLY)
    api = Api(claude=True, client=fake)
    out = api.handle("/api/claude", {"message": MOM, "spoken": True, "setting": "ai"})
    assert out["feedback"] == "Say which app."
    assert "transcribed" in fake.calls[0]["messages"][0]["content"]
    assert api.config()["claude"] is True
    with pytest.raises(ApiError) as e:
        api.handle("/api/claude", {"message": "  "})
    assert e.value.status == 400
    with pytest.raises(ApiError) as e:
        Api(claude=True, client=FakeClient("{}", "refusal")).handle("/api/claude", {"message": MOM})
    assert e.value.status == 502


@pytest.mark.parametrize("text,stop", [("{}", "refusal"), ('{"gaps"', "max_tokens"), ("not json", "end_turn")])
def test_claude_pass_errors_are_friendly(text, stop):
    from unsaid.llm import ClaudeError, analyze_with_claude
    with pytest.raises(ClaudeError):
        analyze_with_claude(MOM, client=FakeClient(text, stop))


# --- dataset ----------------------------------------------------------------------

def load_rows():
    return [json.loads(line) for line in DATA.read_text().splitlines() if line.strip()]


def test_dataset_is_well_formed():
    rows = load_rows()
    assert len(rows) >= 30
    for row in rows:
        assert set(row) >= {"message", "setting", "hidden", "source", "split"}
        assert row["split"] in {"dev", "heldout"}
        analyze(row["message"], row["setting"])


def test_dev_split_is_fully_separated():
    # The rules were tuned on the dev split, so it must stay perfect (a regression test).
    # The held-out split is reported by scripts/evaluate.py and deliberately not asserted.
    for row in load_rows():
        if row["split"] == "dev":
            assert (analyze(row["message"], row["setting"]).clarity < 70) == bool(row["hidden"]), row


def test_site_build_has_page_and_browser_engine_files(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_site", Path(__file__).parent.parent / "scripts" / "build_site.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.build(tmp_path / "site")
    page = (out / "index.html").read_text()
    for f in mod.PY_FILES:
        assert (out / "py" / "unsaid" / f).exists()
        assert f'"{f}"' in page  # the page's file list matches the build
    assert (out / "favicon.svg").exists() and (out / ".nojekyll").exists()
    # the page used to live under app/; old links still land on it, with their argument
    assert 'location.replace("../" + location.hash)' in (out / "app" / "index.html").read_text()
    # the page is stamped with a build hash so cached analyzer files can't go stale
    assert 'const BUILD = "dev"' not in page
    import re
    stamp = re.search(r'const BUILD = "([0-9a-f]{12})"', page)
    assert stamp, "build hash missing"
    assert stamp.group(1) in (mod.build(tmp_path / "site2") / "index.html").read_text()  # same files, same stamp
    # the published Python files work on their own, as they must in the browser
    import subprocess
    import sys
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from unsaid.api import Api; "
            "r = Api().handle('/api/logic', {'message': 'All men are mortal. Socrates is a man. So Socrates is mortal.',"
            " 'lean': False}); print(r['checks'][0]['verdict'], len(r['checks'][0]['steps']))")
    run = subprocess.run([sys.executable, "-I", "-c", code, str(out / "py")], capture_output=True, text=True)
    assert run.stdout.split() == ["follows", "2"], run.stderr


def test_browser_engine_modules_import_nothing_unavailable():
    # api.py must not pull in the HTTP server, CLI or Claude SDK (they don't exist in the browser)
    import ast
    src = (Path(__file__).parent.parent / "unsaid" / "api.py").read_text()
    top_level = [n for n in ast.parse(src).body if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert all(getattr(n, "module", "") in ("__future__", "analyze") for n in top_level)
