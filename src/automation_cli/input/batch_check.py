import json
from dataclasses import dataclass, field
from pathlib import Path

from automation_cli.core.hashing import payload_hash

REQUIRED_FIELDS = ('name', 'type', 'region', 'image')


@dataclass(frozen=True)
class LineError:
    line: int
    message: str


@dataclass
class BatchReport:
    """All-or-nothing validation outcome for one JSONL file."""

    jobs: list[dict] = field(default_factory=list)
    errors: list[LineError] = field(default_factory=list)
    total: int = 0


def check_batch(path: Path) -> BatchReport:
    """Validate the entire file before job one is registered.

    Reports every problem at once — line syntax, required fields,
    and the cross-line name-identity rule (one name may recur only
    with an identical payload).
    """
    report = BatchReport()
    lines = path.read_text().splitlines()
    for line_no, line in enumerate(lines, start=1):
        if line.strip():
            report.total += 1
            _check_line(report, line_no, line)
    _check_name_identity(report)
    if report.errors:
        report.jobs = []
    return report


def _check_line(report: BatchReport, line_no: int, line: str) -> None:
    try:
        payload = json.loads(line)
    except json.JSONDecodeError as decode_error:
        report.errors.append(LineError(
            line=line_no,
            message=f'invalid JSON: {decode_error.msg}',
        ))
        return
    missing = [name for name in REQUIRED_FIELDS if name not in payload]
    if missing:
        fields = ', '.join(f'"{name}"' for name in missing)
        report.errors.append(LineError(
            line=line_no,
            message=f'missing required field {fields}',
        ))
        return
    report.jobs.append(payload)


def _check_name_identity(report: BatchReport) -> None:
    seen: dict[str, str] = {}
    for job in report.jobs:
        name = job['name']
        digest = payload_hash(job)
        known = seen.setdefault(name, digest)
        if known != digest:
            report.errors.append(LineError(
                line=0,
                message=(
                    f'name "{name}" carries two different payloads — '
                    'the name is the logical-job identity'
                ),
            ))
