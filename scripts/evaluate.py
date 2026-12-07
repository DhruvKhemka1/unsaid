"""Score the detector against the labelled dataset.

A message with listed hidden context should get a low clarity score; the clear
controls should score high. Results are reported separately for each split:

  dev      examples the rules were written and tuned against
  heldout  examples written before a round of rule changes and never tuned on

    python scripts/evaluate.py [path/to/examples.jsonl] [--verbose] [--min-accuracy 0.8]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from unsaid import analyze  # noqa: E402

THRESH = 70


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?",
                    default=Path(__file__).parent.parent / "data" / "examples.jsonl", type=Path)
    ap.add_argument("--verbose", "-v", action="store_true", help="print every message")
    ap.add_argument("--min-accuracy", type=float, default=0.0,
                    help="exit 1 if dev accuracy is below this (for CI)")
    args = ap.parse_args()

    rows = [json.loads(line) for line in args.path.read_text().splitlines() if line.strip()]
    by_split: dict[str, list[tuple[bool, bool, float, dict]]] = defaultdict(list)
    for row in rows:
        r = analyze(row["message"], row.get("setting", "remote"), context=row.get("context", ""))
        vague = bool(row["hidden"])
        predicted_vague = r.clarity < THRESH
        by_split[row.get("split", "dev")].append((vague, predicted_vague, r.clarity, row))

    dev_acc = 1.0
    for split, items in sorted(by_split.items()):
        tp = sum(v and p for v, p, *_ in items)
        tn = sum(not v and not p for v, p, *_ in items)
        fp = sum(not v and p for v, p, *_ in items)
        fn = sum(v and not p for v, p, *_ in items)
        acc = (tp + tn) / len(items)
        precision = tp / (tp + fp) if tp + fp else 1.0
        recall = tp / (tp + fn) if tp + fn else 1.0
        if split == "dev":
            dev_acc = acc
        print(f"\n[{split}]  {len(items)} messages")
        print(f"  vague messages flagged (clarity < {THRESH}): {tp}/{tp + fn}   recall {recall:.2f}")
        print(f"  clear messages passed  (clarity >= {THRESH}): {tn}/{tn + fp}")
        print(f"  precision {precision:.2f}   accuracy {acc:.2f}")
        for vague, pred, clarity, row in items:
            wrong = vague != pred
            if wrong or args.verbose:
                tag = ("MISSED   " if vague else "FALSE +  ") if wrong else "ok       "
                print(f"    {tag}{clarity:5.1f}  {row.get('setting', 'remote'):<9}  {row['message'][:70]}")

    if dev_acc < args.min_accuracy:
        print(f"\ndev accuracy {dev_acc:.2f} is below --min-accuracy {args.min_accuracy}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
