"""Structural comparison of two JSON documents.

The module exposes :func:`diff` for programmatic use, a text renderer, a
small sqlite store for comparison history and a command line front end.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

MISSING = object()

ADDED = "added"
REMOVED = "removed"
TYPE_CHANGED = "type_changed"
VALUE_CHANGED = "value_changed"

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    left_name TEXT NOT NULL,
    right_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    change_count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    kind TEXT NOT NULL,
    left_json TEXT,
    right_json TEXT
);
"""


@dataclass(frozen=True)
class Change:
    """A single structural difference located at ``path``."""

    path: str
    kind: str
    left: Any
    right: Any

    def as_record(self) -> dict:
        return {
            "path": self.path,
            "kind": self.kind,
            "left": None if self.left is MISSING else self.left,
            "right": None if self.right is MISSING else self.right,
        }


def load_document(path: Path) -> Any:
    """Read and decode a JSON document, raising ``ValueError`` on bad input."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {path}: {exc.msg}") from exc


def parse_ignore_keys(values: Sequence[str]) -> frozenset:
    """Expand repeated and comma separated ``--ignore-keys`` values."""
    keys = set()
    for value in values:
        for part in value.split(","):
            part = part.strip()
            if part:
                keys.add(part)
    return frozenset(keys)


def _child(path: str, key: str) -> str:
    return f"{path}.{key}"


def _item(path: str, index: int) -> str:
    return f"{path}[{index}]"


def diff(left, right, ignore_keys=frozenset(), path="$") -> list:
    """Return the ordered list of :class:`Change` items between two values."""
    if isinstance(left, dict) and isinstance(right, dict):
        changes = []
        for key in sorted(set(left) | set(right)):
            if key in ignore_keys:
                continue
            child = _child(path, key)
            if key not in left:
                changes.append(Change(child, ADDED, MISSING, right[key]))
            elif key not in right:
                changes.append(Change(child, REMOVED, left[key], MISSING))
            else:
                changes.extend(diff(left[key], right[key], ignore_keys, child))
        return changes
    if isinstance(left, list) and isinstance(right, list):
        changes = []
        shared = min(len(left), len(right))
        for index in range(shared):
            changes.extend(diff(left[index], right[index], ignore_keys, _item(path, index)))
        for index in range(shared, len(left)):
            changes.append(Change(_item(path, index), REMOVED, left[index], MISSING))
        for index in range(shared, len(right)):
            changes.append(Change(_item(path, index), ADDED, MISSING, right[index]))
        return changes
    if type(left) is not type(right):
        return [Change(path, TYPE_CHANGED, left, right)]
    if left != right:
        return [Change(path, VALUE_CHANGED, left, right)]
    return []


SYMBOLS = {ADDED: "+", REMOVED: "-", TYPE_CHANGED: "~", VALUE_CHANGED: "~"}


def format_text(changes: Iterable) -> str:
    """Render changes as one line per difference."""
    lines = []
    for change in changes:
        symbol = SYMBOLS.get(change.kind, "?")
        if change.kind == ADDED:
            rendered = json.dumps(change.right, sort_keys=True)
            lines.append(f"{symbol} {change.path}: {rendered}")
        elif change.kind == REMOVED:
            rendered = json.dumps(change.left, sort_keys=True)
            lines.append(f"{symbol} {change.path}: {rendered}")
        else:
            before = json.dumps(change.left, sort_keys=True)
            after = json.dumps(change.right, sort_keys=True)
            lines.append(f"{symbol} {change.path}: {before} -> {after}")
    return "\n".join(lines)


def open_store(path: Path) -> sqlite3.Connection:
    """Open or create the history database and ensure its schema exists."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    return connection


def record_run(connection, left_name, right_name, created_at, changes) -> int:
    """Persist one comparison and its change rows, returning the run id."""
    with connection:
        cursor = connection.execute(
            "INSERT INTO runs (left_name, right_name, created_at, change_count)"
            " VALUES (?, ?, ?, ?)",
            (left_name, right_name, created_at, len(changes)),
        )
        run_id = int(cursor.lastrowid)
        connection.executemany(
            "INSERT INTO changes (run_id, path, kind, left_json, right_json)"
            " VALUES (?, ?, ?, ?, ?)",
            [
                (
                    run_id,
                    change.path,
                    change.kind,
                    None if change.left is MISSING else json.dumps(change.left, sort_keys=True),
                    None if change.right is MISSING else json.dumps(change.right, sort_keys=True),
                )
                for change in changes
            ],
        )
    return run_id


def recent_runs(connection, limit: int = 5) -> list:
    """Return the newest runs, most recent first."""
    rows = connection.execute(
        "SELECT id, left_name, right_name, created_at, change_count FROM runs"
        " ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jsondiff", description="Compare two JSON documents.")
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    parser.add_argument("--ignore-keys", action="append", default=[], metavar="KEYS")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--store", type=Path, default=None, metavar="PATH")
    parser.add_argument("--fail-on-diff", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        left = load_document(args.left)
        right = load_document(args.right)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    changes = diff(left, right, parse_ignore_keys(args.ignore_keys))

    if args.store is not None:
        connection = open_store(args.store)
        try:
            record_run(
                connection,
                args.left.name,
                args.right.name,
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                changes,
            )
        finally:
            connection.close()

    if args.format == "json":
        records = [change.as_record() for change in changes]
        print(json.dumps(records, indent=2, sort_keys=True))
    else:
        text = format_text(changes)
        if text:
            print(text)

    if changes and args.fail_on_diff:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
