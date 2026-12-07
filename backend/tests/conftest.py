import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _empty_investigator_cache():
    """Each test starts with an empty dashboard cache (tests change Firestore directly)."""
    from app.services import investigator_cache
    investigator_cache.clear()
    yield
    investigator_cache.clear()
