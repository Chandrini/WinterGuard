"""Shim so plain `python -m unittest discover -s tests` can import the Phase 1 starter checks.

tests/test_contract.py (Phase 1, unmodified) does `from check import ROOT, validate`; tools/check.py
normally provides it via sys.path. This loads that exact file without copying its rules.
"""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("_winterguard_tools_check", Path(__file__).resolve().parents[1] / "tools" / "check.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
ROOT = _module.ROOT
validate = _module.validate
