"""Safety: Run evidence (screenshots, traces, logs) cannot be changed after the run: a
changed file is found by its stored hash.

Filled in by V4; skipped until then, so the gap stays visible (Task 2.3).
"""

import pytest

pytestmark = [pytest.mark.safety, pytest.mark.skip(reason="built in V4")]


def test_built_in_v4() -> None:
    raise AssertionError("not built yet")
