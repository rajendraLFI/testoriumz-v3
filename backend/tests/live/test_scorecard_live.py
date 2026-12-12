"""The scorecard command against the real object store (decision 0002, S2 and S5).

Uses its own prefix, so a real corpus under `corpus/` is never touched.
"""

import json

import pytest

from testoriumz.config import Settings
from testoriumz.ids import new_id
from testoriumz.scorecard.__main__ import main
from testoriumz.storage.s3 import ObjectStore

pytestmark = pytest.mark.live

REQUIREMENTS = [
    {"id": f"FR-{n}", "quote": f"Requirement number {n} holds", "actor": "Clerk"}
    for n in range(1, 6)
]


def test_the_command_reads_minio_and_stops_on_two_deleted_items(
    live_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    store = ObjectStore.from_settings(live_settings)
    store.ensure_bucket()
    prefix = f"live-tests/{new_id()}/corpus/"
    settings = live_settings.model_copy(update={"scorecard_corpus_prefix": prefix})

    def put(key: str, value: object) -> None:
        store.put(prefix + key, json.dumps(value).encode(), "application/json")

    store.put(prefix + "shop/brs.docx", b"the document")
    put("shop/expected.json", {"requirements": REQUIREMENTS})
    put("shop/produced.json", {"requirements": REQUIREMENTS})
    assert main(["--check-corpus"], settings=settings, vocab={}) == 0
    assert main(["--write-baseline"], settings=settings, vocab={}) == 0
    assert store.exists(prefix + "baseline.json")
    assert main(["--baseline"], settings=settings, vocab={}) == 0
    put("shop/produced.json", {"requirements": REQUIREMENTS[:3]})
    capsys.readouterr()
    assert main(["--baseline"], settings=settings, vocab={}) == 1
    assert "shop: recall:1.000->0.600" in capsys.readouterr().out
