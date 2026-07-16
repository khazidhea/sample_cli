from automation_cli.core.classify import Verdict, for_status, for_transport
from automation_cli.net.errors import TransportFailure


def test_created_is_success():
    assert for_status(201) == Verdict.SUCCESS


def test_replayed_ok_is_success():
    assert for_status(200) == Verdict.SUCCESS


def test_client_errors_are_terminal():
    assert for_status(400) == Verdict.TERMINAL
    assert for_status(404) == Verdict.TERMINAL
    assert for_status(409) == Verdict.TERMINAL


def test_rate_limit_is_special_not_terminal():
    assert for_status(429) == Verdict.RATE_LIMITED


def test_server_errors_are_retryable_by_policy():
    assert for_status(500) == Verdict.RETRYABLE
    assert for_status(503) == Verdict.RETRYABLE


def test_failures_before_the_request_was_sent_are_retryable():
    assert for_transport(TransportFailure.REFUSED) == Verdict.RETRYABLE
    assert for_transport(
        TransportFailure.CONNECT_TIMEOUT,
    ) == Verdict.RETRYABLE


def test_failures_after_the_request_was_sent_are_ambiguous():
    assert for_transport(
        TransportFailure.READ_TIMEOUT,
    ) == Verdict.AMBIGUOUS
    assert for_transport(TransportFailure.RESET) == Verdict.AMBIGUOUS
