import random
import time

_ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'
_TIME_CHARS = 10
_RANDOM_CHARS = 16
_BITS_PER_CHAR = 5


def mint(rng: random.Random, now_ms: int | None = None) -> str:
    """Mint a 26-char Crockford-base32 ULID from injected entropy."""
    timestamp = time.time_ns() // 10 ** 6 if now_ms is None else now_ms
    entropy = rng.getrandbits(_RANDOM_CHARS * _BITS_PER_CHAR)
    return _encode(timestamp, _TIME_CHARS) + _encode(entropy, _RANDOM_CHARS)


def _encode(number: int, width: int) -> str:
    chars = []
    remaining = number
    for _ in range(width):
        chars.append(_ALPHABET[remaining & 0b11111])
        remaining >>= _BITS_PER_CHAR
    return ''.join(reversed(chars))
