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


def test_rejects_a_bare_dict_or_non_dict_rows():
    with pytest.raises(TypeError, match="iterable of dict rows"):
        Table({"id": "a"})
    with pytest.raises(TypeError, match="rows must be dicts"):
        Table(["id"])


def test_one_entry_bundle_from_fan_out():
    bundle = {"entry": [{"resource": {"id": "only", "resourceType": "Patient"}}]}
    table = Table(grab(bundle, "entry[*].resource"))
    assert table.to_list() == [{"id": "only", "resourceType": "Patient"}]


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
        return {
            "id": grab(d, "id"),
            "family": grab(d, "name[0].family") or DROP.THIS_OBJECT,
        }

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
        {
            "name[0].family": "X",
            "name[0].given[0]": "A",
            "name[0].given[1]": "B",
            "e": {},
            "l": [],
        }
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


def test_flat_map_fans_out_and_drops():
    resources = Table(
        [
            {"id": "p1", "address": [{"city": "Boston"}, {"city": "Salem"}]},
            {"id": "p2"},
            {"id": "p3", "skip": True},
        ]
    )

    def to_rows(r):
        if r.get("skip"):
            return None
        person = {"_table": "person", "id": r["id"]}
        locations = [
            {"_table": "location", "city": a["city"]} for a in r.get("address", [])
        ]
        return [person, *locations]

    out = resources.flat_map(to_rows)
    assert out.to_list() == [
        {"_table": "person", "id": "p1"},
        {"_table": "location", "city": "Boston"},
        {"_table": "location", "city": "Salem"},
        {"_table": "person", "id": "p2"},
    ]
    assert list(out.group_by("_table")) == ["person", "location"]
    assert Table([{"a": 1}]).flat_map(lambda r: {"b": r["a"]}).to_list() == [{"b": 1}]


def test_index_by_skips_missing_and_rejects_duplicates():
    rows = Table([{"id": "a", "v": 1}, {"v": 2}, {"id": "b", "v": 3}])
    assert rows.index_by("id") == {"a": {"id": "a", "v": 1}, "b": {"id": "b", "v": 3}}
    with pytest.raises(ValueError):
        Table([{"id": "a"}, {"id": "a"}]).index_by("id")


def test_flatten_keeps_empty_string_keys():
    assert Table([{"": 1, "b": {"": 2}}]).flatten().to_list() == [{"": 1, "b.": 2}]


def test_to_polars_keeps_columns_that_appear_late():
    pytest.importorskip("polars")
    rows = [{"a": 1}] * 150 + [{"a": 1, "late": "x"}]
    assert Table(rows).to_polars().columns == ["a", "late"]
