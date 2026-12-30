"""Tests for `console get` output of messages that look like Rich markup."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
import typer

from unity_cli.cli.commands.console import _parse_level, _print_console_entries
from unity_cli.cli.exit_codes import ExitCode
from unity_cli.cli.output import OutputMode, configure_output

MESSAGE = r"[info] items[i] = [/Assets/foo] [bold]x[/bold] \[red] \[0-9]+ :warning: C:\dir" + "\\"


@pytest.fixture(params=[OutputMode.PLAIN, OutputMode.PRETTY])
def _mode(request: pytest.FixtureRequest) -> Iterator[None]:
    configure_output(request.param)
    yield
    configure_output(OutputMode.PRETTY)


@pytest.mark.usefixtures("_mode")
def test_message_and_stacktrace_are_printed_verbatim(capsys: pytest.CaptureFixture[str]) -> None:
    entry = {"timestamp": "12:00:00", "type": "log", "message": MESSAGE, "stackTrace": "at Foo[T] () [/a]\\\\"}

    _print_console_entries([entry], include_stacktrace=True)

    assert capsys.readouterr().out.splitlines() == [f"12:00:00 log {MESSAGE}", "  at Foo[T] () [/a]\\\\"]


def test_piped_output_drops_carriage_returns(capsys: pytest.CaptureFixture[str]) -> None:
    configure_output(OutputMode.PLAIN)
    try:
        _print_console_entries([{"message": "x", "stackTrace": "at A ()\r\nat B ()"}], include_stacktrace=True)
    finally:
        configure_output(OutputMode.PRETTY)

    assert capsys.readouterr().out == " log x\n  at A ()\n  at B ()\n"


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        ("E,W", ["error", "warning"]),
        ("e,x", ["error", "exception"]),
        ("+E+X", ["error", "exception"]),
        ("+W", ["warning"]),
        ("X", ["exception"]),
    ],
)
def test_level_selects_the_given_types(level: str, expected: list[str]) -> None:
    assert _parse_level(level) == expected


@pytest.mark.parametrize("level", ["Q", "E,Q", "+", "EW", ","])
def test_unknown_level_is_rejected(level: str) -> None:
    with pytest.raises(typer.Exit) as error:
        _parse_level(level)
    assert error.value.exit_code == ExitCode.USAGE_ERROR
