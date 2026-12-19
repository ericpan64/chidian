"""
Core grab function for chidian data traversal.
"""

from typing import Any, Callable

from .context import is_strict
from .lib.core_helpers import MISSING, apply_functions, traverse_path
from .lib.parser import parse_path


def grab(
    source: dict | list,
    path: str,
    default: Any = None,
    apply: Callable | list[Callable] | None = None,
) -> Any:
    """
    Extract values from nested data structures using path notation.

    Args:
        source: Source data to traverse
        path: Path string (e.g., "data.items[0].name")
        default: Value returned if the path does not exist. A key that exists
                 with value None returns None.
        apply: Function(s) to apply to a found, non-None value. Not applied
               to default.

    Returns:
        Value at path, or default if the path does not exist. Paths that fan
        out over a list ("users[*].name") always return a list, and so does a
        filter applied to a list.

    Raises:
        KeyError: In strict mode, if a dict key is not found
        IndexError: In strict mode, if a list index is out of range
        TypeError: In strict mode, if a type mismatch occurs during traversal

    Note:
        Strict mode distinguishes between "key not found" and "key exists with None":
        - {"has_none": None} -> grab(d, "has_none") returns None (OK in strict mode)
        - {} -> grab(d, "missing") raises KeyError in strict mode

    Examples:
        grab(d, "user.name")           # Nested access
        grab(d, "items[0]")            # List index
        grab(d, "items[-1]")           # Negative index
        grab(d, "users[*].name")       # Map over list; always a list
    """
    strict = is_strict()

    try:
        parsed = parse_path(path)
    except ValueError as e:
        if strict:
            raise ValueError(f"Invalid path syntax: {path}") from e
        return default

    try:
        result = traverse_path(source, parsed, strict=strict)
    except Exception:
        if strict:
            raise
        result = MISSING

    if result is MISSING:
        return default
    if apply is not None and result is not None:
        result = apply_functions(result, apply)
    return result


def coalesce(
    source: dict | list,
    *paths: str,
    default: Any = None,
    apply: Callable | list[Callable] | None = None,
) -> Any:
    """
    Return the first value found at any of the given paths that is not None
    or an empty list (a filter that matched nothing).

    Examples:
        coalesce(d, "recordedDate", "onsetDateTime")
        coalesce(d, "name[0].text", "name[0].family", default="unknown")

    Raises:
        KeyError: In strict mode, if no path exists in the source.
        ValueError: In strict mode, if a path has invalid syntax.

    apply runs only on a found value, never on default.
    """
    if is_strict():
        for path in paths:
            parse_path(path)
    any_exists = False
    for path in paths:
        try:
            value = grab(source, path)
        except (KeyError, IndexError, TypeError):
            continue
        any_exists = True
        if value is not None and value != []:
            return apply_functions(value, apply) if apply is not None else value

    if is_strict() and not any_exists:
        raise KeyError(f"None of the paths exist: {', '.join(paths)}")
    return default
