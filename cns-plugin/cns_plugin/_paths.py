"""The one place that makes the sibling packages importable (no copying of their logic)."""
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CNS_PLUGIN_REPO_ROOT") or Path(__file__).resolve().parents[2])
for _p in (ROOT, ROOT / "ai-process-audit", ROOT / "aeo-ready"):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
