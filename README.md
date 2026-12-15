<p align="center"><img src="unsaid/web/logo.svg" width="96" alt="unsaid logo: a therefore sign whose top dot is hollow, a conclusion missing a premise"></p>

# unsaid

**Does your conclusion actually follow?**

**[Try it in your browser](https://dhruvkhemka1.github.io/unsaid/)**, typed or spoken, nothing to install.

Write an argument the way you'd say it. unsaid tells you whether the conclusion follows, shows the steps if it does and a counterexample if it doesn't, and names the thing you assumed but never said.

```
$ unsaid logic "Every student who studies passes the exam. Omar studies. So Omar passes the exam."

  What was said:
    A ∧ B → C   "Every student who studies passes the exam"  (applied to Omar)
    B           "Omar studies"

  So: "Omar passes the exam"  (C)
    ✗ Does not follow.
    Everything said could be true, and the conclusion still false:
      FALSE  Omar is a student
      TRUE  Omar studies
      FALSE  Omar passes the exam
    It would follow if this were also true:
      Omar is a student   (A)

  Lean 4: verified every result above. ✓
```

## What you get

- **A verdict.** It *follows*, it *doesn't follow*, it's *ruled out* by what you said, or your reasons *contradict each other*.
- **Why.** A short proof in words when it follows. When it doesn't, a situation where everything you said is true and the conclusion is false.
- **What was left unsaid.** The smallest assumption that would make it follow, never just "assume the conclusion".
- **The slip, named.** Affirming the consequent, denying the antecedent, reversing a rule, "some" treated as "all", a shared trait treated as identity, hasty generalization, circular reasoning and more.
- **Things worth questioning.** Appeals to authority or popularity, sunk cost, "after, so because", an "ought" drawn from an "is". These are spotted in the wording and labelled as not proven.
- **A Lean 4 proof** of every result.

## The page

The [website](https://dhruvkhemka1.github.io/unsaid/) is open to everyone. Installing or running unsaid yourself needs my written permission first ([ask here](https://github.com/DhruvKhemka1/unsaid/issues)). With permission:

```bash
pip install git+https://github.com/DhruvKhemka1/unsaid
unsaid serve --open
```

On the page, every patch of dots on the sphere is one way things could be. Your reasons switch patches off. What stays in colour agrees with your conclusion; anything left white is a case where you're wrong. Point at a patch to see what it stands for.

You can also argue back: switch off a reason you doubt, grant a missing assumption, or click a formula that was misread and fix it. It checks again each time.

The published site runs the same Python in your browser with [Pyodide](https://pyodide.org), so typed text stays on your device. Speech goes through your browser's own recognition, which may send audio to its maker. `python scripts/build_site.py` builds the site into `_site/`.

## What it can read

| You write | It reads |
|---|---|
| if X then Y, Y if X, only if, unless, whenever, if and only if | the rule, the right way round |
| so, therefore, which means, because, since, "must be" | what is a reason and what is the conclusion |
| all, every, no, some, not all, only, there is, if someone… they… | rules about everyone, applied to each person or thing named |
| "Dogs bark. Rex is a dog." | a general rule, without needing "all" |
| either/or, neither/nor, both, not both | each part on its own |
| "products shipped from China", "a nurse working at the zoo" | a product, *and* shipped from China |
| 2 < 3, at least 5, "Ann is taller than Bo" | comparisons, which chain and can't go in circles |

Anything true only because of what the words mean ("taller than" chains, "online" isn't "offline") is listed as **built in**, so you can see when it was used.

"Or" allows both unless you say otherwise. If your argument needs "not both", unsaid lists that as an assumption.

## How it works

1. **Read** (`unsaid/argument.py`, `unsaid/words.py`). A rule-based parser splits the text into reasons and conclusions and turns each clause into logic.
2. **Ground.** "All", "no" and "some" are applied to everyone the text names, plus an arbitrary *x* when the conclusion is general. What's left is plain true/false statements.
3. **Decide** (`unsaid/logic.py`). A small SAT solver looks for a case where the reasons are true and the conclusion is false. Finding none is a proof. This step is exact.
4. **Explain** (`unsaid/explain.py`). The proof is cut down to what it needs and written as steps.
5. **Verify.** The result is written in Lean 4, core library only. If `lean` is installed, unsaid runs it. Small problems are proved by cases, big ones with Lean's `bv_decide`.

**With Claude.** `unsaid logic --claude` and `unsaid serve --claude` let Claude do step 1 for messy conversations (needs `pip install "unsaid[llm] @ git+https://github.com/DhruvKhemka1/unsaid"` and Claude API credentials; each request is billed to you). Claude only reads; the verdict always comes from the checker.

## How sure is it?

The checking is exact. Reading English is the fallible part, so that's what is measured, on [FOLIO](https://github.com/Yale-LILY/FOLIO), a public set of reasoning problems written by experts.

| | Problems | Firm answers ("follows" or "ruled out") | of those, right | Accuracy overall |
|---|---|---|---|---|
| Used while writing the rules | 1,004 | 125 | 112 (90%) | 0.43 |
| **Never looked at** | **204** | **21** | **19 (90%)** | **0.42** |

Always answering "doesn't follow" would score about 0.33. So: trust a firm answer, and treat "doesn't follow" as "not from what I could read". It's often because something obvious to you was never said, or because a sentence was misread, which is why the page always shows its reading.

What it can't do yet: time and tense ("used to", "before"), most relations between two people ("Ann knows someone who…"), "most" and probabilities, and words that merely mean the same ("wrote" and "published").

`python scripts/eval_logic.py` reproduces the table. FOLIO is CC BY-SA 4.0, so it's downloaded into the ignored `data/external/` folder, not committed; the script prints how. Look at failures only on the train split. `data/federalist_arguments.jsonl` holds 20 public-domain arguments from *The Federalist Papers*; real prose always leaves something out, so the tests require that none gets a firm verdict.

## Also in the package: missing context

`unsaid "I installed it as you said but it doesn't work"` is the project's first tool. It marks the words that lean on context only the speaker has, scores how clear the message is, and suggests what to ask. Add `--setting ai`, `--context "earlier messages"` or `--ask` to fill in the gaps. It isn't on the web page any more. `python scripts/evaluate.py` scores it on `data/examples.jsonl`: precision 1.00 and accuracy 0.80 on 20 held-out messages, all written by the author.

## Contributing

The most useful contribution is **an argument it misreads**. Open an issue with the text and what it should have said. To work on the code, [get permission first](#license), then:

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

By sending a contribution you agree to section 4 of the [LICENSE](LICENSE): the project owner may use, change and relicense it.

## License

Copyright (c) 2026 Dhruv Khemka. All rights reserved. See [LICENSE](LICENSE) for the full terms. In short:

- **You may use the [website](https://dhruvkhemka1.github.io/unsaid/)** and share the results it gives you.
- **Everything else needs my written permission first**, including installing or running the software, copying, modifying, redistributing, hosting it for others, building it into other products, or training models on it. Ask by [opening an issue](https://github.com/DhruvKhemka1/unsaid/issues).

Earlier versions were published under the MIT License and then under a license that allowed use with credit. Copies obtained under those terms stay under them.
