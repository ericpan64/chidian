import pytest

from chidian import coalesce, mapping_context

CONDITION = {"onsetDateTime": "2024-01-01", "recordedDate": None}


def test_first_non_none_wins():
    assert coalesce(CONDITION, "recordedDate", "onsetDateTime") == "2024-01-01"


def test_default_when_all_missing():
    assert coalesce(CONDITION, "abatement", "note[0].text", default="n/a") == "n/a"
    assert coalesce(CONDITION, "abatement") is None


def test_apply_runs_on_found_value_only():
    assert coalesce(CONDITION, "onsetDateTime", apply=lambda s: s[:4]) == "2024"
    assert coalesce(CONDITION, "missing", default="x", apply=str.upper) == "x"


def test_strict_skips_missing_paths():
    with mapping_context(strict=True):
        assert coalesce(CONDITION, "missing", "onsetDateTime") == "2024-01-01"
        assert coalesce(CONDITION, "recordedDate", default="d") == "d"


def test_strict_raises_when_no_path_exists():
    with mapping_context(strict=True), pytest.raises(KeyError):
        coalesce(CONDITION, "missing", "also.missing")


def test_strict_rejects_invalid_path_syntax():
    with mapping_context(strict=True), pytest.raises(ValueError):
        coalesce(CONDITION, "onset[[", "onsetDateTime")


def test_strict_does_not_skip_traverse_through_none():
    with mapping_context(strict=True), pytest.raises(ValueError):
        coalesce({"a": None, "b": 1}, "a.x", "b")


def test_empty_filter_result_falls_through():
    coding = {
        "coding": [{"system": "http://loinc.org", "code": "1234-5"}],
    }
    assert coalesce(
        coding,
        'coding[system="http://snomed.info/sct"].code',
        'coding[system="http://loinc.org"].code',
    ) == ["1234-5"]
