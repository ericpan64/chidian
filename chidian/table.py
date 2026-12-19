"""A small collection of JSON-like dict rows, worked on with chidian verbs.

Rows may be nested, sparse, and ragged. Every transform returns a new Table.
Polars is an exit (``to_polars``), not the engine.
"""

import json
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, overload

from .core import grab as _grab


class Table:
    def __init__(self, rows: Iterable[dict] = ()):
        if isinstance(rows, dict):
            raise TypeError(
                "Table expects an iterable of dict rows, not a single dict. "
                "Wrap one row as Table([row])."
            )
        self._rows = list(rows)
        if any(not isinstance(row, dict) for row in self._rows):
            raise TypeError("Table rows must be dicts")

    def __iter__(self) -> Iterator[dict]:
        return iter(self._rows)

    def __len__(self) -> int:
        return len(self._rows)

    @overload
    def __getitem__(self, key: int) -> dict: ...
    @overload
    def __getitem__(self, key: slice) -> "Table": ...
    def __getitem__(self, key: int | slice) -> "dict | Table":
        if isinstance(key, slice):
            return Table(self._rows[key])
        return self._rows[key]

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Table):
            return NotImplemented
        return self._rows == other._rows

    def __repr__(self) -> str:
        return f"Table({len(self)} rows)"

    def to_list(self) -> list[dict]:
        return list(self._rows)

    @classmethod
    def from_jsonl(cls, path: str | Path) -> "Table":
        with open(path, encoding="utf-8") as f:
            return cls(json.loads(line) for line in f if line.strip())

    def to_jsonl(self, path: str | Path) -> None:
        with open(path, "w", encoding="utf-8") as f:
            for row in self._rows:
                f.write(json.dumps(row) + "\n")

    def grab(
        self,
        path: str,
        default: Any = None,
        apply: Callable | list[Callable] | None = None,
    ) -> list:
        """One value per row, so the result lines up with the table."""
        return [_grab(row, path, default=default, apply=apply) for row in self._rows]

    def map(self, fn: Callable[[dict], dict | None]) -> "Table":
        """Apply fn to each row and omit rows where it returns None.

        A ``@mapper`` returns None when DROP removes the whole record, so
        mapping with one filters and reshapes in a single pass. Results are
        not re-processed, which would apply KEEP twice.
        """
        out = (fn(row) for row in self._rows)
        return Table(r for r in out if r is not None)

    def flat_map(self, fn: Callable[[dict], dict | list[dict] | None]) -> "Table":
        """Apply fn to each row. A dict adds one row, a list adds each, None adds none.

        For one-to-many mappings, such as one FHIR resource into several OMOP rows.
        """
        rows: list[dict] = []
        for row in self._rows:
            out = fn(row)
            if isinstance(out, list):
                rows.extend(r for r in out if r is not None)
            elif out is not None:
                rows.append(out)
        return Table(rows)

    def filter(self, pred: Callable[[dict], bool]) -> "Table":
        return Table(row for row in self._rows if pred(row))

    def group_by(self, path: str) -> "dict[Any, Table]":
        """Group rows by the value at path, in first-seen order.

        Rows missing the path group under None (in strict mode, grab raises
        instead). Values must be hashable.
        """
        groups: dict[Any, list[dict]] = {}
        for row in self._rows:
            groups.setdefault(_grab(row, path), []).append(row)
        return {key: Table(rows) for key, rows in groups.items()}

    def index_by(self, path: str) -> dict[Any, dict]:
        """Map the value at path to its row, for id lookups across tables.

        Rows missing the path are skipped. A repeated value raises ValueError.
        """
        index: dict[Any, dict] = {}
        for row in self._rows:
            key = _grab(row, path)
            if key is None:
                continue
            if key in index:
                raise ValueError(f"Duplicate value for {path!r}: {key!r}")
            index[key] = row
        return index

    def unique(self, path: str) -> list:
        """Distinct values at path in first-seen order, missing counted as None.

        Compares by equality, so dict and list values work. It is quadratic
        in the number of distinct values.
        """
        seen: list = []
        for value in self.grab(path):
            if value not in seen:
                seen.append(value)
        return seen

    def head(self, n: int = 5) -> "Table":
        return Table(self._rows[:n])

    def tail(self, n: int = 5) -> "Table":
        return Table(self._rows[-n:] if n > 0 else [])

    def flatten(self) -> "Table":
        """Flatten each row to path-named keys that ``grab`` reads back.

        ``{"name": [{"family": "X"}]}`` becomes ``{"name[0].family": "X"}``.
        Empty dicts and lists stay as leaf values. Dict keys are joined
        verbatim, so a key containing "." or "[" produces a flattened key
        that grab parses as a different path. Such keys do not round-trip.
        """
        return Table(_flatten(row) for row in self._rows)

    def to_polars(self):
        try:
            import polars as pl  # type: ignore[import-not-found]
        except ImportError as e:
            raise ImportError(
                "Table.to_polars() requires polars. Install it with `pip install polars`."
            ) from e
        return pl.DataFrame(self.flatten().to_list(), infer_schema_length=None)


def _flatten(value: Any, prefix: str | None = None, out: dict | None = None) -> dict:
    out = {} if out is None else out
    if isinstance(value, dict) and value:
        for k, v in value.items():
            _flatten(v, k if prefix is None else f"{prefix}.{k}", out)
    elif isinstance(value, list) and value:
        for i, v in enumerate(value):
            _flatten(v, f"{prefix or ''}[{i}]", out)
    elif prefix is not None:
        out[prefix] = value
    return out
