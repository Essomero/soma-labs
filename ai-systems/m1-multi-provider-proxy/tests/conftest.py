"""Test configuration — add project root and src/ to Python path."""

from __future__ import annotations

import sys
from pathlib import Path

# Add the project root so "from src.xxx import ..." works
_root = Path(__file__).resolve().parent.parent
_src = _root / "src"

for p in (_root, _src):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))