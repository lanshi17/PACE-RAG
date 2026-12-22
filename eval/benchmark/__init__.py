"""Benchmark and offline experiment entry points."""

from __future__ import annotations

import sys
from pathlib import Path

# Runtime packages use a src layout. Scripts and subprocesses that put only the
# repository root on sys.path still need src/ for `prenatal_rag` / `pace_runtime`.
_SRC_ROOT = Path(__file__).resolve().parents[2] / "src"
if _SRC_ROOT.is_dir() and str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))
