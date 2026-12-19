# chidian

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> Dict-to-dict data mappings that look like dicts

**chidian** lets you write data transformations as plain dictionaries. Your mapping *looks like* your output.

## Quick Start

```python
from chidian import mapper, grab

@mapper
def patient_summary(d):
    return {
        "patient_id": grab(d, "data.patient.id"),
        "is_active": grab(d, "data.patient.active"),
        "latest_visit": grab(d, "data.visits[0].date"),
    }

source = {
    "data": {
        "patient": {"id": "p-123", "active": True},
        "visits": [
            {"date": "2024-01-15", "type": "checkup"},
            {"date": "2024-02-20", "type": "followup"}
        ]
    }
}

result = patient_summary(source)
# {"patient_id": "p-123", "is_active": True, "latest_visit": "2024-01-15"}
```

## Core Idea

Write your mapping as the dict you want back:

```python
from chidian import mapper, grab, DROP, KEEP

@mapper
def normalize_user(d):
    return {
        # Static values — just write them
        "version": "2.0",

        # Pull from source
        "name": grab(d, "user.name"),

        # Nested output — nest your mapping
        "address": {
            "city": grab(d, "location.city"),
            "zip": grab(d, "location.postal"),
        },

        # No id means no record: the mapper returns None
        "id": grab(d, "user.id", default=DROP.THIS_OBJECT),
    }
```

Decorated functions are shareable, testable, and composable:

```python
# Import and use in your codebase
from myproject.mappings import normalize_user

result = normalize_user(raw_data)
```

## `grab(data, path)`

Extract values using dot notation and bracket indexing:

```python
grab(d, "user.name")           # Nested access
grab(d, "items[0]")            # List index
grab(d, "items[-1]")           # Negative index
grab(d, "users[*].name")       # Map over list
grab(d, '["@id"]')             # Quoted key, for keys that aren't plain names
grab(d, 'coding[system="http://snomed.info/sct"]')  # Filter list items by field
```

Paths that map over a list (`[*]`, or a key applied to a list) always return a list, even when the list has one item:

```python
grab({"users": [{"name": "a"}]}, "users[*].name")  # ["a"]
```

A filter `[field=value]` turns a list into the list of items whose `field` equals `value`, a quoted string or an integer. Applied to a list, it returns a list, which is empty when nothing matches. Applied to a missing key or a non-list, it returns `default` (strict mode raises `TypeError` for a non-list). After a fan-out such as `[*]`, it runs on each item, like `[*][0]`. Add an index to pick one match:

```python
grab(d, 'code.coding[system="http://snomed.info/sct"].code')     # ["44054006"]
grab(d, 'code.coding[system="http://snomed.info/sct"][0].code')  # "44054006"
grab(org, 'extension[url="http://.../stats"][0].extension[url="revenue"][0].valueDecimal')

# Preferred coding system, falling back to the first coding
coalesce(d, 'code.coding[system="http://snomed.info/sct"][0].code', "code.coding[0].code")
```

`default` is returned only when the path does not exist. A key that exists with value `None` returns `None`. `apply` runs only on a found, non-`None` value, never on `default`.

## `coalesce(data, *paths)`

Return the first value across several paths that is not `None` or an empty list. Useful when sources disagree on where a field lives:

```python
coalesce(d, "recordedDate", "onsetDateTime")
coalesce(d, "name[0].text", "name[0].family", default="unknown")
```

In strict mode, missing paths are skipped. `coalesce` raises `KeyError` only if none of the paths exist. Invalid path syntax and traversal through `None` still raise.

## `DROP` — Conditional Removal

Control what gets excluded from output. `DROP` propagates upward through the structure:

| Sentinel | Effect |
|----------|--------|
| `DROP.THIS_OBJECT` | Remove the dict containing it (in a list, just that item) |
| `DROP.PARENT` | Remove the parent container |
| `DROP.GRANDPARENT` | Remove two levels up |
| `DROP.GREATGRANDPARENT` | Remove three levels up |

If a DROP removes the top-level value, the mapper returns `None`. A DROP that reaches past the top level raises `ValueError`.

```python
@mapper
def with_drops(d):
    return {
        "kept": {"id": grab(d, "data.patient.id")},
        "dropped": {
            "trigger": DROP.THIS_OBJECT,  # This whole dict removed
            "ignored": "never appears",
        },
        "items": [
            {"bad": DROP.PARENT, "also_ignored": "x"},  # Removes entire list
            {"good": "value"},
        ],
    }

# Result: {"kept": {"id": "..."}}
```

**In lists**, `DROP.THIS_OBJECT` removes just that item:

```python
@mapper
def filter_list(d):
    return {
        "tags": [
            "first_kept",
            DROP.THIS_OBJECT,  # Removed
            "third_kept",
            {"nested": DROP.THIS_OBJECT},  # Entire dict removed
        ],
    }

# Result: {"tags": ["first_kept", "third_kept"]}
```

## `KEEP` — Preserve Empty Values

By default, empty values (`{}`, `[]`, `""`, `None`) are removed. Wrap with `KEEP()` to preserve them:

```python
from chidian import KEEP

@mapper
def with_empties(d):
    return {
        "explicit_empty": KEEP({}),      # Preserved as {}
        "explicit_none": KEEP(None),     # Preserved as None
        "implicit_empty": {},            # Removed by default
        "normal_value": "hello",
    }

# Result: {"explicit_empty": {}, "explicit_none": None, "normal_value": "hello"}
```

## Decorator Options

```python
@mapper(remove_empty=False)
def keep_all_empties(d):
    return {
        "empty_dict": {},   # Kept
        "empty_list": [],   # Kept
        "none_val": None,   # Kept
    }
```

## Strict Mode

Catch missing keys during development:

```python
from chidian import mapper, grab, mapping_context

@mapper
def risky_mapping(d):
    return {
        "id": grab(d, "data.patient.id"),
        "missing": grab(d, "key.not.found"),  # Doesn't exist
    }

# Normal — missing keys become empty/removed
result = risky_mapping(source)

# Strict — raises KeyError on missing keys
with mapping_context(strict=True):
    risky_mapping(source)  # KeyError!
```

**Note**: Strict mode distinguishes between "key not found" and "key exists with `None` value":

```python
source = {"has_none": None}

@mapper
def check_none(d):
    return {
        "explicit_none": grab(d, "has_none"),      # OK — key exists, value is None
        "missing": grab(d, "does.not.exist"),      # Raises in strict mode
    }
```

## `Table` — Many Records

A `Table` is a list of dicts. Rows can be nested, sparse, and ragged, like FHIR resources. The same verbs apply, and every transform returns a new `Table`:

```python
from chidian import Table, mapper, coalesce, DROP

@mapper
def summary(d):
    return {
        "id": d["id"],
        "name": coalesce(d, "name[0].text", "name[0].family", default=DROP.THIS_OBJECT),
    }

patients = Table.from_jsonl("patients.jsonl")
summaries = patients.map(summary)         # Rows whose mapper returns None are dropped
birth_dates = patients.grab("birthDate")  # One value per row
omop_rows = patients.flat_map(to_omop_rows)  # Return a list: one resource, many rows
by_id = patients.index_by("id")           # {id: row}, for lookups across tables
women = patients.filter(lambda r: r.get("gender") == "female")
by_gender = patients.group_by("gender")   # {value: Table}
genders = patients.unique("gender")
flat = patients.flatten()                 # Rows like {"name[0].family": "Lovelace", ...}
df = patients.to_polars()                 # Flattened rows as a DataFrame (requires polars)
```

Joins, CSV, and Parquet are left to Polars: call `to_polars()` and continue there.

## API Reference

### `@mapper` / `@mapper(remove_empty=True)`

Decorator that transforms a mapping function into a callable mapper.

### `grab(data, path, default=None, apply=None)`

Extract values using dot notation, bracket indexing, quoted keys, and filters. `default` is returned when the path does not exist. `apply` runs only on a found, non-`None` value.

```python
grab(d, "user.name")           # Nested access
grab(d, "items[0]")            # List index
grab(d, "items[-1]")           # Negative index
grab(d, "users[*].name")       # Map over list; returns a list
```

## Design Philosophy

Built by data engineers, for data engineers. chidian solves common pain points:

**Challenges:**
- Verbose edge-case handling
- Hard to share one-off code
- Difficult collaboration on data transformations

**Solutions:**
- **Iterate over perfection**: Learn and adapt as you build
- **Functions as first-class objects**: Compose transformations cleanly
- **Keep things dict-like**: Simple, universal structure that's quick to read

chidian applies functional programming principles to data mappings, drawing inspiration from [JMESPath](https://github.com/jmespath), [funcy](https://github.com/Suor/funcy), and others.

## Contributing

Contributions welcome! Open an issue to discuss your idea before submitting a PR.

---

See [tests](/tests) for more examples.
