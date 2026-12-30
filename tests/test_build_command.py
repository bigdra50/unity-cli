"""Tests for the `build run` command's exit code."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from unity_cli.cli.app import app
from unity_cli.cli.exit_codes import ExitCode


@pytest.mark.parametrize("args", [["--json"], []])
@pytest.mark.parametrize(
    ("build_result", "expected"),
    [("Succeeded", ExitCode.SUCCESS), ("Failed", ExitCode.OPERATION_ERROR), ("Cancelled", ExitCode.OPERATION_ERROR)],
)
def test_exit_code_follows_build_result(args: list[str], build_result: str, expected: ExitCode) -> None:
    with patch("unity_cli.api.build.BuildAPI.build", return_value={"result": build_result}):
        result = CliRunner().invoke(app, ["build", "run", *args])

    assert result.exit_code == expected
    if args:
        assert json.loads(result.stdout)["result"] == build_result
