"""Bounded WP-03 archive-mode product interface. No dispatcher or examiner."""
from .review import PhaseScope, FixtureReviewScope, ReviewResult, review_fixture
from .diagnostic import review_disabled_run
__version__ = "0.1.0"
