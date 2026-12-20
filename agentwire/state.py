"""Shared state edits.

The agent sends one snapshot, then small patch operations. Paths use the
JSON Pointer style: ``/plan/steps/0`` points at the first step. The escape
``~1`` means a slash inside a key and ``~0`` means a tilde inside a key.
"""

from __future__ import annotations

import copy
from typing import Any


def _parts(path: str) -> list[str]:
    if path == "":
        return []
    if not path.startswith("/"):
        raise ValueError(f"path must be empty or start with a slash: {path!r}")
    return [part.replace("~1", "/").replace("~0", "~") for part in path.split("/")[1:]]


def _escape(key: str) -> str:
    return key.replace("~", "~0").replace("/", "~1")


def _parent(root: Any, parts: list[str]) -> tuple[Any, str]:
    node = root
    for part in parts[:-1]:
        if isinstance(node, dict):
            if part not in node:
                raise ValueError(f"path does not exist at key: {part}")
            node = node[part]
        elif isinstance(node, list):
            node = node[_index(part, len(node))]
        else:
            raise ValueError(f"path crosses a plain value at: {part}")
    return node, parts[-1]


def _index(part: str, length: int, allow_end: bool = False) -> int:
    if part == "-" and allow_end:
        return length
    try:
        index = int(part)
    except ValueError:
        raise ValueError(f"list index is not a number: {part!r}") from None
    limit = length if allow_end else length - 1
    if index < 0 or index > limit:
        raise ValueError(f"list index out of range: {index}")
    return index


def apply_patch(state: Any, ops: list[dict[str, Any]]) -> Any:
    """Return a new state with every op applied. The input is untouched."""
    result = copy.deepcopy(state)
    for op in ops:
        kind = op.get("op")
        parts = _parts(op.get("path", ""))
        if kind not in {"add", "replace", "remove"}:
            raise ValueError(f"unknown patch op: {kind!r}")
        if not parts:
            if kind == "remove":
                result = None
            else:
                result = copy.deepcopy(op.get("value"))
            continue
        parent, key = _parent(result, parts)
        if isinstance(parent, dict):
            if kind == "remove":
                if key not in parent:
                    raise ValueError(f"cannot remove a missing key: {key}")
                del parent[key]
            elif kind == "replace":
                if key not in parent:
                    raise ValueError(f"cannot replace a missing key: {key}")
                parent[key] = copy.deepcopy(op.get("value"))
            else:
                parent[key] = copy.deepcopy(op.get("value"))
        elif isinstance(parent, list):
            if kind == "add":
                parent.insert(_index(key, len(parent), allow_end=True), copy.deepcopy(op.get("value")))
            elif kind == "replace":
                parent[_index(key, len(parent))] = copy.deepcopy(op.get("value"))
            else:
                del parent[_index(key, len(parent))]
        else:
            raise ValueError("patch path points inside a plain value")
    return result


def diff_state(old: Any, new: Any, path: str = "") -> list[dict[str, Any]]:
    """Build patch ops that turn ``old`` into ``new``.

    Objects are compared key by key. Lists of equal length are compared
    item by item. Anything else becomes one replace op, which keeps the
    result honest and easy to read.
    """
    if old == new:
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        ops: list[dict[str, Any]] = []
        for key in old:
            child = f"{path}/{_escape(str(key))}"
            if key not in new:
                ops.append({"op": "remove", "path": child})
            else:
                ops.extend(diff_state(old[key], new[key], child))
        for key in new:
            if key not in old:
                ops.append({"op": "add", "path": f"{path}/{_escape(str(key))}", "value": copy.deepcopy(new[key])})
        return ops
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        ops = []
        for index, (before, after) in enumerate(zip(old, new)):
            ops.extend(diff_state(before, after, f"{path}/{index}"))
        return ops
    return [{"op": "replace", "path": path, "value": copy.deepcopy(new)}]
