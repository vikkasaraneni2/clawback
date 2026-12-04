"""Tests for the engine that ships in website/dist/engine.zip (heldout-eval/engine_patched_clawback).

The package is imported as `clawback`, as Pyodide imports it, through a symlink in a temporary folder.
Run from the repository root: python -m pytest heldout-eval/engine_tests -q
"""

import sys
import tempfile
from pathlib import Path

_engine = Path(__file__).resolve().parents[1] / "engine_patched_clawback"
_root = Path(tempfile.mkdtemp(prefix="clawback-engine-"))
(_root / "clawback").symlink_to(_engine, target_is_directory=True)
sys.path.insert(0, str(_root))
sys.path.insert(0, str(Path(__file__).resolve().parent))
