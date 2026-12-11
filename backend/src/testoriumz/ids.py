import uuid


def new_id() -> uuid.UUID:
    """UUIDv7: time-ordered, so new rows sort after old ones."""
    return uuid.uuid7()
