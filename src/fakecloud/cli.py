import typer

app = typer.Typer(help='Simulated cloud API with injectable failures.')


def main() -> None:
    app()
