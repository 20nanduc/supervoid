"""Compatibility import for the maintained application mapping contract."""
from pathlib import Path as _Path
import sys as _sys
from importlib import import_module as _import_module

_source = _Path(__file__).resolve().parents[2] / "supervoid-application" / "src"
if _source.is_dir() and str(_source) not in _sys.path:
    _sys.path.insert(0, str(_source))
_contract = _import_module("supervoid_application._mapping.native_tool_suggestions")
globals().update({name: getattr(_contract, name) for name in dir(_contract)
                  if not name.startswith("__")})
