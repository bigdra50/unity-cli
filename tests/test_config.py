"""Tests for unity_cli/config.py and the `config` commands."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from unity_cli.cli.app import app
from unity_cli.config import CONFIG_FILE_NAME, UnityCLIConfig


class TestToToml:
    @pytest.mark.parametrize(
        "instance",
        [None, "/Users/dev/MyGame", "C:\\Users\\dev\\MyGame", 'odd "quoted" name', "/プロジェクト"],
    )
    def test_round_trips_through_load(self, tmp_path: Path, instance: str | None) -> None:
        expected = UnityCLIConfig(relay_port=7000, instance=instance)
        path = tmp_path / CONFIG_FILE_NAME
        path.write_text(expected.to_toml(), encoding="utf-8")

        assert UnityCLIConfig.load(path) == expected


class TestConfigInit:
    def test_edited_port_takes_effect(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        assert CliRunner().invoke(app, ["config", "init"]).exit_code == 0
        path = tmp_path / CONFIG_FILE_NAME
        text = path.read_text(encoding="utf-8")
        tomllib.loads(text)
        path.write_text(text.replace("relay_port = 6500", "relay_port = 7000"), encoding="utf-8")

        result = CliRunner().invoke(app, ["config", "show"])

        assert "7000" in result.output


class TestLoadBrokenFile:
    def test_warns_on_stderr_and_uses_defaults(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        path = tmp_path / CONFIG_FILE_NAME
        path.write_text("relay_port = 7000\ninstance = # not set\n", encoding="utf-8")

        config = UnityCLIConfig.load(path)

        captured = capsys.readouterr()
        assert config == UnityCLIConfig()
        assert str(path) in captured.err
        assert captured.out == ""
