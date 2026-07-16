import io
import json
import re
from datetime import UTC, datetime

from automation_cli.obs.stream import EventStream
from automation_cli.render import paint
from automation_cli.render.summary_out import emit_summary

ANSI = re.compile(r'\x1b\[[0-9;]*m')


class TtySink(io.StringIO):
    def isatty(self) -> bool:
        return True


class FrozenClock:
    def now(self) -> datetime:
        return datetime(2026, 7, 17, tzinfo=UTC)


def emit_into(sink) -> str:
    stream = EventStream(clock=FrozenClock(), sink=sink, run_id='r_test')
    stream.emit('job.accepted', job='web-01')
    return sink.getvalue()


def test_pipe_sink_gets_bare_json():
    line = emit_into(io.StringIO())
    assert '\x1b[' not in line
    assert json.loads(line)['event'] == 'job.accepted'


def test_tty_sink_paints_without_changing_the_json():
    line = emit_into(TtySink())
    stripped = ANSI.sub('', line)
    bare = emit_into(io.StringIO())
    assert '\x1b[' in line
    assert json.loads(stripped) == json.loads(bare)


def test_alarm_levels_paint_the_whole_line():
    sink = TtySink()
    stream = EventStream(clock=FrozenClock(), sink=sink, run_id='r_test')
    stream.emit('attempt.gave_up', level='error')
    assert sink.getvalue().startswith('\x1b[31m')


def test_no_color_wins_over_a_tty(monkeypatch):
    monkeypatch.setenv('NO_COLOR', '1')
    assert not paint.wants_color(TtySink())
    assert '\x1b[' not in emit_into(TtySink())


def test_summary_stays_bare_off_tty(capsys):
    emit_summary({'succeeded': 3, 'failed': 0}, output='text')
    assert capsys.readouterr().out == '3 succeeded · 0 failed\n'
