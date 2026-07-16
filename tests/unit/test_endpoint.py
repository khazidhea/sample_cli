from automation_cli.core.endpoint import normalize


def test_scheme_and_host_are_case_insensitive():
    assert normalize('HTTP://LocalHost:8080') == normalize(
        'http://localhost:8080',
    )


def test_default_port_is_dropped():
    assert normalize('http://example.com:80') == normalize(
        'http://example.com',
    )
    assert normalize('https://example.com:443') == normalize(
        'https://example.com',
    )


def test_trailing_slash_is_trimmed():
    assert normalize('http://example.com:8080/') == normalize(
        'http://example.com:8080',
    )


def test_localhost_is_not_loopback_ip_on_purpose():
    assert normalize('http://localhost:8080') != normalize(
        'http://127.0.0.1:8080',
    )


def test_non_default_port_is_kept():
    assert '8080' in normalize('http://example.com:8080')
