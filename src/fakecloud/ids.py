import hashlib

_HEX_CHARS = 5


def instance_id(name: str, seed: int, ordinal: int) -> str:
    """Derive the deterministic id for a name's ordinal-th create.

    The id is a function of (name, seed, ordinal) only — never of
    request order — so retries and reorderings cannot shift it.
    """
    digest = hashlib.sha256(
        f'{seed}:{name}:{ordinal}'.encode(),
    ).hexdigest()
    prefix = digest[:_HEX_CHARS]
    return f'i-0{prefix}'
