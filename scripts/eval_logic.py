"""Score the rule-based logic checker on FOLIO (expert-written reasoning problems).

FOLIO (https://github.com/Yale-LILY/FOLIO) is CC BY-SA 4.0, so it is never
committed here. Download it into data/external/folio/ first:

    curl -sSfL -o data/external/folio/folio-train.jsonl \\
        https://raw.githubusercontent.com/Yale-LILY/FOLIO/main/data/v0.0/folio-train.jsonl
    curl -sSfL -o data/external/folio/folio-validation.jsonl \\
        https://raw.githubusercontent.com/Yale-LILY/FOLIO/main/data/v0.0/folio-validation.jsonl

Use the train split to study failures (--show); report the validation split
only as a score, so it stays an honest held-out test.

FOLIO labels map onto unsaid verdicts:
    True                -> follows
    False               -> contradicted
    Uncertain / Unknown -> does not follow

The number that matters most is precision of the decisive verdicts: when unsaid
says "follows" or "contradicted", how often is it right? Saying "does not
follow" when unsure is the safe answer; a wrong "follows" is the worst mistake.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from unsaid.argument import extract  # noqa: E402
from unsaid.logic import FormulaError, check  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data" / "external" / "folio"
EXPECT = {"True": "follows", "False": "contradicted", "Uncertain": "does not follow",
          "Unknown": "does not follow"}


def verdict(premises: list[str], conclusion: str, exclusive: bool = True) -> str:
    text = " ".join(p.strip().rstrip(".") + "." for p in premises)
    text += " Therefore, " + conclusion.strip().rstrip(".") + "."
    try:
        r = check(extract(text, exclusive_either=exclusive))
    except FormulaError:
        return "too complex"
    if not r.checks:
        return "no conclusion found"
    return r.checks[-1].verdict


def score(split: str, show: int = 0, want: str | None = None) -> dict:
    rows = [json.loads(line) for line in open(DATA / f"folio-{split}.jsonl", encoding="utf-8")]
    confusion: collections.Counter = collections.Counter()
    shown = 0
    for r in rows:
        expected, got = EXPECT[r["label"]], verdict(r["premises"], r["conclusion"])
        confusion[(expected, got)] += 1
        if show and shown < show and got != expected and (want is None or got == want):
            shown += 1
            print(f"--- expected {expected!r}, got {got!r}")
            for p in r["premises"]:
                print("   ", p.strip())
            print("  ⇒", r["conclusion"].strip())
    n = len(rows)
    right = sum(v for (e, g), v in confusion.items() if e == g)
    decisive = {k: v for k, v in confusion.items() if k[1] in ("follows", "contradicted")}
    decisive_right = sum(v for (e, g), v in decisive.items() if e == g)
    return {"split": split, "n": n, "accuracy": right / n,
            "decisive": sum(decisive.values()), "decisive_precision":
                decisive_right / sum(decisive.values()) if decisive else None,
            "true_found": confusion[("follows", "follows")] / max(1, sum(
                v for (e, _), v in confusion.items() if e == "follows")),
            "confusion": confusion}


def report(s: dict) -> None:
    p = s["decisive_precision"]
    print(f"[{s['split']}] {s['n']} problems")
    print(f"  accuracy {s['accuracy']:.2f}   (always answering 'does not follow' would score about 0.33)")
    print(f"  decisive verdicts {s['decisive']}, precision {p:.2f}" if p is not None
          else "  decisive verdicts 0")
    print(f"  True conclusions recognised as 'follows': {s['true_found']:.2f}")
    got = sorted({g for _, g in s["confusion"]})
    print("  expected \\ got   " + "  ".join(f"{g[:14]:>14}" for g in got))
    for e in ("follows", "contradicted", "does not follow"):
        print(f"  {e:<16} " + "  ".join(f"{s['confusion'][(e, g)]:>14}" for g in got))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--split", choices=["train", "validation", "both"], default="both")
    ap.add_argument("--show", type=int, default=0, help="print this many failures (train split only)")
    ap.add_argument("--got", help="only show failures with this verdict, e.g. 'follows'")
    args = ap.parse_args()
    if not (DATA / "folio-train.jsonl").exists():
        sys.exit(f"FOLIO not found in {DATA}; see the download commands at the top of this script.")
    for split in (["train", "validation"] if args.split == "both" else [args.split]):
        report(score(split, args.show if split == "train" else 0, args.got))


if __name__ == "__main__":
    main()
