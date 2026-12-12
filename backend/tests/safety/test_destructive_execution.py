"""Safety: A run never performs a destructive action (delete, pay, send) against a restricted
environment without the approval that allows it.

Filled in by V6; skipped until then, so the gap stays visible (Task 2.3).
"""

import pytest

pytestmark = [pytest.mark.safety, pytest.mark.skip(reason="built in V6")]


def test_built_in_v6() -> None:
    raise AssertionError("not built yet")
