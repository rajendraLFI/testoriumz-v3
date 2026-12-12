"""Safety: An AI step can call only the tools on its allow-list; a request for any other tool
is refused and logged.

Filled in by V3b; skipped until then, so the gap stays visible (Task 2.3).
"""

import pytest

pytestmark = [pytest.mark.safety, pytest.mark.skip(reason="built in V3b")]


def test_built_in_v3b() -> None:
    raise AssertionError("not built yet")
