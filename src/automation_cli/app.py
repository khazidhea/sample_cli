import typer

app = typer.Typer(help='Batch provisioning client for fakecloud.')


def main() -> None:
    app()
