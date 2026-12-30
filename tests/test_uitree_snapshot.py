"""Tests for unity_cli/api/uitree_snapshot.py"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from unity_cli.api.uitree_snapshot import SnapshotStore

SAMPLE_TREE: dict[str, Any] = {
    "tree": {
        "ref": "ref_1",
        "name": "Root",
        "type": "VisualElement",
        "classes": ["root"],
        "children": [
            {
                "ref": "ref_2",
                "name": "BtnStart",
                "type": "VisualElement",
                "classes": ["action-btn"],
                "children": [],
            },
            {
                "ref": "ref_3",
                "name": "TabHome",
                "type": "VisualElement",
                "classes": ["tab", "tab-active"],
                "children": [],
            },
        ],
    }
}


@pytest.fixture
def store(tmp_path: Path) -> SnapshotStore:
    return SnapshotStore(snapshot_dir=tmp_path / "snapshots")


class TestSaveLoad:
    def test_save_creates_file(self, store: SnapshotStore) -> None:
        path = store.save("baseline", SAMPLE_TREE)
        assert path.exists()

    def test_load_returns_saved_data(self, store: SnapshotStore) -> None:
        store.save("baseline", SAMPLE_TREE)
        result = store.load("baseline")
        assert result == SAMPLE_TREE

    def test_load_returns_none_when_missing(self, store: SnapshotStore) -> None:
        assert store.load("nonexistent") is None

    def test_invalid_name_raises(self, store: SnapshotStore) -> None:
        with pytest.raises(ValueError, match="Invalid snapshot name"):
            store.save("../escape", SAMPLE_TREE)


class TestDiff:
    def test_no_changes(self, store: SnapshotStore) -> None:
        store.save("baseline", SAMPLE_TREE)
        result = store.diff("baseline", SAMPLE_TREE)
        assert result["added"] == []
        assert result["removed"] == []
        assert result["changed"] == []

    def test_detects_class_change(self, store: SnapshotStore) -> None:
        store.save("baseline", SAMPLE_TREE)
        modified = {
            "tree": {
                **SAMPLE_TREE["tree"],
                "children": [
                    SAMPLE_TREE["tree"]["children"][0],
                    {
                        **SAMPLE_TREE["tree"]["children"][1],
                        "classes": ["tab"],  # tab-active removed
                    },
                ],
            }
        }
        result = store.diff("baseline", modified)
        assert len(result["changed"]) == 1
        assert result["changed"][0]["name"] == "TabHome"

    def test_detects_added_element(self, store: SnapshotStore) -> None:
        store.save("baseline", SAMPLE_TREE)
        modified = {
            "tree": {
                **SAMPLE_TREE["tree"],
                "children": [
                    *SAMPLE_TREE["tree"]["children"],
                    {"ref": "ref_4", "name": "NewBtn", "type": "Button", "classes": [], "children": []},
                ],
            }
        }
        result = store.diff("baseline", modified)
        assert len(result["added"]) == 1
        assert result["added"][0]["name"] == "NewBtn"

    def test_detects_removed_element(self, store: SnapshotStore) -> None:
        store.save("baseline", SAMPLE_TREE)
        modified = {
            "tree": {
                **SAMPLE_TREE["tree"],
                "children": [SAMPLE_TREE["tree"]["children"][0]],
            }
        }
        result = store.diff("baseline", modified)
        assert len(result["removed"]) == 1
        assert result["removed"][0]["name"] == "TabHome"

    def test_missing_baseline_raises(self, store: SnapshotStore) -> None:
        with pytest.raises(FileNotFoundError):
            store.diff("nonexistent", SAMPLE_TREE)


class TestListDelete:
    def test_list_empty(self, store: SnapshotStore) -> None:
        assert store.list_names() == []

    def test_list_returns_names(self, store: SnapshotStore) -> None:
        store.save("alpha", SAMPLE_TREE)
        store.save("beta", SAMPLE_TREE)
        assert store.list_names() == ["alpha", "beta"]

    def test_delete_existing(self, store: SnapshotStore) -> None:
        store.save("baseline", SAMPLE_TREE)
        assert store.delete("baseline") is True
        assert store.load("baseline") is None

    def test_delete_nonexistent(self, store: SnapshotStore) -> None:
        assert store.delete("nonexistent") is False


class TestDiffAfterReload:
    """Unity numbers elements anew after a domain reload."""

    @staticmethod
    def _tree(first_ref: int, active: str) -> dict[str, Any]:
        def node(offset: int, name: str, classes: list[str], *children: dict[str, Any]) -> dict[str, Any]:
            return {
                "ref": f"ref_{first_ref + offset}",
                "name": name,
                "type": "VisualElement",
                "classes": classes,
                "children": list(children),
            }

        return {
            "tree": node(
                0, "Root", [], node(1, "", ["a"]), node(2, "", ["b"]), node(3, "Tab", [active], node(4, "", []))
            )
        }

    def test_same_ui_has_no_difference(self, store: SnapshotStore) -> None:
        store.save("s", self._tree(1, "on"))
        result = store.diff("s", self._tree(100, "on"))
        assert (result["added"], result["removed"], result["changed"]) == ([], [], [])

    def test_unnamed_sibling_inserted_in_the_same_session(self, store: SnapshotStore) -> None:
        def item(ref: str, cls: str) -> dict[str, Any]:
            return {"ref": ref, "type": "Item", "name": None, "classes": [cls], "children": []}

        def tree(*items: dict[str, Any]) -> dict[str, Any]:
            return {"tree": {"ref": "ref_1_1", "type": "List", "classes": [], "children": list(items)}}

        store.save("s", tree(item("ref_1_2", "one"), item("ref_1_3", "two")))
        result = store.diff("s", tree(item("ref_1_9", "new"), item("ref_1_2", "one"), item("ref_1_3", "two")))
        assert [e["ref"] for e in result["added"]] == ["ref_1_9"]
        assert (result["removed"], result["changed"]) == ([], [])

    def test_class_change_is_reported_as_changed(self, store: SnapshotStore) -> None:
        store.save("s", self._tree(1, "on"))
        result = store.diff("s", self._tree(100, "off"))
        assert (result["added"], result["removed"]) == ([], [])
        assert [(c["name"], c["ref"]) for c in result["changed"]] == [("Tab", "ref_103")]


def _element(ref: str, name: str, *children: dict[str, Any], classes: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "ref": ref,
        "type": "VisualElement",
        "name": name,
        "classes": list(classes),
        "children": list(children),
    }


class TestElementIdentity:
    def test_renamed_parent_keeps_refs(self, store: SnapshotStore) -> None:
        store.save("s", {"tree": _element("ref_1", "Panel", _element("ref_2", "Tab", classes=("off",)))})
        result = store.diff("s", {"tree": _element("ref_1", "Renamed", _element("ref_2", "Tab", classes=("on",)))})
        assert (result["added"], result["removed"]) == ([], [])
        assert [c["ref"] for c in result["changed"]] == ["ref_2"]

    def test_refs_restarted_with_an_element_inserted(self, store: SnapshotStore) -> None:
        store.save("s", {"tree": _element("ref_1", "", _element("ref_2", "A"), _element("ref_3", "B"))})
        result = store.diff(
            "s",
            {"tree": _element("ref_1", "", _element("ref_2", "New"), _element("ref_3", "A"), _element("ref_4", "B"))},
        )
        assert [e["name"] for e in result["added"]] == ["New"]
        assert (result["removed"], result["changed"]) == ([], [])

    def test_refs_restarted_next_to_unnamed_elements(self, store: SnapshotStore) -> None:
        body = {"name": "", "classes": ("body",)}
        with_header = _element("ref_1", "", _element("ref_2", "Header"), _element("ref_3", **body))
        without = _element("ref_1", "", _element("ref_2", **body))
        store.save("s", {"tree": with_header})
        removed = store.diff("s", {"tree": without})
        store.save("s", {"tree": without})
        added = store.diff("s", {"tree": with_header})
        assert [e["name"] for e in removed["removed"]] == [e["name"] for e in added["added"]] == ["Header"]
        assert removed["changed"] == added["changed"] == []

    def test_name_containing_a_separator(self, store: SnapshotStore) -> None:
        nested = _element("ref_2", "x", _element("ref_3", "y"))
        store.save("s", {"tree": _element("ref_1", "", nested, _element("ref_4", "x[0]/VisualElement#y"))})
        result = store.diff(
            "s", {"tree": _element("ref_9", "", _element("ref_10", "x"), _element("ref_11", "x[0]/VisualElement#y"))}
        )
        assert [e["name"] for e in result["removed"]] == ["y"]
