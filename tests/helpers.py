import json
from dataclasses import dataclass

from typer.testing import CliRunner

from automation_cli.app import app

SEED = 42

_runner = CliRunner()


@dataclass
class CliResult:
    exit_code: int
    stdout: str
    stderr: str
    stderr_events: list[dict]

    def summary(self) -> dict:
        return json.loads(self.stdout)

    @property
    def stdout_and_stderr(self) -> str:
        return self.stdout + self.stderr


def run_cli(args: list[str], env: dict[str, str] | None = None) -> CliResult:
    outcome = _runner.invoke(app, args, env=env)
    return CliResult(
        exit_code=outcome.exit_code,
        stdout=outcome.stdout,
        stderr=outcome.stderr,
        stderr_events=_parse_events(outcome.stderr),
    )


def _parse_events(stderr: str) -> list[dict]:
    lines = stderr.splitlines()
    return [json.loads(line) for line in lines if line.startswith('{')]
