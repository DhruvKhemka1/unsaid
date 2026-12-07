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
                    "Run `unsaid serve` for a web page.")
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
