import hashlib

from automation_cli.core.canonical import canonical_bytes


def payload_hash(payload: dict) -> str:
    """The payload's dedup identity: SHA-256 over canonical bytes."""
    return hashlib.sha256(canonical_bytes(payload)).hexdigest()
