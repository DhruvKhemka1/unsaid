"""Command-line interface: `unsaid "message" [--setting remote] [--shared low]`."""

from __future__ import annotations

import argparse
import json
import sys

from .analyze import SETTINGS, SHARED_FACTOR, analyze


def highlight(message: str, gaps) -> str:
    """Wrap flagged phrases in [brackets] for a quick visual."""
    import re
    spans = sorted({(m.start(), m.end()) for g in gaps
                    for m in re.finditer(r"\b" + re.escape(g.phrase) + r"\b", message, re.I)})
    out, last = [], 0
    for a, b in spans:
        if a < last:
            continue
        out += [message[last:a], "[", message[a:b], "]"]
        last = b
    out.append(message[last:])
    return "".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="unsaid",
        description="Find the context a message relies on but doesn't say.")
    p.add_argument("message", nargs="?", help="the message (reads stdin if omitted)")
    p.add_argument("--setting", choices=SETTINGS, default="remote",
                   help="remote = phone/text, in-person = side by side, ai = talking to an AI assistant")
    p.add_argument("--shared", choices=tuple(SHARED_FACTOR), default="medium",
                   help="how much background the listener already shares with the speaker")
    p.add_argument("--json", action="store_true", help="print machine-readable JSON")
    p.add_argument("--claude", metavar="BACKGROUND", nargs="?", const="",
                   help="also ask Claude for a deeper read (needs ANTHROPIC_API_KEY); "
                        "optionally describe the speaker, e.g. 'my mom, not technical'")
    args = p.parse_args(argv)

    message = args.message if args.message is not None else sys.stdin.read().strip()
    if not message:
        p.error("no message given")

    report = analyze(message, args.setting, args.shared)
    result = report.to_dict()

    if args.claude is not None:
        from .llm import analyze_with_claude
        result["claude"] = analyze_with_claude(message, args.claude, args.setting)

    if args.json:
        print(json.dumps(result, indent=2))
        return 0

    print(f"\n  {highlight(message, report.gaps)}\n")
    print(f"  Setting: {report.setting}   Shared context: {report.shared}   "
          f"Clarity: {report.clarity}/100\n")
    if not report.gaps:
        print("  Nothing important seems to be missing for this setting.\n")
    else:
        print("  What's unsaid:")
        for g in report.gaps:
            times = f" ×{g.count}" if g.count > 1 else ""
            print(f"    • \"{g.phrase}\"{times}  ({g.category}, {g.score})")
            print(f"        missing: {', '.join(g.missing)}")
        print("\n  Best questions to ask:")
        for i, q in enumerate(report.top_questions(), 1):
            print(f"    {i}. {q}")
    if report.fine:
        phrases = ", ".join(f'"{g.phrase}"' for g in report.fine)
        print(f"\n  Probably fine in this setting: {phrases}")
    if "claude" in result:
        c = result["claude"]
        print("\n  Claude's read:")
        for g in c.get("gaps", []):
            print(f"    • \"{g.get('phrase')}\": {g.get('why_it_matters')}")
        for i, q in enumerate(c.get("questions", []), 1):
            print(f"    {i}. {q}")
    print()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
