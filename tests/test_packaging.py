from automation_cli.app import app as cli_app
from fakecloud.cli import app as server_app


def test_entry_points_are_typer_apps():
    assert cli_app.info.help
    assert server_app.info.help
