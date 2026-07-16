from automation_cli.core.exit_codes import resolve


def test_all_good_is_zero():
    assert resolve({'succeeded': 3, 'skipped': 1, 'failed': 0}) == 0


def test_skips_alone_are_still_success():
    assert resolve({'succeeded': 0, 'skipped': 3, 'failed': 0}) == 0


def test_any_terminal_failure_is_one():
    assert resolve({'succeeded': 2, 'skipped': 0, 'failed': 1}) == 1


def test_parked_ambiguous_outranks_failed():
    summary = {'succeeded': 0, 'failed': 1, 'unresolved': 1}
    assert resolve(summary) == 4


def test_interrupted_outranks_everything_that_ran():
    summary = {
        'succeeded': 4,
        'failed': 1,
        'unresolved': 1,
        'interrupted': True,
    }
    assert resolve(summary) == 3
