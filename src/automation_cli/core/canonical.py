import unicodedata

import rfc8785

_Scalar = str | int | float | bool | None
_JsonNode = dict | list | _Scalar


def canonical_bytes(payload: dict) -> bytes:
    """Serialize a payload to RFC 8785 (JCS) bytes, NFC-normalized.

    JCS fixes key order and whitespace but deliberately preserves
    unicode form — the NFC pass is ours, so neither formatting nor
    unicode form changes a payload's identity.
    """
    return rfc8785.dumps(_nfc(payload))


def _nfc(node: _JsonNode) -> _JsonNode:
    if isinstance(node, str):
        return unicodedata.normalize('NFC', node)
    if isinstance(node, dict):
        return {_nfc(key): _nfc(inner) for key, inner in node.items()}
    if isinstance(node, list):
        return [_nfc(entry) for entry in node]
    return node
