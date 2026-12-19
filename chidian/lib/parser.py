"""
Path parser for chidian path expressions - now using PEG grammar.

This module provides the core data structures and exports the PEG parser
as the primary parser implementation.
"""

from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional, Union


class PathSegmentType(Enum):
    KEY = auto()
    INDEX = auto()
    SLICE = auto()
    WILDCARD = auto()
    TUPLE = auto()
    FILTER = auto()


@dataclass(frozen=True)
class PathSegment:
    """Represents a single segment in a path."""

    type: PathSegmentType
    value: Union[
        str,
        int,
        tuple[Optional[int], Optional[int]],
        tuple[str, Union[str, int]],
        tuple["Path", ...],
    ]

    @classmethod
    def key(cls, name: str) -> "PathSegment":
        return cls(PathSegmentType.KEY, name)

    @classmethod
    def index(cls, idx: int) -> "PathSegment":
        return cls(PathSegmentType.INDEX, idx)

    @classmethod
    def slice(cls, start: Optional[int], end: Optional[int]) -> "PathSegment":
        return cls(PathSegmentType.SLICE, (start, end))

    @classmethod
    def wildcard(cls) -> "PathSegment":
        return cls(PathSegmentType.WILDCARD, "*")

    @classmethod
    def tuple(cls, paths: list["Path"]) -> "PathSegment":
        return cls(PathSegmentType.TUPLE, tuple(paths))

    @classmethod
    def filter(cls, field: str, value: Union[str, int]) -> "PathSegment":
        return cls(PathSegmentType.FILTER, (field, value))


@dataclass(frozen=True)
class Path:
    """A parsed path expression. Immutable, because parses are cached and shared."""

    segments: tuple[PathSegment, ...]


from .get_dsl_parser import parse_path_peg as parse_path  # noqa: E402

__all__ = ["Path", "PathSegment", "PathSegmentType", "parse_path"]
