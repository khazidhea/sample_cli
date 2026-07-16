import random

_ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'
_TIME_CHARS = 10
_RANDOM_CHARS = 16
_BITS_PER_CHAR = 5
_CHAR_MASK = (1 << _BITS_PER_CHAR) - 1


def mint(rng: random.Random, now_ms: int) -> str:
    """Mint a 26-char Crockford-base32 ULID from injected time+entropy."""
    entropy = rng.getrandbits(_RANDOM_CHARS * _BITS_PER_CHAR)
    return _encode(now_ms, _TIME_CHARS) + _encode(entropy, _RANDOM_CHARS)


def _encode(number: int, width: int) -> str:
    chars = []
    remaining = number
    for _ in range(width):
        chars.append(_ALPHABET[remaining & _CHAR_MASK])
        remaining >>= _BITS_PER_CHAR
    return ''.join(reversed(chars))
