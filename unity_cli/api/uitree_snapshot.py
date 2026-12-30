"""UI tree snapshot storage — save, load, diff tree structures."""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

SNAPSHOT_DIR = Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "unity-cli" / "uitree-snapshots"

SNAPSHOT_NAME_RE = re.compile(r"^[\w.\-]+$")


def _flatten_tree(root: dict[str, Any], out: list[dict[str, Any]]) -> None:
    """Iteratively flatten a tree into a list of elements.

    Each element gets a path of type, name and position among like siblings,
    because Unity assigns new refs after a domain reload.
    """
    stack = [(root, _path_segment(root, 0))]
    while stack:
        node, path = stack.pop()
        out.append(
            {
                "path": path,
                "ref": node.get("ref", ""),
                "name": node.get("name", ""),
                "type": node.get("type", ""),
                "classes": sorted(node.get("classes", [])),
            }
        )
        seen: Counter[str] = Counter()
        children: list[tuple[dict[str, Any], str]] = []
        for child in node.get("children", []):
            segment = _path_segment(child, 0)
            children.append((child, f"{path}/{_path_segment(child, seen[segment])}"))
            seen[segment] += 1
        stack.extend(reversed(children))


def _path_segment(node: dict[str, Any], index: int) -> str:
    return f"{node.get('type', '')}#{node.get('name', '')}[{index}]"


class SnapshotStore:
    """Save and compare UI tree snapshots."""

    def __init__(self, snapshot_dir: Path = SNAPSHOT_DIR) -> None:
        self._dir = snapshot_dir

    def _path(self, name: str) -> Path:
        if not SNAPSHOT_NAME_RE.fullmatch(name):
            msg = f"Invalid snapshot name: {name!r}"
            raise ValueError(msg)
        return self._dir / f"{name}.json"

    def save(self, name: str, data: dict[str, Any]) -> Path:
        """Save a tree dump as a named snapshot."""
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._path(name)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def load(self, name: str) -> dict[str, Any] | None:
        """Load a saved snapshot. Returns None if not found."""
        path = self._path(name)
        if not path.exists():
            return None
        try:
            result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            return result
        except (json.JSONDecodeError, OSError):
            return None

    def diff(self, name: str, current: dict[str, Any]) -> dict[str, Any]:
        """Compare current tree against a saved snapshot."""
        baseline = self.load(name)
        if baseline is None:
            msg = f"Snapshot not found: {name!r}"
            raise FileNotFoundError(msg)

        baseline_elements = _collect_elements(baseline)
        current_elements = _collect_elements(current)

        return _compare_elements(baseline_elements, current_elements)

    def list_names(self) -> list[str]:
        """List all saved snapshot names."""
        if not self._dir.exists():
            return []
        return sorted(p.stem for p in self._dir.glob("*.json"))

    def delete(self, name: str) -> bool:
        """Delete a saved snapshot. Returns True if deleted."""
        path = self._path(name)
        if path.exists():
            path.unlink()
            return True
        return False


def _collect_elements(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten tree data into element list."""
    elements: list[dict[str, Any]] = []
    if "tree" in data:
        _flatten_tree(data["tree"], elements)
    return elements


def _compare_elements(baseline: list[dict[str, Any]], current: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare two flattened element lists by ref, or by position if refs were reassigned."""
    key = "ref" if _refs_are_stable(baseline, current) else "path"
    baseline_by_key = {e[key]: e for e in baseline}
    current_by_key = {e[key]: e for e in current}

    added = [e for k, e in current_by_key.items() if k not in baseline_by_key]
    removed = [e for k, e in baseline_by_key.items() if k not in current_by_key]
    changed = _find_class_changes(baseline_by_key, current_by_key)

    return {
        "baseline_count": len(baseline),
        "current_count": len(current),
        "added": added,
        "removed": removed,
        "changed": changed,
    }


def _refs_are_stable(baseline: list[dict[str, Any]], current: list[dict[str, Any]]) -> bool:
    """Whether both dumps come from one session: a reload gives new refs, an Editor restart reuses old ones."""
    if not all(e["ref"] for e in (*baseline, *current)):
        return False
    identities = {e["ref"]: (e["type"], e["name"]) for e in baseline}
    shared = [e for e in current if e["ref"] in identities]
    return bool(shared) and all(identities[e["ref"]] == (e["type"], e["name"]) for e in shared)


def _find_class_changes(
    baseline_by_key: dict[str, dict[str, Any]],
    current_by_key: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Find elements with changed USS classes."""
    changed: list[dict[str, Any]] = []
    for key, c in current_by_key.items():
        b = baseline_by_key.get(key)
        if b is not None and b["classes"] != c["classes"]:
            changed.append(
                {
                    "ref": c["ref"],
                    "path": c["path"],
                    "name": c["name"],
                    "baseline_classes": b["classes"],
                    "current_classes": c["classes"],
                }
            )
    return changed
