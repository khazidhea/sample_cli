import typer

from automation_cli.cli.submit_cmd import submit

app = typer.Typer(help='Batch provisioning client for fakecloud.')
app.command()(submit)


@app.callback()
def cli() -> None:
    """Batch provisioning client for fakecloud."""


def main() -> None:
    app()
