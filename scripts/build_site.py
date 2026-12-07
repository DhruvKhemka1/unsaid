"""Build the static GitHub Pages site into _site/.

The page is the same one `unsaid serve` uses. With no server behind it, it
loads the analyzer's Python files from py/unsaid/ and runs them in the browser
with Pyodide.

    python scripts/build_site.py [out_dir]
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Only what the in-browser engine imports: no server, CLI or Claude code.
PY_FILES = ["__init__.py", "detectors.py", "analyze.py", "api.py", "logic.py", "argument.py"]


def build(out: Path) -> Path:
    if out.exists():
        shutil.rmtree(out)
    (out / "py" / "unsaid").mkdir(parents=True)
    for f in ("index.html", "logo.svg", "favicon.svg"):
        shutil.copy(ROOT / "unsaid" / "web" / f, out / f)
    for f in PY_FILES:
        shutil.copy(ROOT / "unsaid" / f, out / "py" / "unsaid" / f)
    (out / ".nojekyll").touch()
    return out


if __name__ == "__main__":
    out = build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site")
    print(f"built {out}")
