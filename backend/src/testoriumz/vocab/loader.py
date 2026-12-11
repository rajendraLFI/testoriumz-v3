"""Vocabularies are versioned JSON: core file, then packs, then the project's override."""

from typing import Any

from testoriumz.errors import InvalidInputError

Vocab = dict[str, Any]


def merge_vocab(core: Vocab, packs: list[Vocab], override: Vocab | None) -> Vocab:
    layers = [("core", core), *((p.get("name", "pack"), p) for p in packs)]
    if override is not None:
        layers.append(("project", override))
    items: dict[str, dict[str, Any]] = {}
    sources: list[str] = []
    for name, layer in layers:
        if layer["kind"] != core["kind"]:
            raise InvalidInputError("vocab_kind_mismatch", f"{name} is not {core['kind']}")
        sources.append(f"{name}@{layer['version']}")
        for item in layer["items"]:
            merged = {**items.get(item["key"], {}), **item}
            items[item["key"]] = merged
    kept = [i for i in items.values() if not i.get("disabled")]
    return {"kind": core["kind"], "items": kept, "sources": sources}
