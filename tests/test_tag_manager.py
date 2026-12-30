"""Tests for TagManager.asset parsing."""

from __future__ import annotations

from pathlib import Path

import pytest

from unity_cli.hub import project

TAG_MANAGER = """%YAML 1.1
%TAG !u! tag:unity3d.com,2011:
--- !u!78 &1
TagManager:
  serializedVersion: 2
  tags:
  - Enemy
  layers:
  - Default
  - {empty}
  m_SortingLayers:
{layers}  m_RenderingLayers:
  - Light Layer 1
"""


@pytest.mark.parametrize(
    "names", [["Default"], ["Default", "BG"], ["BG", "Default", "UI Front"], ["Default", "", "BG"]]
)
def test_all_sorting_layers_are_returned(tmp_path: Path, names: list[str]) -> None:
    layers = "".join(f"  - name: {n}\n    uniqueID: {i}\n    locked: 0\n" for i, n in enumerate(names))
    settings_dir = tmp_path / "ProjectSettings"
    settings_dir.mkdir()
    (settings_dir / "TagManager.asset").write_text(TAG_MANAGER.format(layers=layers, empty=""), encoding="utf-8")

    assert project.TagLayerSettings.from_file(tmp_path).sorting_layers == names
