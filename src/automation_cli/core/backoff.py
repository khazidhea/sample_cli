import random

_JITTER_SHARE = 0.25


def next_delay(
    attempt: int,
    base: float,
    cap: float,
    rng: random.Random,
) -> float:
    """base * 2^(n-1), capped, plus-minus 25% jitter.

    Jittering downward is safe for ordinary retries: there is no
    "not before X" contract, and spreading clients out is the whole
    point — synchronized retries hammer a recovering service in
    waves.
    """
    nominal = min(base * 2 ** (attempt - 1), cap)
    return nominal * rng.uniform(1 - _JITTER_SHARE, 1 + _JITTER_SHARE)


def respect_retry_after(
    retry_after: float,
    computed: float,
    rng: random.Random,
) -> float:
    """Retry-After is a contract: a floor, never jittered below.

    If our own computed backoff is already longer, it wins — the
    server said "at least", not "exactly".
    """
    jittered = computed * rng.uniform(1 - _JITTER_SHARE, 1 + _JITTER_SHARE)
    return max(retry_after, jittered)
