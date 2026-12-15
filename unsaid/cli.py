"""Command-line interface.

    unsaid "message" [--setting remote] [--shared low] [--context TEXT] [--ask] [--json]
    unsaid serve [--port 8765]
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__
from .analyze import SETTINGS, SHARED_FACTOR, Report, analyze

CATEGORY_COLOR = {
    "back-reference": "35",        # magenta
    "unresolved-reference": "33",  # yellow
    "vague-object": "36",          # cyan
    "hidden-details": "34",        # blue
    "fuzzy": "32",                 # green
}


class Style:
    def __init__(self, enabled: bool):
        self.enabled = enabled

    def __call__(self, text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text


def _use_color(stream) -> bool:
    return stream.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"


def highlight(message: str, gaps, style: Style | None = None) -> str:
    """Wrap every flagged span in [brackets] (and color it, if enabled)."""
    style = style or Style(False)
    spans = sorted((a, b, g.category) for g in gaps for a, b in g.spans)
    out, last = [], 0
    for a, b, cat in spans:
        if a < last:
            continue
        out += [message[last:a], style(f"[{message[a:b]}]", CATEGORY_COLOR.get(cat, "1"))]
        last = b
    out.append(message[last:])
    return "".join(out)


def render(report: Report, style: Style) -> str:
    lines = [f"\n  {highlight(report.message, report.gaps, style)}\n"]
    clarity = report.clarity
    color = "32" if clarity >= 70 else "33" if clarity >= 45 else "31"
    lines.append(f"  Setting: {report.setting}   Shared context: {report.shared}   "
                 f"Clarity: {style(f'{clarity}/100', color + ';1')} ({report.verdict})\n")
    if not report.gaps:
        lines.append("  Nothing important seems to be missing for this setting.")
    else:
        lines.append(style("  What's unsaid:", "1"))
        for g in report.gaps:
            times = f" ×{g.count}" if g.count > 1 else ""
            tag = style(g.category, CATEGORY_COLOR.get(g.category, "1"))
            lines.append(f"    • \"{g.phrase}\"{times}  ({tag}, {g.score})")
            lines.append(f"        missing: {', '.join(g.missing)}")
        lines.append(style("\n  Best questions to ask:", "1"))
        for i, q in enumerate(report.top_questions(), 1):
            lines.append(f"    {i}. {q}")
    if report.fine:
        phrases = ", ".join(f'"{g.phrase}"' for g in report.fine)
        lines.append(style(f"\n  Probably fine in this setting: {phrases}", "2"))
    return "\n".join(lines)


def render_claude(result: dict) -> str:
    lines = [f"\n  Claude's read (clarity {result.get('clarity', '?')}/100):"]
    for g in result.get("gaps", []):
        lines.append(f"    • \"{g.get('phrase')}\": {g.get('why_it_matters')}")
    for i, q in enumerate(result.get("questions", []), 1):
        lines.append(f"    {i}. {q}")
    if result.get("feedback"):
        lines.append(f"\n  Feedback: {result['feedback']}")
    if result.get("suggested_rewrite"):
        lines.append(f"  Try saying: {result['suggested_rewrite']}")
    return "\n".join(lines)


def ask_loop(report: Report, inp=input, out=print) -> str:
    """Ask the top questions one by one and return the clarified message."""
    answers: dict[str, str] = {}
    out("\n  Answer each question (Enter to skip):")
    for q in report.top_questions():
        try:
            answers[q] = inp(f"    {q}\n    > ")
        except EOFError:
            break
    clarified = report.clarify(answers)
    after = analyze(clarified, report.setting, report.shared, report.context)
    out(f"\n  Clarified message ({report.clarity} → {after.clarity}/100):\n\n    {clarified}\n")
    return clarified


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="unsaid",
        description="Find the context a message relies on but doesn't say. "
                    "Run `unsaid serve` for a web page, or `unsaid logic` to check reasoning.")
    p.add_argument("message", nargs="?", help="the message (reads stdin if omitted)")
    p.add_argument("--setting", choices=SETTINGS, default="remote",
                   help="remote = phone/text, in-person = side by side, ai = talking to an AI assistant")
    p.add_argument("--shared", choices=tuple(SHARED_FACTOR), default="medium",
                   help="how much background the listener already shares with the speaker")
    p.add_argument("--context", metavar="TEXT", default="",
                   help="earlier conversation the listener can see (names in it count as said)")
    p.add_argument("--context-file", metavar="PATH",
                   help="read the earlier conversation from a file")
    p.add_argument("--ask", action="store_true",
                   help="ask the questions interactively and print a clarified message")
    p.add_argument("--json", action="store_true", help="print machine-readable JSON")
    p.add_argument("--no-color", action="store_true", help="disable colored output")
    p.add_argument("--claude", metavar="BACKGROUND", nargs="?", const="",
                   help="also ask Claude for a deeper read (needs Claude API credentials); "
                        "optionally describe the speaker, e.g. 'my mom, not technical'")
    p.add_argument("--spoken", action="store_true",
                   help="the message is a speech transcript (Claude ignores filler words and slips)")
    p.add_argument("--version", action="version", version=f"unsaid {__version__}")
    return p


VERDICT = {
    "follows": ("✓ Follows from what was said.", "32"),
    "does not follow": ("✗ Does not follow.", "31"),
    "contradicted": ("✗ Contradicted by what was said.", "31"),
    "premises contradict": ("⚠ The statements contradict each other.", "33"),
}


def _tf(value: bool, style: Style) -> str:
    return style("TRUE", "32") if value else style("FALSE", "31")


def render_logic(r: dict, style: Style) -> str:
    atoms = {a["id"]: a["text"] for a in r["atoms"]}
    out = [style("\n  Statements (each is either true or false):", "1")]
    out += [f"    {style(a, '1')}  {t}" for a, t in atoms.items()]
    said = [p for p in r["premises"] if p["kind"] != "background"]
    built_in = [p for p in r["premises"] if p["kind"] == "background"]
    if said:
        out.append(style("\n  What was said:", "1"))
        width = max(len(p["formula"]) for p in said)
        out += [f"    {p['formula']:<{width}}   \"{p['text']}\"{'  (' + p['note'] + ')' if p.get('note') else ''}" for p in said]
    if built_in:
        out.append(style("\n  Built in (true by what the words mean, never said):", "1"))
        out += [f"    {p['formula']}   {p['text']}" for p in built_in]
    if r["candidates"]:
        out.append(style("\n  Taken for granted (never said):", "1"))
        out += [f"    {c['formula']}   {c['text']}" for c in r["candidates"]]
    for c in r["checks"]:
        concl = c["conclusion"]
        label, color = VERDICT[c["verdict"]]
        out.append(style(f"\n  So: \"{concl['text']}\"  ({concl['formula']})", "1"))
        out.append("    " + style(label, color + ";1"))
        depth = 0
        for step in c["steps"]:
            if step["do"] == "suppose":
                out.append(f"    Suppose {step['text']}.")
                depth = 1
                continue
            if step["do"] == "case":
                out.append(f"    If {step['text']}:")
                depth = 1
                continue
            rule = step["rule"] if step["kind"] == "background" else f"\"{step['rule']}\""
            why = "said" if step["do"] == "given" and step["kind"] == "stated" else rule
            out.append(f"    {'  ' * depth}- {step['text']}   {style('(' + why + ')', '2')}")
        if c["verdict"] == "does not follow" and c["counterexample"]:
            out.append("    Everything said could be true, and the conclusion still false:")
            out += [f"      {_tf(c['counterexample'][a], style)}  {atoms[a]}" for a in c["relevant"]]
        for f in c["flaws"]:
            if f["type"] not in ("hidden-assumption",):
                out.append(f"    • {style(f['type'], '33')}: {f['message']}")
        if c["assumption_sets"]:
            out.append("    It would follow if this were also true:")
            for n, group in enumerate(c["assumption_sets"]):
                out += [f"      {'or  ' if n else ''}{s_['text']}   ({s_['formula']})" for s_ in group]
    for f in r["flaws"]:
        out.append(f"\n  • {style(f['type'], '33')}: {f['message']}")
    if r.get("informal_flaws"):
        out.append(style("\n  Worth questioning (spotted in the wording, not proven):", "1"))
        out += [f"    • {f.get('type', 'unclear')}, \"{f['quote']}\": {f['problem']}" for f in r["informal_flaws"]]
    if r.get("unused"):
        out.append("\n  Not used, since it isn't about anyone named: " + "; ".join(f'"{u}"' for u in r["unused"]))
    lean = r.get("lean_result")
    if r["checks"]:
        if lean is None:
            out.append(style("\n  Lean 4: not installed here. Save the proof with --lean FILE and run `lean FILE`.", "2"))
        elif lean["ok"]:
            out.append(style("\n  Lean 4: verified every result above. ✓", "32"))
        else:
            out.append(style(f"\n  Lean 4 rejected the proof:\n{lean['output']}", "31"))
    return "\n".join(out)


def logic_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(
        prog="unsaid logic",
        description="Turn a message into true/false statements and check whether its conclusions follow. "
                    "Lists what has to be assumed and points out flaws.")
    p.add_argument("message", nargs="?", help="the message or conversation (reads stdin if omitted)")
    p.add_argument("--claude", metavar="BACKGROUND", nargs="?", const="",
                   help="let Claude extract the statements (handles messy, real conversations; "
                        "needs Claude API credentials)")
    p.add_argument("--context", default="", help="earlier conversation")
    p.add_argument("--setting", choices=SETTINGS, default="remote")
    p.add_argument("--spoken", action="store_true", help="the message is a speech transcript")
    p.add_argument("--lean", metavar="FILE", help="save the Lean 4 proof file here")
    p.add_argument("--json", action="store_true", help="print machine-readable JSON")
    p.add_argument("--no-color", action="store_true")
    args = p.parse_args(argv)
    message = args.message if args.message is not None else sys.stdin.read().strip()
    if not message:
        p.error("no message given")

    from .logic import FormulaError, check, run_lean
    try:
        if args.claude is not None:
            from .llm import extract_argument_with_claude
            arg = extract_argument_with_claude(message, args.claude, args.setting, args.context,
                                               spoken=args.spoken)
        else:
            from .argument import extract
            arg = extract(message)
        report = check(arg)
    except FormulaError as e:
        print(f"unsaid: {e}", file=sys.stderr)
        return 1
    except Exception as e:  # Claude errors
        print(f"unsaid: {e}", file=sys.stderr)
        return 1
    if report.checks:
        report.lean_result = run_lean(report.lean)
    result = report.to_dict()
    if args.lean:
        with open(args.lean, "w", encoding="utf-8") as f:
            f.write(report.lean)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(render_logic(result, Style(not args.no_color and _use_color(sys.stdout))))
        if args.lean:
            print(f"\n  Lean 4 proof saved to {args.lean}")
        print()
    return 0


def serve_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="unsaid serve", description="Run the unsaid web page locally.")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--open", action="store_true", help="open the page in your browser")
    p.add_argument("--claude", action="store_true",
                   help="let the page ask Claude for feedback (needs `pip install unsaid[llm]` and "
                        "Claude API credentials; each request is billed to your account)")
    args = p.parse_args(argv)
    from .server import serve
    serve(args.host, args.port, open_browser=args.open, claude=args.claude)
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["serve"]:
        return serve_main(argv[1:])
    if argv[:1] == ["logic"]:
        return logic_main(argv[1:])

    p = build_parser()
    args = p.parse_args(argv)

    message = args.message if args.message is not None else sys.stdin.read().strip()
    if not message:
        p.error("no message given")
    context = args.context
    if args.context_file:
        with open(args.context_file, encoding="utf-8") as f:
            context = (context + "\n" + f.read()).strip()

    report = analyze(message, args.setting, args.shared, context)
    result = report.to_dict()

    if args.claude is not None:
        from .llm import ClaudeError, analyze_with_claude
        try:
            result["claude"] = analyze_with_claude(message, args.claude, args.setting, context,
                                                   spoken=args.spoken)
        except ClaudeError as e:
            print(f"unsaid: {e}", file=sys.stderr)
            return 1
        except Exception as e:  # network/auth errors from the SDK
            print(f"unsaid: the Claude pass failed: {e}", file=sys.stderr)
            return 1

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    style = Style(not args.no_color and _use_color(sys.stdout))
    print(render(report, style))
    if "claude" in result:
        print(render_claude(result["claude"]))
    if args.ask and report.gaps:
        ask_loop(report)
    print()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
