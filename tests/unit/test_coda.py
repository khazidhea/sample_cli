from automation_cli.engine.report import RunReport
from automation_cli.render.coda import coda_line
from automation_cli.state.models import Job

PAYLOAD = '{"image":"ubuntu-24.04","name":"web-01","region":"eu-west-1","type":"c5.large"}'


def job(name, status, instance_id=None, reason=None) -> Job:
    ids = {'op_id': f'op_{name}', 'hash': f'hash_{name}', 'key': f'key_{name}'}
    when = {'updated_at': '2026-07-17T00:00:00Z'}
    outcome = {'status': status, 'instance_id': instance_id, 'reason': reason}
    return Job(name=name, payload=PAYLOAD, **ids, **when, **outcome)


def fleet(count: int) -> tuple[Job, ...]:
    names = [f'web-{index}' for index in range(count)]
    return tuple(job(name, 'succeeded', f'i-{name}') for name in names)


def bare(report: RunReport) -> str:
    return coda_line(report, painted=False)


def test_lone_success_earns_the_long_form():
    report = RunReport(summary={}, driven=(job('web-01', 'succeeded', 'i-0f3a9c'),))
    assert bare(report) == '✔ web-01   c5.large · eu-west-1 · i-0f3a9c'


def test_small_batch_lists_every_name():
    report = RunReport(summary={}, driven=fleet(2))
    assert bare(report) == '✔ web-0  i-web-0   ✔ web-1  i-web-1'


def test_big_batch_collapses_to_a_count():
    report = RunReport(summary={}, driven=fleet(9))
    assert bare(report) == '✔ 9 provisioned'


def test_failures_carry_their_reason():
    rows = (job('gpu-01', 'failed', reason='invalid_input: unknown type'),)
    report = RunReport(summary={}, driven=rows)
    assert bare(report) == '✖ gpu-01  invalid_input: unknown type'


def test_all_skipped_says_nothing_to_do():
    report = RunReport(summary={}, driven=(), skips=('web-01', 'db-01', 'cache-01'))
    assert bare(report) == '⊘ all 3 jobs already provisioned — nothing to do'


def test_skips_next_to_new_work_stay_named():
    rows = (job('gpu-01', 'succeeded', 'i-9'),)
    report = RunReport(summary={}, driven=rows, skips=('web-02', 'web-03'))
    assert bare(report) == '⊘ web-02, web-03 skipped   ✔ gpu-01   c5.large · eu-west-1 · i-9'


def test_parked_jobs_stay_a_question_not_a_failure():
    report = RunReport(summary={}, driven=(job('node-11', 'ambiguous'),))
    assert bare(report) == '? node-11 outcome unknown'


def test_painted_coda_wears_the_playbook_tones():
    report = RunReport(summary={}, driven=(), skips=('web-01',))
    line = coda_line(report, painted=True)
    assert line.startswith('\x1b[95m')
    assert line.endswith('\x1b[0m')
