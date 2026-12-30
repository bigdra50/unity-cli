"""Tests for how CLI commands call the API and present its results."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from unity_cli.cli.app import app
from unity_cli.cli.exit_codes import ExitCode
from unity_cli.cli.helpers import absolute_output_path
from unity_cli.cli.output import OutputMode, configure_output
from unity_cli.hub.project import BuildSettings


@pytest.fixture
def client() -> Iterator[MagicMock]:
    with patch("unity_cli.client.UnityClient") as cls:
        yield cls.return_value
    configure_output(OutputMode.PRETTY)


@pytest.mark.parametrize(
    ("final", "exit_code"),
    [
        ({"running": False, "message": "Test run was stale and has been reset"}, ExitCode.TEST_FAILURE),
        ({"running": False, "passed": 1, "failed": 0}, 0),
    ],
)
def test_tests_run_fails_without_results(client: MagicMock, final: dict[str, object], exit_code: int) -> None:
    client.tests.status.return_value = final
    with patch("time.sleep"):
        result = CliRunner().invoke(app, ["tests", "run", "edit"])
    assert result.exit_code == exit_code


@pytest.mark.parametrize("name", ["item[red]", "foo[/x]", "a\\[b]"])
@pytest.mark.parametrize("mode", ["--pretty", "--no-pretty"])
def test_uitree_names_are_printed_verbatim(client: MagicMock, name: str, mode: str) -> None:
    element = {"ref": "ref_1", "type": "Label", "name": name, "classes": [], "path": f"/{name}"}
    client.uitree.query.return_value = {"matches": [element], "count": 1}
    client.uitree.inspect.return_value = element
    client.uitree.dump.return_value = {"panel": "P", "elementCount": 1, "tree": f'Label "{name}"'}

    for args in (["query", "-p", "P"], ["inspect", "ref_1"], ["dump", "-p", "P"]):
        result = CliRunner().invoke(app, [mode, "uitree", *args])
        assert result.exit_code == 0, result.exception
        assert name in result.stdout


def test_output_paths_are_relative_to_the_shell(
    client: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    CliRunner().invoke(app, ["screenshot", "-s", "scene", "-p", "./out.png"])
    CliRunner().invoke(app, ["screenshot", "--burst", "-o", "frames"])
    CliRunner().invoke(app, ["recorder", "start", "-o", "rec"])

    cwd = os.getcwd()
    assert client.screenshot.capture.call_args.kwargs["path"] == os.path.join(cwd, "out.png")
    assert client.screenshot.burst.call_args.kwargs["output_dir"] == os.path.join(cwd, "frames")
    assert client.recorder.start.call_args.kwargs["output_dir"] == os.path.join(cwd, "rec")


def test_windows_path_is_sent_unchanged(client: MagicMock) -> None:
    CliRunner().invoke(app, ["screenshot", "-s", "scene", "-p", r"C:\x\y.png"])

    assert client.screenshot.capture.call_args.kwargs["path"] == r"C:\x\y.png"


def test_uitree_query_prints_no_markup(client: MagicMock) -> None:
    layout = {"x": 0, "y": 0, "width": 1, "height": 1}
    element = {"ref": "ref_1", "type": "Label", "name": "a", "path": "root > a", "layout": layout}
    client.uitree.query.return_value = {"matches": [element], "count": 1}

    result = CliRunner().invoke(app, ["--pretty", "uitree", "query", "-p", "P"])

    assert "    path: root > a\n" in result.stdout
    assert "[dim]" not in result.stdout


def test_build_scene_paths_keep_spaces(tmp_path: Path) -> None:
    settings = tmp_path / "ProjectSettings" / "EditorBuildSettings.asset"
    settings.parent.mkdir()
    settings.write_text(
        "EditorBuildSettings:\n  m_Scenes:\n"
        "  - enabled: 1\n    path: Assets/My Scene.unity\n    guid: 1\n"
        '  - enabled: 0\n    path: "Assets/\\u65E5.unity"\n    guid: 2\n'
        "  - enabled: 1\n    path: 'Assets/It''s.unity'\n    guid: 3\n"
        "  - enabled: 1\n    path: Assets/No Guid.unity\n"
        "  - enabled: 1\n    path: Assets/A Long Folder/Second\n      Part.unity\n    guid: 4\n"
        '  - enabled: 1\n    path: "Assets/\\xE9 \\U0001F600\\uD83D\\uDE00.unity"\n    guid: 5\n'
        "  - enabled: 1\n    path:\n      Assets/Next Line.unity\n    guid: 6\n"
        '  - enabled: 1\n    path: "Assets/Long\\\n      Name.unity"\n    guid: 7\n'
        '  - enabled: 1\n    path: "Assets/Back\\\\\n      slash.unity"\n    guid: 7\n'
        "  - enabled: 1\n    path: \n    guid: 8\n"
        "  - enabled: 1\n    path: Assets/Last.unity\n    guid: 9\n",
        encoding="utf-8",
    )

    scenes = BuildSettings.from_file(tmp_path).scenes

    assert [(s.path, s.enabled) for s in scenes] == [
        ("Assets/My Scene.unity", True),
        ("Assets/日.unity", False),
        ("Assets/It's.unity", True),
        ("Assets/No Guid.unity", True),
        ("Assets/A Long Folder/Second Part.unity", True),
        ("Assets/é 😀😀.unity", True),
        ("Assets/Next Line.unity", True),
        ("Assets/LongName.unity", True),
        ("Assets/Back\\ slash.unity", True),
        ("Assets/Last.unity", True),
    ]


@pytest.mark.skipif(os.name == "nt", reason="C:foo is relative to a drive on Windows")
@pytest.mark.parametrize(
    ("path", "absolute"),
    [("a:b.png", False), ("C:foo.png", False), ("out.png", False), ("C:\\out.png", True), ("/tmp/out.png", True)],
)
def test_output_path_is_made_absolute(path: str, absolute: bool) -> None:
    assert absolute_output_path(path) == (path if absolute else os.path.join(os.getcwd(), path))


@pytest.mark.parametrize(
    ("prompt", "routed"),
    [
        ("Please run:\ntests", True),
        ("fix\tUI", True),
        ("contests", False),
        (r"C:\proj\tests fail", True),
        (r"a\ntests", False),
        ("line\nnothing here", False),
    ],
)
@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_skill_hook_reads_words_after_escapes(tmp_path: Path, prompt: str, routed: bool) -> None:
    (tmp_path / "ProjectSettings").mkdir()
    (tmp_path / "ProjectSettings" / "ProjectVersion.txt").touch()
    hook = Path(__file__).parents[1] / ".claude" / "hooks" / "unity-skill-eval-hook.sh"
    run = subprocess.run(
        ["bash", str(hook)],
        input=json.dumps({"prompt": prompt}),
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert bool(run.stdout) == routed
