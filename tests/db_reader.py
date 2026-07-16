import contextlib
import sqlite3
from pathlib import Path


def read_rows(state_file: Path, table: str) -> list[dict]:
    with contextlib.closing(sqlite3.connect(state_file)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(f'SELECT * FROM {table}').fetchall()
    return [dict(row) for row in rows]


def read_jobs(state_file: Path) -> list[dict]:
    return read_rows(state_file, 'jobs')


def read_events(state_file: Path) -> list[dict]:
    return read_rows(state_file, 'events')


def read_runs(state_file: Path) -> list[dict]:
    return read_rows(state_file, 'runs')


def read_meta(state_file: Path) -> dict:
    rows = read_rows(state_file, 'meta')
    assert len(rows) == 1
    return rows[0]
