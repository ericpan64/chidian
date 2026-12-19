import pytest

from chidian import DROP, grab, mapper
from chidian.table import Table

PATIENTS = [
    {"id": "a", "gender": "f", "name": [{"family": "Smith", "given": ["Ann", "B"]}]},
    {"id": "b", "gender": "m", "name": [{"family": "Jones"}], "active": True},
    {"id": "c", "name": []},
    {"id": "d", "gender": "f", "meta": {"tags": {}, "src": {"sys": "x"}}},
]


@pytest.fixture
def table():
    return Table(PATIENTS)


def test_container_basics(table):
    assert len(table) == 4
    assert table[0]["id"] == "a"
    assert isinstance(table[1:3], Table)
    assert [r["id"] for r in table[1:3]] == ["b", "c"]
    assert table == Table(PATIENTS)
    assert table != Table(PATIENTS[:2])
    assert repr(table) == "Table(4 rows)"
    assert table.to_list() == PATIENTS


def test_head_tail(table):
    assert [r["id"] for r in table.head(2)] == ["a", "b"]
    assert [r["id"] for r in table.tail(2)] == ["c", "d"]
    assert len(table.head()) == 4
    assert len(table.tail(0)) == 0


def test_jsonl_round_trip(table, tmp_path):
    p = tmp_path / "rows.jsonl"
    table.to_jsonl(p)
    assert len(p.read_text().splitlines()) == 4
    assert Table.from_jsonl(p) == table


def test_grab_one_value_per_row(table):
    assert table.grab("gender") == ["f", "m", None, "f"]
    assert table.grab("gender", default="?") == ["f", "m", "?", "f"]
    assert table.grab("name[0].family", apply=str.upper) == [
        "SMITH",
        "JONES",
        None,
        None,
    ]


def test_map_with_mapper_drop_filters_and_reshapes(table):
    @mapper
    def summary(d):
        return {"id": grab(d, "id"), "family": grab(d, "name[0].family") or DROP.THIS_OBJECT}

    out = table.map(summary)
    assert out.to_list() == [
        {"id": "a", "family": "Smith"},
        {"id": "b", "family": "Jones"},
    ]


def test_filter(table):
    out = table.filter(lambda r: r.get("gender") == "f")
    assert [r["id"] for r in out] == ["a", "d"]
    assert len(table) == 4


def test_group_by_and_unique_on_ragged_rows(table):
    groups = table.group_by("gender")
    assert list(groups) == ["f", "m", None]
    assert [r["id"] for r in groups["f"]] == ["a", "d"]
    assert [r["id"] for r in groups[None]] == ["c"]
    assert table.unique("gender") == ["f", "m", None]


def test_unique_handles_unhashable_values(table):
    assert table.unique("name") == [
        [{"family": "Smith", "given": ["Ann", "B"]}],
        [{"family": "Jones"}],
        [],
        None,
    ]
    t = Table([{"x": {"a": 1}}, {"x": {"a": 1}}, {"x": {"a": 2}}])
    assert t.unique("x") == [{"a": 1}, {"a": 2}]


def test_flatten_shape():
    t = Table([{"name": [{"family": "X", "given": ["A", "B"]}], "e": {}, "l": []}])
    assert t.flatten().to_list() == [
        {"name[0].family": "X", "name[0].given[0]": "A", "name[0].given[1]": "B", "e": {}, "l": []}
    ]


def test_flatten_keys_read_back_with_grab(table):
    flat = table.flatten()
    for original, flat_row in zip(table, flat):
        assert flat_row
        for key, value in flat_row.items():
            assert grab(original, key) == value


def test_flatten_dotted_keys_do_not_round_trip():
    flat = Table([{"a.b": 1}]).flatten()[0]
    assert flat == {"a.b": 1}
    assert grab({"a.b": 1}, "a.b") is None


def test_transforms_do_not_mutate(table):
    table.map(lambda r: None)
    table.flatten()
    assert table.to_list() == PATIENTS


def test_to_polars(table):
    pl = pytest.importorskip("polars")
    df = table.to_polars()
    assert isinstance(df, pl.DataFrame)
    assert len(df) == 4
    assert "name[0].family" in df.columns
