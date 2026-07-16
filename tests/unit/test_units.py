import pytest
import typer

from automation_cli.cli.units import parse_duration, parse_rate


def test_durations_parse_to_seconds():
    assert parse_duration('500ms') == 0.5
    assert parse_duration('10s') == 10.0
    assert parse_duration('0.3s') == 0.3
    assert parse_duration('2m') == 120.0


def test_rate_parses_to_per_second():
    assert parse_rate('10/s') == 10.0


def test_garbage_is_a_usage_error():
    with pytest.raises(typer.BadParameter):
        parse_duration('fast')
    with pytest.raises(typer.BadParameter):
        parse_rate('10/min')
