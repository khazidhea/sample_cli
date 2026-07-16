from automation_cli.core.fold import fold


def test_registered_is_pending():
    assert fold(['job.registered']) == 'pending'


def test_attempt_started_is_in_flight():
    assert fold(['job.registered', 'attempt.started']) == 'in_flight'


def test_attempt_ok_is_succeeded():
    events = ['job.registered', 'attempt.started', 'attempt.ok']
    assert fold(events) == 'succeeded'


def test_attempt_failed_returns_to_pending():
    events = ['job.registered', 'attempt.started', 'attempt.failed']
    assert fold(events) == 'pending'


def test_rejection_is_failed():
    events = ['job.registered', 'attempt.started', 'attempt.rejected']
    assert fold(events) == 'failed'


def test_budget_exhausted_is_failed():
    events = ['job.registered', 'attempt.started', 'budget.exhausted']
    assert fold(events) == 'failed'


def test_timeout_is_ambiguous():
    events = ['job.registered', 'attempt.started', 'attempt.timeout']
    assert fold(events) == 'ambiguous'


def test_reconcile_found_is_succeeded():
    events = [
        'job.registered',
        'attempt.started',
        'attempt.timeout',
        'reconcile.found',
    ]
    assert fold(events) == 'succeeded'


def test_reconcile_not_found_returns_to_pending():
    events = [
        'job.registered',
        'attempt.started',
        'attempt.timeout',
        'reconcile.not_found',
    ]
    assert fold(events) == 'pending'


def test_retry_matched_reopens_failed_row():
    events = [
        'job.registered',
        'attempt.started',
        'budget.exhausted',
        'retry.matched',
    ]
    assert fold(events) == 'pending'


def test_bookkeeping_events_do_not_change_status():
    events = [
        'job.registered',
        'attempt.started',
        'attempt.timeout',
        'reconcile.lookup',
        'reconcile.unavailable',
    ]
    assert fold(events) == 'ambiguous'
