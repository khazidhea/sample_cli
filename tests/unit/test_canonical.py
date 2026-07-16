import unicodedata

from automation_cli.core.hashing import payload_hash

BASE = {
    'name': 'web-01',
    'type': 'c5.large',
    'region': 'eu-west-1',
    'image': 'ubuntu-24.04',
}


def test_key_order_does_not_change_identity():
    reordered = dict(reversed(list(BASE.items())))

    assert payload_hash(BASE) == payload_hash(reordered)


def test_unicode_form_does_not_change_identity():
    nfc = unicodedata.normalize('NFC', 'café-01')
    nfd = unicodedata.normalize('NFD', 'café-01')
    assert nfc != nfd

    composed = payload_hash({**BASE, 'name': nfc})
    decomposed = payload_hash({**BASE, 'name': nfd})

    assert composed == decomposed


def test_any_field_change_is_a_new_identity():
    resized = payload_hash({**BASE, 'type': 't3.medium'})

    assert payload_hash(BASE) != resized


def test_extra_field_is_a_new_identity():
    tagged = payload_hash({**BASE, 'tag': 'prod'})

    assert payload_hash(BASE) != tagged


def test_hash_is_full_sha256_hex():
    digest = payload_hash(BASE)

    assert len(digest) == 64
    assert set(digest) <= set('0123456789abcdef')
