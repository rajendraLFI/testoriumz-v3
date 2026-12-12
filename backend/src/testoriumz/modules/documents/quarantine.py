"""Quarantine check at upload (decision 0003, M6; R2.1).

A file whose extracted text holds a secret (a value written after a password, key or
token label) is held back until a BA releases or rejects it. Personal data alone does not
hold a file back: it is masked at every AI call anyway (Task 2.0c).

Pure: V3a calls it on the extracted text before any AI step, and stores the reasons.
"""

from testoriumz.llm.redact import Masker

# Only the counts are used; the placeholders never leave this function.
_SCAN_SALT = "quarantine-scan"


def quarantine_reasons(text: str) -> list[str]:
    """`["secret:<count>"]` when the text holds secrets, else `[]`. Never the values."""
    masker = Masker(salt=_SCAN_SALT)
    masker.mask(text)
    found = masker.counts().get("SECRET", 0)
    return [f"secret:{found}"] if found else []
