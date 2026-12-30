"""Tests for the scripts printed by `u completion`."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from unity_cli.cli.app import app

BIN_DIR = Path(sys.executable).parent


def _script(shell: str) -> str:
    result = CliRunner().invoke(app, ["completion", "-s", shell])
    assert result.exit_code == 0
    return result.stdout


@pytest.mark.skipif(not shutil.which("bash") or not (BIN_DIR / "u").exists(), reason="needs bash and an installed u")
@pytest.mark.parametrize("command", ["u", "unity-cli"])
def test_bash_completes_subcommands(command: str) -> None:
    probe = f'COMP_WORDS=({command} co); COMP_CWORD=1; _unity_cli {command}; echo "${{COMPREPLY[@]}}"'
    env = {**os.environ, "PATH": f"{BIN_DIR}{os.pathsep}{os.environ['PATH']}"}

    result = subprocess.run(["bash", "-c", _script("bash") + probe], capture_output=True, text=True, env=env)

    assert {"completion", "console", "component", "config"} <= set(result.stdout.split()), result.stderr


@pytest.mark.skipif(not (BIN_DIR / "u").exists(), reason="needs an installed u")
def test_fish_arguments_command_prints_candidates() -> None:
    # The part fish runs for the candidates, with (commandline -cp) already substituted
    script = _script("fish")
    start = script.index("(env ") + 1
    command = script[start : script.index(' u)"', start) + 2].replace("(commandline -cp)", "'u co'")
    env = {**os.environ, "PATH": f"{BIN_DIR}{os.pathsep}{os.environ['PATH']}"}

    result = subprocess.run(command, shell=True, capture_output=True, text=True, env=env)

    assert "console" in result.stdout


def test_powershell_passes_word_to_complete() -> None:
    assert "$env:_TYPER_COMPLETE_WORD_TO_COMPLETE = $wordToComplete" in _script("powershell")
