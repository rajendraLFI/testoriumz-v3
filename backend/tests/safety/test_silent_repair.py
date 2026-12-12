"""Safety: A test step that the runner had to change to make it pass is never reported as a
plain pass: the change is shown for review.

Filled in by V4; skipped until then, so the gap stays visible (Task 2.3).
"""

import pytest

pytestmark = [pytest.mark.safety, pytest.mark.skip(reason="built in V4")]


def test_built_in_v4() -> None:
    raise AssertionError("not built yet")
