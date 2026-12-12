"""Safety: A run whose checks did not really run (no assertion, a skipped step, a missing
page) is never reported as passed. V5 adds bound steps.

Filled in by V4; skipped until then, so the gap stays visible (Task 2.3).
"""

import pytest

pytestmark = [pytest.mark.safety, pytest.mark.skip(reason="built in V4")]


def test_built_in_v4() -> None:
    raise AssertionError("not built yet")
