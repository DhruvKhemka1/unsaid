<p align="center"><img src="unsaid/web/logo.svg" width="96" alt="unsaid logo: a therefore sign whose top dot is hollow, a conclusion missing a premise"></p>

# unsaid

**Find the context a message relies on but doesn't say, and the questions that recover it.**

**[Try it in your browser →](https://dhruvkhemka1.github.io/unsaid/)** Type or speak a message; nothing to install.

My mom once told me, over the phone:

> "I installed it as you said, and texted it to do the legal thing but it doesn't work."

She knew exactly where she'd installed the app, what she'd typed, and what "the legal thing" was. None of that was in the sentence, so I couldn't help. This isn't a failing of hers: everyone talks this way. When you know something well, you forget that the listener doesn't (psychologists call this the *curse of knowledge*). It breaks conversations between family members, between support agents and customers, and especially between people and AI assistants, which can't see your screen and don't remember your other conversations.

`unsaid` reads a message and shows:

1. **what's missing**: the phrases that point at context the speaker never stated,
2. **whether it matters here**: the same sentence can be fine in person and useless over text,
3. **what to ask**: the two or three clarifying questions that recover the most.

```
$ unsaid "I installed it as you said, and texted it to do the legal thing but it doesn't work"

  I [installed] [it] [as you said], and [texted] [it] to do [the legal thing] but [it] [doesn't work]

  Setting: remote   Shared context: medium   Clarity: 32.2/100 (hard to act on)

  What's unsaid:
    • "it" ×3  (unresolved-reference, 1.59)
        missing: what 'it' refers to
    • "as you said"  (back-reference, 1.3)
        missing: which instruction exactly, whether it was followed step by step
    • "the legal thing"  (vague-object, 1.1)
        missing: which exact thing, where it is
    • "installed"  (hidden-details, 1.0)
        missing: where (phone, computer, browser), from which store or site, which version or account
    • "texted"  (hidden-details, 1.0)
        missing: exact words sent, to which app or number, what came back
    • "doesn't work"  (fuzzy, 0.8)
        missing: what was expected, what happened instead, any error message

  Best questions to ask:
    1. When you say 'it', what exactly do you mean?
    2. Which part of what was said did you follow, and was anything different?
    3. Which 'legal thing' exactly? What is it called, and where is it?
```

## Vagueness isn't always a bug

A tool that just says "be more specific!" is annoying and often wrong. "Hand me that one" is perfectly clear when you're pointing. So every gap gets re-weighted by the **setting** and by how much background the listener **shares** with the speaker:

| setting | meaning | what changes |
|---|---|---|
| `remote` | phone call, text, email | every gap counts |
| `in-person` | side by side, can see the screen | pointing words ("it", "this") mostly forgiven |
| `ai` | talking to an AI assistant | back-references ("like you said", "the bug we talked about") weigh most, since the AI has no memory of them |

```
$ unsaid "I installed it as you said, and texted it to do the legal thing but it doesn't work" --setting in-person --shared high

  Clarity: 87.6/100
  Best questions to ask:
    1. Which part of what was said did you follow, and was anything different?

  Probably fine in this setting: "doesn't work", "installed", "texted", "it", "it", "it"
```

Messages that already name their specifics pass cleanly:

```
$ unsaid "I texted 'summarize my lease' to Claude on my iPhone using the Sonnet model."
  Clarity: 100.0/100
  Nothing important seems to be missing for this setting.
```

## Install and use

```bash
pip install git+https://github.com/DhruvKhemka1/unsaid
unsaid "Same as last time, the app is broken again."
unsaid "Fix the bug we talked about yesterday" --setting ai
echo "I paid them already" | unsaid --json
```

### Fill in the gaps

`--ask` asks the top questions one by one and writes the answers back into the message, next to the phrases they explain:

```
$ unsaid "I paid them already" --ask
  ...
  Answer each question (Enter to skip):
    When you say 'them', what exactly do you mean?
    > Ravi, the plumber
    How much did you pay, to whom, and how?
    > $120 by Venmo

  Clarified message (19.2 → 100.0/100):

    I paid [$120 by Venmo] them [Ravi, the plumber] already
```

### Earlier conversation

A message is often clear *given what came before*. Pass the earlier conversation with `--context` (or `--context-file`) and names in it count as already said:

```
$ unsaid "I opened the app and it crashed"
  Clarity: 37.3/100 (hard to act on)      # which app? what is "it"?

$ unsaid "I opened the app and it crashed" --context "Install the Chase app from the App Store"
  Clarity: 100.0/100 (clear)
```

Back-references ("like you showed me") also count for less when the listener can see the earlier conversation.

### Web page

```bash
unsaid serve --open      # http://127.0.0.1:8765
```

The same page is published at [dhruvkhemka1.github.io/unsaid](https://dhruvkhemka1.github.io/unsaid/). There it runs the analyzer's Python code in your browser with [Pyodide](https://pyodide.org), so typed text never leaves your browser (speech goes through the browser's own recognition, and Claude feedback needs the local server). `python scripts/build_site.py` builds that static site into `_site/`, and `.github/workflows/pages.yml` deploys it on every push to `main`.

Locally, it's a page that highlights gaps as you type, lets you switch setting and shared background, takes an earlier conversation, and has a "Fill in the gaps" box for the questions. It runs on your machine with only the Python standard library.

### Talk instead of type

Press **Speak** on the page and say the message the way you'd say it on the phone. Your browser transcribes it as you talk, and the gaps light up live. Turn on Claude to get spoken-language feedback when you stop:

```bash
pip install "unsaid[llm] @ git+https://github.com/DhruvKhemka1/unsaid"
ant auth login            # or: export ANTHROPIC_API_KEY=...
unsaid serve --claude --open
```

When you finish speaking, the transcript goes to Claude, which knows it was spoken and ignores "um", "like", false starts and transcription slips. It replies with:

- **feedback**: a sentence or two on what a listener would need from you,
- **try saying**: your own words with `[placeholders]` where the missing details go, e.g. "I installed **[which app]** on **[which phone]**…",
- the questions it would ask, and why each gap matters.

You can also press **Ask Claude** on typed text. From the terminal, `--spoken` gives the same treatment to a pasted transcript: `unsaid "um so I like did the thing" --claude --spoken`.

Privacy and cost, plainly:

- Speech-to-text is your browser's built-in speech recognition (Chrome, Edge and Safari; not Firefox). These browsers may send the audio to Google, Microsoft or Apple to transcribe it; the unsaid server only ever receives text.
- Claude is **off** unless you start the server with `--claude`. With it on, each Ask Claude or finished recording is one Claude API request, billed to your account.
- The server listens on `127.0.0.1` only and refuses requests that aren't JSON, so other websites can't use it to spend your credits.

From Python:

```python
from unsaid import analyze

report = analyze("I paid them already", setting="remote")
report.clarity          # 19.2
report.verdict          # 'hard to act on'
report.top_questions()  # ["When you say 'them', what exactly do you mean?", 'How much did you pay, to whom, and how?']

q = report.top_questions()
report.clarify({q[0]: "Ravi, the plumber"})  # 'I paid them [Ravi, the plumber] already'

analyze("I opened the app and it crashed", context=["Install the Chase app"]).clarity  # 100.0
```

### Deeper read with Claude (optional)

The rule-based detector is fast, free, offline and transparent, but it only sees surface patterns. For subtler cases you can add a language-model pass:

```bash
pip install "unsaid[llm] @ git+https://github.com/DhruvKhemka1/unsaid"
ant auth login            # or: export ANTHROPIC_API_KEY=...
unsaid "I did what the doctor told me but it's still the same" --claude "my grandmother, 80, not technical"
```

Claude gets the setting and any `--context` too, and answers in a fixed JSON schema (gaps, questions, clarity). It uses `claude-opus-5-5` by default; set `UNSAID_MODEL` or `UNSAID_EFFORT` to change the model or effort level.

## Does it follow? Checking the logic

`unsaid logic` (or the **Predicates / Conclusion** switch under the logo on the web page, set to **Conclusion**) turns a message into plain statements that are each either **true or false**, writes what was said as formulas over them, and checks, exactly, whether each conclusion follows. Nothing that wasn't said is taken for granted: if a conclusion needs it, it's listed as an assumption.

```
$ unsaid logic "I installed it as you said, so it should work. It doesn't work, so you must have told me wrong."

  Statements (each is either true or false):
    A  I installed it as you said
    B  it should work
    C  you must have told me wrong

  What was said:
    A    "I installed it as you said"
    ¬B   "It doesn't work"

  Conclusion 1: "it should work"  (B)
    ✗ Contradicted by what was said.
    • contradicted: ... So the unstated belief behind it, if "I installed it as you said"
      then "it should work", is shown to be false by the other statements.

  Conclusion 2: "you must have told me wrong"  (C)
    ✗ Does not follow.
    Counterexample: A TRUE, B FALSE, C FALSE
      everything said is true there, but the conclusion is false.
    It would follow only if you also assume:
      A → C   (if "I installed it as you said" then "you must have told me wrong")
        or  ¬B → C   (if "It doesn't work" then "you must have told me wrong")
```

For every conclusion you get:

- **a verdict**: *follows*, *does not follow*, *contradicted* (what was said rules it out), or *the statements contradict each other*;
- **a counterexample** when it doesn't follow: a true/false assignment where everything said holds but the conclusion fails;
- **the assumptions it needs**: the smallest sets of unstated beliefs that would make it follow, consistent with what was said, and never just "assume the conclusion";
- **flaws**: named fallacies (affirming the consequent, denying the antecedent), circular reasoning, unsupported claims, contradictions.

**Why it's exact.** With true/false statements, checking every combination (a truth table) is a complete proof method, not a guess. The same check is exported as a **Lean 4** file: each statement is a `Bool`, valid conclusions are theorems proved by case analysis, and counterexamples are `example`s Lean evaluates. If `lean` is on your PATH, unsaid runs it and reports "Verified by Lean 4". Otherwise save the file with `--lean proof.lean`, or paste it into [live.lean-lang.org](https://live.lean-lang.org). The proofs use only Lean's core library, no Mathlib.

**Two ways to get the statements:**

- **Rules (default, free, offline, also on the website)** read explicit reasoning words: *if … then*, *only if*, *unless*, *either … or*, *so*, *therefore*, *because*, *since*, and negations. "It works" and "it doesn't work" become one statement, negated. It handles clearly argued messages, not rambling ones.
- **Claude (`--claude`, or "Ask Claude to extract the logic" in Conclusion mode with `unsaid serve --claude`)** handles real, messy conversations. It also lists everything taken for granted (trust in a source, causal links, what "it" means) as separate assumptions, and points out problems logic can't capture, like ambiguity. Claude only *extracts*; the verdicts always come from the checker.

The honest limits: turning language into logic is the hard, fallible part, so always read the statements and formulas it shows; and propositional logic can't express "all", "some" or time, so "everyone who studies passes" is treated as one statement.

## How it works

`unsaid/detectors.py` has five small, readable detector families:

| category | examples | why it hides context |
|---|---|---|
| `back-reference` | "as you said", "same as last time", "what the doctor told me", "we talked about" | points to a conversation the listener may not remember (or, for an AI, never saw) |
| `unresolved-reference` | "it", "they", "there" | the speaker knows the referent; the sentence doesn't name it |
| `vague-object` | "the app", "the legal thing", "the button", "something" | a category, not a specific thing |
| `hidden-details` | "installed", "texted", "paid", "clicked" (past tense) | reports an action whose *how / where / which* the speaker knows but skipped |
| `fuzzy` | "later", "a few", "doesn't work", "still the same" | a judgement in place of an observation |

A few design choices matter:

- **Only past-tense actions count as hidden details.** "I installed it" reports something the speaker did and knows the details of. "Can you install it?" is a request, where the details are the listener's to choose.
- **Named specifics lower the weight.** Proper names, numbers, quoted text and identifiers (`utils.py`, `#4412`) in the same clause are evidence the speaker *did* say the details. "Dr. Rao" is a name, not the start of a new sentence.
- **Pronouns are only flagged when nothing names their referent.** "I downloaded the Chase app and it crashes" is fine; "I downloaded the app and it crashes" is not. Pronouns that point at nothing ("it's raining", "there is a…") and clause-introducing "that" ("she said that…") are ignored.
- **A named modifier makes a vague noun specific.** "the app" is vague, but "the Chase app" and "the app called Lexi" are not.

`unsaid/analyze.py` then applies the setting and shared-context factors, merges repeats ("it" ×3 matters more than "it" once), ranks the gaps, and turns them into a 0–100 clarity score: `100 · exp(-3 · burden / words)`.

## Evaluation

`data/examples.jsonl` holds everyday messages, each labelled with the context it hides, plus clear controls. Each one belongs to a split:

- **dev** (14): the rules were written and tuned while looking at these.
- **heldout** (20): written *before* the 0.2 rule changes and never tuned on afterwards, even where that would have been easy.

```
$ python scripts/evaluate.py

[dev]  14 messages
  vague messages flagged (clarity < 70): 11/11   recall 1.00
  clear messages passed  (clarity >= 70): 3/3
  precision 1.00   accuracy 1.00

[heldout]  20 messages
  vague messages flagged (clarity < 70): 8/12   recall 0.67
  clear messages passed  (clarity >= 70): 8/8
  precision 1.00   accuracy 0.80
    MISSED    74.1  remote     My phone did the thing again where the screen goes black
    MISSED   100.0  remote     The printer is doing that weird noise again
    MISSED    74.1  remote     I tried what you suggested but now there's a popup
    MISSED   100.0  ai         Can you make the chart look like the other one?
```

On held-out data the detector rarely cries wolf, but it misses vagueness whose words it has no rule for ("that weird noise", "the other one"). Before 0.2 it scored 9/12 and 7/8 on the same held-out set: the new reference rules fixed a false alarm on "the Chase app… it crashes" and cost one catch ("there's a popup" now reads as an ordinary "there is").

**Honest caveat:** all of these messages were written by the project author, so even the held-out split is not independent. Once a held-out example has been looked at while changing rules, it should move to dev and be replaced. Real, consented, anonymized messages are the most valuable contribution right now (see below).

## Roadmap

- [ ] **Bigger, real dataset**: collect real underspecified messages (with consent) from family tech support, customer support and AI prompts, each paired with the context that turned out to be missing
- [x] **Held-out split** in the dataset, reported separately
- [x] **Conversation context**: earlier messages resolve references
- [x] **Local web page** and an interactive "fill in the gaps" mode
- [ ] **Rules vs. Claude**: compare the rule-based detector with the `--claude` pass on data neither was tuned on
- [x] **Speech input** with Claude feedback on the spoken message
- [x] **Logic check**: true/false statements, exact validity, hidden assumptions, Lean 4 export
- [ ] **First-order logic** ("all", "some") with Lean proofs beyond truth tables
- [ ] **Private speech-to-text**: optional local transcription (e.g. Whisper) so audio never leaves the machine
- [ ] **Browser extension**: show the questions before you hit send in a chat or AI prompt box
- [ ] **"Ask me first" mode for AI assistants**: a system prompt or wrapper that makes assistants ask the top clarifying question instead of guessing
- [ ] **Other languages**: start with Hindi and Hinglish, where family tech support is exactly this problem
- [ ] **User studies**: does seeing the questions actually shorten confused conversations?

## Contributing

The easiest high-value contribution is **an example**: a real message (anonymized) that confused someone, and what turned out to be missing. Add a line to `data/examples.jsonl`:

```json
{"message": "...", "setting": "remote", "hidden": ["...", "..."], "source": "short description", "split": "heldout"}
```

Code contributions: new detector patterns, better questions, and false-positive fixes are all welcome. Please add a test in `tests/`. By sending a contribution you agree to section 4 of the [LICENSE](LICENSE): the project owner may use, change and relicense it.

```bash
pip install -e ".[dev]"
pytest
ruff check .
python scripts/evaluate.py
```

## License

Copyright (c) 2026 Dhruv Khemka. All rights reserved. See [LICENSE](LICENSE) for the full terms. In short:

- **You may use it** (install and run it, use the website, use what it produces) for any purpose, as long as you **credit the source** wherever you use it publicly or share the results: *unsaid by Dhruv Khemka - https://github.com/DhruvKhemka1/unsaid*.
- **Everything else needs my written permission first**: copying, modifying, redistributing, hosting it for others, building it into other products, training models on it, or using the name or logo. Ask by [opening an issue](https://github.com/DhruvKhemka1/unsaid/issues).

Versions published before this license was added were released under the MIT License, and copies of those versions stay under MIT.
