"""Output formatting utilities for Unity CLI.

Supports three modes:
  - PRETTY: Rich-based colored output (TTY default)
  - PLAIN: Tab-separated, no ANSI escapes (pipe default)
  - JSON: Machine-readable JSON

Mode resolution priority:
  per-command --json > --pretty/--no-pretty > UNITY_CLI_JSON > UNITY_CLI_NO_PRETTY/NO_COLOR > isatty()
"""

from __future__ import annotations

import enum
import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.text import Text

console = Console()
err_console = Console(stderr=True)

# Falsy values for env var boolean checks (matches Click's BoolParamType)
_ENV_FALSY = {"", "0", "false", "f", "no", "n", "off"}


# =============================================================================
# Output Mode
# =============================================================================


class OutputMode(enum.Enum):
    PRETTY = "pretty"
    PLAIN = "plain"
    JSON = "json"


@dataclass(frozen=True)
class OutputConfig:
    mode: OutputMode

    @property
    def is_json(self) -> bool:
        return self.mode is OutputMode.JSON

    @property
    def is_plain(self) -> bool:
        return self.mode is OutputMode.PLAIN

    @property
    def is_pretty(self) -> bool:
        return self.mode is OutputMode.PRETTY


def resolve_output_mode(
    pretty_flag: bool | None = None,
) -> OutputMode:
    """Determine output mode from flags, environment, and TTY detection.

    Priority: --pretty/--no-pretty > env vars > isatty()

    Note: per-command --json is handled separately in _should_json().
    UNITY_CLI_JSON env var is checked here for global default.
    """
    if pretty_flag is True:
        return OutputMode.PRETTY
    if pretty_flag is False:
        return OutputMode.PLAIN

    # Environment variables (falsy values match Click's BoolParamType)
    if os.environ.get("UNITY_CLI_JSON", "").strip().lower() not in _ENV_FALSY:
        return OutputMode.JSON
    if os.environ.get("UNITY_CLI_NO_PRETTY", "").strip().lower() not in _ENV_FALSY:
        return OutputMode.PLAIN
    if os.environ.get("NO_COLOR") is not None:
        return OutputMode.PLAIN

    # TTY detection
    if sys.stdout.isatty():
        return OutputMode.PRETTY
    return OutputMode.PLAIN


_current_mode: OutputMode = OutputMode.PRETTY
_quiet: bool = False


def set_quiet(quiet: bool) -> None:
    """Enable or disable quiet mode (suppresses print_success)."""
    global _quiet
    _quiet = quiet


def is_quiet() -> bool:
    """Return True when quiet mode is active."""
    return _quiet


def configure_output(mode: OutputMode) -> None:
    """Reconfigure module-level consoles based on output mode."""
    global console, err_console, _current_mode
    _current_mode = mode

    if mode is OutputMode.PLAIN or mode is OutputMode.JSON:
        console = Console(highlight=False, no_color=True, soft_wrap=True)
        err_console = Console(stderr=True, highlight=False, no_color=True, soft_wrap=True)
    else:
        console = Console()
        err_console = Console(stderr=True)


def get_output_mode() -> OutputMode:
    """Return the current output mode."""
    return _current_mode


def is_no_color() -> bool:
    """Return True when output should have no color/markup (PLAIN or JSON)."""
    return console.no_color


def get_console() -> Console:
    """Return the current stdout console (always up-to-date after configure_output)."""
    return console


def get_err_console() -> Console:
    """Return the current stderr console (always up-to-date after configure_output)."""
    return err_console


# =============================================================================
# Plain-text helpers
# =============================================================================


def print_line(text: str) -> None:
    """Print a line, stripping Rich markup in non-PRETTY mode.

    Uses Rich's own markup parser to avoid stripping legitimate bracket
    content like ``[ERROR]`` or ``[Physics]`` from server data.
    """
    if console.no_color:
        print(Text.from_markup(text).plain)
    else:
        console.print(text)


def print_verbatim(text: str) -> None:
    """Print text from outside the CLI (e.g. log messages) without interpreting Rich markup or emoji codes."""
    if console.no_color:
        print(Text(text).plain)  # Text drops control characters such as the CR of CRLF
    else:
        console.print(text, markup=False, emoji=False, soft_wrap=True)


def print_plain_item(value: str) -> None:
    """Print a single sanitized value per line for pipe-friendly list output."""
    print(sanitize_tsv(str(value)))


def sanitize_tsv(value: str) -> str:
    """Replace control characters to prevent TSV parse breakage and terminal injection."""
    # Replace common whitespace control chars with space, strip all other C0 controls
    result = value.replace("\t", " ").replace("\n", " ").replace("\r", " ")
    # Remove remaining C0 control characters (0x00-0x1F except already handled) and DEL (0x7F)
    return result.translate(str.maketrans("", "", "".join(chr(c) for c in range(0x20) if chr(c) not in " ") + "\x7f"))


# Keep alias for backward compatibility
_sanitize_tsv = sanitize_tsv


def print_plain_table(
    headers: list[str],
    rows: list[list[str]],
    title: str | None = None,
    header: bool = True,
) -> None:
    """Print a tab-separated table for pipe-friendly output."""
    if title:
        print(title)
    if header:
        print("\t".join(headers))
    for row in rows:
        print("\t".join(sanitize_tsv("" if cell is None else str(cell)) for cell in row))


# Keep alias for backward compatibility
_print_plain_table = print_plain_table


def filter_fields(data: Any, fields: list[str] | None) -> Any:
    """Filter data to include only specified fields.

    Args:
        data: Dict, list of dicts, or other data
        fields: Field names to include. None or empty returns all.

    Returns:
        Filtered data with only specified fields.
    """
    if not fields:
        return data

    # Convert to set for O(1) lookup
    fields_set = set(fields)

    if isinstance(data, dict):
        return {k: v for k, v in data.items() if k in fields_set}
    if isinstance(data, list):
        # Reuse the same set for all items
        return [_filter_dict(item, fields_set) for item in data]
    return data


def _filter_dict(item: Any, fields_set: set[str]) -> Any:
    """Internal helper to filter a single item with pre-computed set."""
    if isinstance(item, dict):
        return {k: v for k, v in item.items() if k in fields_set}
    return item


def print_json(data: Any, fields: list[str] | None = None) -> None:
    """Print data as JSON with optional field filtering.

    Args:
        data: Data to output
        fields: Fields to include (None for all)
    """
    filtered = filter_fields(data, fields)
    if console.no_color:
        print(json.dumps(filtered, ensure_ascii=False, indent=2))
    else:
        console.print_json(json.dumps(filtered, ensure_ascii=False))


def print_error(message: str, code: str | None = None) -> None:
    """Print error message to stderr.

    Args:
        message: Error message (will be escaped to prevent markup injection)
        code: Optional error code
    """
    if err_console.no_color:
        print(f"Error: {message}", file=sys.stderr)
        if code:
            print(f"Code: {code}", file=sys.stderr)
        return

    text = Text()
    text.append("Error: ", style="bold red")
    text.append(escape(message))  # Escape untrusted content
    err_console.print(text)

    if code:
        code_text = Text()
        code_text.append("Code: ", style="dim")
        code_text.append(escape(code), style="yellow")  # Escape untrusted content
        err_console.print(code_text)


def print_validation_error(message: str, help_command: str) -> None:
    """Print validation error with --help guidance.

    Args:
        message: Error message
        help_command: Command to show help for (e.g., "u scene load")
    """
    print_error(f"{message}. Run '{help_command} --help' for usage.")


def print_success(message: str) -> None:
    """Print success message. Suppressed when quiet mode is active."""
    if _quiet:
        return

    if console.no_color:
        print(message)
        return

    text = Text()
    text.append("[OK] ", style="bold green")
    text.append(message)
    console.print(text)


def print_warning(message: str) -> None:
    """Print warning message.

    Args:
        message: Warning message
    """
    if console.no_color:
        print(f"[WARN] {message}")
        return

    text = Text()
    text.append("[WARN] ", style="bold yellow")
    text.append(message)
    console.print(text)


def print_info(message: str) -> None:
    """Print info message.

    Args:
        message: Info message
    """
    if console.no_color:
        print(f"[INFO] {message}")
        return

    text = Text()
    text.append("[INFO] ", style="bold blue")
    text.append(message)
    console.print(text)


def print_instances_table(instances: list[dict[str, Any]]) -> None:
    """Print Unity instances as a formatted table."""
    if not instances:
        print_line("No Unity instances connected")
        return

    project_names = [inst.get("project_name", "") for inst in instances]
    has_duplicates = len(project_names) != len(set(project_names))

    if console.no_color:
        _print_instances_plain(instances, has_duplicates)
    else:
        _print_instances_rich(instances, has_duplicates)


def _format_status(inst: dict[str, Any]) -> str:
    """Format status with optional detail (e.g. 'busy (compiling)')."""
    status = inst.get("status", "unknown")
    detail = inst.get("status_detail")
    return f"{status} ({detail})" if detail else status


def _print_instances_plain(instances: list[dict[str, Any]], has_duplicates: bool) -> None:
    cwd = os.getcwd()
    headers = ["#", "Project"]
    if has_duplicates:
        headers.append("Path")
    headers.extend(["Version", "Status", "Default"])

    rows: list[list[str]] = []
    for inst in instances:
        row: list[str] = [
            str(inst.get("ref_id", "")),
            inst.get("project_name", inst.get("instance_id", "Unknown")),
        ]
        if has_duplicates:
            row.append(os.path.relpath(inst.get("instance_id", ""), cwd))
        row.extend(
            [
                inst.get("unity_version", "Unknown"),
                _format_status(inst),
                "*" if inst.get("is_default") else "",
            ]
        )
        rows.append(row)
    _print_plain_table(headers, rows, f"Connected Instances ({len(instances)})")


_STATUS_STYLES: dict[str, str] = {
    "ready": "green",
    "busy": "yellow",
    "reloading": "magenta",
    "disconnected": "red",
}


def _print_instances_rich(instances: list[dict[str, Any]], has_duplicates: bool) -> None:
    cwd = os.getcwd()
    table = Table(title=f"Connected Instances ({len(instances)})")
    table.add_column("#", style="dim", justify="right", no_wrap=True)
    table.add_column("Project", style="cyan", no_wrap=True)
    if has_duplicates:
        table.add_column("Path (-i)", style="dim")
    table.add_column("Unity Version", style="green")
    table.add_column("Status", style="yellow")
    table.add_column("Default", justify="center")

    for inst in instances:
        status = inst.get("status", "unknown")
        display_status = _format_status(inst)
        row_items: list[str | Text] = [
            str(inst.get("ref_id", "")),
            escape(inst.get("project_name", inst.get("instance_id", "Unknown"))),
        ]
        if has_duplicates:
            row_items.append(escape(os.path.relpath(inst.get("instance_id", ""), cwd)))
        row_items.extend(
            [
                escape(inst.get("unity_version", "Unknown")),
                Text(escape(display_status), style=_STATUS_STYLES.get(status.lower(), "dim")),
                "[green]*[/green]" if inst.get("is_default") else "",
            ]
        )
        table.add_row(*row_items)

    console.print(table)


def print_logs_table(logs: list[dict[str, Any]]) -> None:
    """Print console logs as a formatted table."""
    if not logs:
        print_line("No logs found")
        return

    if console.no_color:
        headers = ["Type", "Message"]
        rows: list[list[str]] = []
        for log in logs:
            log_type = log.get("type", "log").upper()
            message = log.get("message", "")
            if len(message) > 200:
                message = message[:197] + "..."
            rows.append([log_type, message])
        _print_plain_table(headers, rows, f"Console Logs ({len(logs)})")
        return

    table = Table(title=f"Console Logs ({len(logs)})")
    table.add_column("Type", style="bold", width=8)
    table.add_column("Message", overflow="fold")

    type_styles = {
        "error": "red",
        "exception": "red bold",
        "warning": "yellow",
        "log": "white",
        "assert": "magenta",
    }

    for log in logs:
        log_type = log.get("type", "log").lower()
        message = log.get("message", "")

        if len(message) > 200:
            message = message[:197] + "..."

        style = type_styles.get(log_type, "dim")
        table.add_row(
            Text(log_type.upper(), style=style),
            escape(message),
        )

    console.print(table)


def _format_hierarchy_row(
    item: dict[str, Any],
    show_components: bool,
    escape_fn: Callable[[str], str] | None = None,
) -> list[str]:
    """Build a single row for hierarchy table."""
    depth = item.get("depth", 0)
    indent = "  " * depth
    raw_name = f"{indent}{item.get('name', 'Unknown')}"
    name = escape_fn(raw_name) if escape_fn else raw_name
    row = [name, str(item.get("instanceID", "")), str(item.get("childCount", 0))]
    if show_components:
        components = item.get("components", [])
        parts = [escape_fn(str(c)) for c in components[:3]] if escape_fn else [str(c) for c in components[:3]]
        row.append(", ".join(parts) + ("..." if len(components) > 3 else ""))
    return row


def print_hierarchy_table(items: list[dict[str, Any]], show_components: bool = False) -> None:
    """Print scene hierarchy as a formatted table."""
    if not items:
        print_line("No GameObjects in hierarchy")
        return

    title = f"Scene Hierarchy ({len(items)} objects)"

    if console.no_color:
        headers = ["Name", "ID", "Children"]
        if show_components:
            headers.append("Components")
        rows = [_format_hierarchy_row(item, show_components) for item in items]
        _print_plain_table(headers, rows, title)
        return

    table = Table(title=title)
    table.add_column("Name", style="cyan")
    table.add_column("ID", style="dim", justify="right")
    table.add_column("Children", justify="center")
    if show_components:
        table.add_column("Components", style="green")
    for item in items:
        table.add_row(*_format_hierarchy_row(item, show_components, escape))
    console.print(table)


def print_components_table(components: list[dict[str, Any]]) -> None:
    """Print component list as a formatted table."""
    if not components:
        print_line("No components found")
        return

    if console.no_color:
        headers = ["Type", "ID"]
        rows: list[list[str]] = []
        for comp in components:
            comp_type = comp.get("typeName", comp.get("type", "Unknown"))
            instance_id = str(comp.get("instanceID", ""))
            rows.append([comp_type, instance_id])
        _print_plain_table(headers, rows, f"Components ({len(components)})")
        return

    table = Table(title=f"Components ({len(components)})")
    table.add_column("Type", style="cyan")
    table.add_column("ID", style="dim", justify="right")

    for comp in components:
        comp_type = escape(comp.get("typeName", comp.get("type", "Unknown")))
        instance_id = str(comp.get("instanceID", ""))

        table.add_row(comp_type, instance_id)

    console.print(table)


def _format_duration(duration: Any) -> str:
    return f"{duration:.3f}s" if isinstance(duration, float) else str(duration)


_TEST_RESULT_STYLES: dict[str, str] = {
    "Passed": "green",
    "Failed": "red",
    "Skipped": "yellow",
    "Inconclusive": "magenta",
}


def print_test_results_table(results: list[dict[str, Any]]) -> None:
    """Print test results as a formatted table."""
    if not results:
        print_line("No test results")
        return

    counts = {s: sum(1 for r in results if r.get("result") == s) for s in ("Passed", "Failed", "Skipped")}
    title = f"Test Results (Passed: {counts['Passed']}, Failed: {counts['Failed']}, Skipped: {counts['Skipped']})"

    if console.no_color:
        rows = [
            [t.get("name", "Unknown"), t.get("result", "Unknown"), _format_duration(t.get("duration", 0))]
            for t in results
        ]
        _print_plain_table(["Test", "Result", "Duration"], rows, title)
        return

    table = Table(title=title)
    table.add_column("Test", style="cyan", overflow="fold")
    table.add_column("Result", justify="center")
    table.add_column("Duration", justify="right")
    for test in results:
        result = test.get("result", "Unknown")
        table.add_row(
            escape(test.get("name", "Unknown")),
            Text(escape(result), style=_TEST_RESULT_STYLES.get(result, "dim")),
            _format_duration(test.get("duration", 0)),
        )
    console.print(table)


def print_key_value(data: dict[str, Any], title: str | None = None) -> None:
    """Print dict as key-value pairs."""
    if console.no_color:
        for key, value in data.items():
            print(f"{sanitize_tsv(str(key))}\t{sanitize_tsv(str(value))}")
        return

    if title:
        console.print(f"[bold]{escape(title)}[/bold]")

    for key, value in data.items():
        console.print(f"  [cyan]{escape(str(key))}:[/cyan] {escape(str(value))}")
