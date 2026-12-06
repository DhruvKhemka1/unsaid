# unsaid

**Find the context a message relies on but doesn't say, and the questions that recover it.**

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

  Setting: remote   Shared context: medium   Clarity: 32.2/100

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
pip install git+https://github.com/<your-username>/unsaid
unsaid "Same as last time, the app is broken again."
unsaid "Fix the bug we talked about yesterday" --setting ai
echo "I paid them already" | unsaid --json
```

From Python:

```python
from unsaid import analyze

report = analyze("I paid them already", setting="remote")
report.clarity          # 19.2
report.top_questions()  # ['When you say \'them\', what exactly do you mean?', 'How much did you pay, to whom, and how?']
```

### Deeper read with Claude (optional)

The rule-based detector is fast, free, offline and transparent, but it only sees surface patterns. For subtler cases you can add a language-model pass:

```bash
pip install "unsaid[llm] @ git+https://github.com/<your-username>/unsaid"
export ANTHROPIC_API_KEY=...
unsaid "I did what the doctor told me but it's still the same" --claude "my grandmother, 80, not technical"
```

## How it works

`unsaid/detectors.py` has five small, readable detector families:

| category | examples | why it hides context |
|---|---|---|
| `back-reference` | "as you said", "same as last time", "what the doctor told me", "we talked about" | points to a conversation the listener may not remember (or, for an AI, never saw) |
| `unresolved-reference` | "it", "they", "there" | the speaker knows the referent; the sentence doesn't name it |
| `vague-object` | "the app", "the legal thing", "the button", "something" | a category, not a specific thing |
| `hidden-details` | "installed", "texted", "paid", "clicked" (past tense) | reports an action whose *how / where / which* the speaker knows but skipped |
| `fuzzy` | "later", "a few", "doesn't work", "still the same" | a judgement in place of an observation |

Two design choices matter:

- **Only past-tense actions count as hidden details.** "I installed it" reports something the speaker did and knows the details of. "Can you install it?" is a request, where the details are the listener's to choose.
- **Named specifics lower the weight.** Proper names, numbers and quoted text in the same clause are evidence the speaker *did* say the details.

`unsaid/analyze.py` then applies the setting and shared-context factors, merges repeats ("it" ×3 matters more than "it" once), ranks the gaps, and turns them into a 0–100 clarity score: `100 · exp(-3 · burden / words)`.

## Evaluation

`data/examples.jsonl` is a small seed dataset of everyday messages, each labelled with the context it hides, plus clear controls.

```
$ python scripts/evaluate.py
vague messages flagged (clarity < 70): 11/11
clear messages passed  (clarity >= 70): 3/3
```

**Honest caveat:** this dataset is tiny (14 messages), and the patterns were tuned while looking at it, so it's a sanity check, not a held-out benchmark. Growing it with real, consented, anonymized messages is the most valuable contribution right now (see below).

## Roadmap

- [ ] **Bigger, real dataset**: collect real underspecified messages (with consent) from family tech support, customer support and AI prompts, each paired with the context that turned out to be missing
- [ ] **Held-out evaluation**: compare the rule-based detector with LLM-based detection on data neither was tuned on
- [ ] **Browser extension**: show the questions before you hit send in a chat or AI prompt box
- [ ] **"Ask me first" mode for AI assistants**: a system prompt or wrapper that makes assistants ask the top clarifying question instead of guessing
- [ ] **Other languages**: start with Hindi and Hinglish, where family tech support is exactly this problem
- [ ] **User studies**: does seeing the questions actually shorten confused conversations?

## Contributing

The easiest high-value contribution is **an example**: a real message (anonymized) that confused someone, and what turned out to be missing. Add a line to `data/examples.jsonl`:

```json
{"message": "...", "setting": "remote", "hidden": ["...", "..."], "source": "short description"}
```

Code contributions: new detector patterns, better questions, and false-positive fixes are all welcome. Please add a test in `tests/`.

```bash
pip install -e ".[dev]"
pytest
python scripts/evaluate.py
```

## License

MIT
