from pathlib import Path

import typer

from automation_cli.input.batch_check import check_batch

_USAGE_EXIT = 2


def usage_error(message: str) -> typer.Exit:
    """Report a usage error: nothing submitted, nothing written."""
    typer.echo(f'error: {message}', err=True)
    return typer.Exit(_USAGE_EXIT)


def ensure_valid_usage(
    has_input: bool,
    inline_flags: tuple[str | None, ...],
    force: bool,
) -> None:
    """Reject invalid flag combinations before anything is opened."""
    given = [flag for flag in inline_flags if flag is not None]
    if has_input and given:
        raise usage_error(
            '--input is mutually exclusive with the inline-job flags',
        )
    if has_input and force:
        raise usage_error(
            '--force with --input is a usage error: forcing is a '
            'per-job decision',
        )
    if not has_input and len(given) < len(inline_flags):
        raise usage_error(
            '--name, --type, --region and --image are all required '
            'together when --input is absent',
        )


def load_batch(path: Path) -> list[dict]:
    """Validate the whole file; exit 2 with every problem at once."""
    if not path.exists():
        typer.echo(f'error: {path}: no such file', err=True)
        raise typer.Exit(_USAGE_EXIT)
    report = check_batch(path)
    if report.errors:
        for line_error in report.errors:
            typer.echo(
                f'error: {path.name}:{line_error.line}: '
                f'{line_error.message}',
                err=True,
            )
        typer.echo(
            f'input rejected — 0 of {report.total} jobs submitted',
            err=True,
        )
        raise typer.Exit(_USAGE_EXIT)
    return report.jobs
