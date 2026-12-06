"""Score the detector against the seed dataset.

A message with listed hidden context should get a low clarity score; the clear
controls should score high. Prints a table and a simple separation summary.

    python scripts/evaluate.py [path/to/examples.jsonl]
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from unsaid import analyze  # noqa: E402

path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / "data" / "examples.jsonl"
rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]

vague, clear = [], []
print(f"{'clarity':>7}  {'gaps':>4}  {'setting':<9}  message")
for row in rows:
    r = analyze(row["message"], row.get("setting", "remote"))
    (vague if row["hidden"] else clear).append(r.clarity)
    flag = "  (clear control)" if not row["hidden"] else ""
    print(f"{r.clarity:7.1f}  {len(r.gaps):4d}  {r.setting:<9}  {row['message'][:60]}{flag}")

THRESH = 70
caught = sum(c < THRESH for c in vague)
passed = sum(c >= THRESH for c in clear)
print(f"\nvague messages flagged (clarity < {THRESH}): {caught}/{len(vague)}")
print(f"clear messages passed  (clarity >= {THRESH}): {passed}/{len(clear)}")
