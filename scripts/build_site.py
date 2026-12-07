"""Build the static GitHub Pages site into _site/.

The page is the same one `unsaid serve` uses. With no server behind it, it
loads the analyzer's Python files from py/unsaid/ and runs them in the browser
with Pyodide.

    python scripts/build_site.py [out_dir]
"""

from __future__ import annotations

import hashlib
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
    digest = hashlib.sha256()
    for f in PY_FILES:
        shutil.copy(ROOT / "unsaid" / f, out / "py" / "unsaid" / f)
        digest.update((ROOT / "unsaid" / f).read_bytes())
    for f in ("logo.svg", "favicon.svg"):
        shutil.copy(ROOT / "unsaid" / "web" / f, out / f)
    # Stamp the page with this build, so it always loads these exact Python files
    # (GitHub Pages lets browsers cache files for 10 minutes).
    page = (ROOT / "unsaid" / "web" / "index.html").read_text(encoding="utf-8")
    marker = 'const BUILD = "dev";'
    if marker not in page:
        raise SystemExit("build_site: BUILD marker missing from index.html")
    page = page.replace(marker, f'const BUILD = "{digest.hexdigest()[:12]}";')
    (out / "index.html").write_text(page, encoding="utf-8")
    (out / ".nojekyll").touch()
    return out


if __name__ == "__main__":
    out = build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site")
    print(f"built {out}")
