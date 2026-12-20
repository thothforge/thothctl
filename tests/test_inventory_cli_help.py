"""Regression test: `thothctl inventory --help` must load without errors."""

import logging

from click.testing import CliRunner

from thothctl.commands.inventory.cli import cli


def test_inventory_help_loads_all_subcommands(caplog):
    with caplog.at_level(logging.ERROR):
        result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0, result.output
    assert "iac" in result.output
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert "Error importing module" not in result.output
