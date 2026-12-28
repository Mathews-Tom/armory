from __future__ import annotations

import sys
from pathlib import Path

_SKILL_ROOT = Path(__file__).resolve().parents[2]
if str(_SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(_SKILL_ROOT))

import pytest

from engine import fetch_layout


@pytest.fixture(scope="session", autouse=True)
def layout_engine() -> None:
    """Install the pinned layout engine once; a verified cache needs no network."""
    assert fetch_layout.main([]) == 0
