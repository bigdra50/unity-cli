"""Tests for `console get` output of messages that look like Rich markup."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from unity_cli.cli.commands.console import _print_console_entries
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
