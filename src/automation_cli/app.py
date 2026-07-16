import typer

from automation_cli.cli.status_cmd import status
from automation_cli.cli.submit_cmd import submit

app = typer.Typer(help='Batch provisioning client for fakecloud.')
app.command()(submit)
app.command()(status)


@app.callback()
def cli() -> None:
    """Batch provisioning client for fakecloud."""


def main() -> None:
    app()
