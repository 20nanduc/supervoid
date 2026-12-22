"""ATLAS ENGINE P02: fixture-only metadata resolution."""
from .codec import ValidationError, canonical, decode, digest
from .catalogue import bundled_release
from .resolution import resolve

__version__ = "0.1.0"
__all__ = ["ValidationError","canonical","decode","digest","bundled_release","resolve"]
