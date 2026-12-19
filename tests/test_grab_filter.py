import pytest

from chidian import grab, mapping_context

SNOMED = "http://snomed.info/sct"
ICD10 = "http://hl7.org/fhir/sid/icd-10-cm"

CONDITION = {
    "resourceType": "Condition",
    "code": {
        "coding": [
            {
                "system": SNOMED,
                "code": "44054006",
                "display": "Diabetes mellitus type 2",
            },
            {"system": ICD10, "code": "E11.9", "display": "Type 2 diabetes"},
        ]
    },
}

PATIENT = {
    "resourceType": "Patient",
    "extension": [
        {
            "url": "http://hl7.org/fhir/StructureDefinition/patient-birthPlace",
            "valueAddress": {"city": "Boston"},
        },
        {
            "url": "http://synthetichealth.github.io/synthea/disability-adjusted-life-years",
            "valueDecimal": 1.25,
        },
        {
            "url": "a",
            "extension": [
                {"url": "b", "valueString": "nested-b"},
                {"url": "c", "valueString": "nested-c"},
            ],
        },
    ],
}

CONCEPTS = [
    {"concept_id": 8507, "name": "MALE"},
    {"concept_id": 8532, "name": "FEMALE"},
    {"concept_id": 8551, "name": "UNKNOWN"},
]


def test_select_coding_by_system():
    assert grab(CONDITION, f'code.coding[system="{SNOMED}"].code') == "44054006"
    assert grab(CONDITION, f'code.coding[system="{ICD10}"].code') == "E11.9"
    assert (
        grab(CONDITION, f'code.coding[system="{ICD10}"].display') == "Type 2 diabetes"
    )


def test_select_extension_by_url():
    path = 'extension[url="http://synthetichealth.github.io/synthea/disability-adjusted-life-years"].valueDecimal'
    assert grab(PATIENT, path) == 1.25


def test_nested_extension():
    assert (
        grab(PATIENT, 'extension[url="a"].extension[url="b"].valueString') == "nested-b"
    )


def test_integer_match_at_root():
    assert grab(CONCEPTS, "[concept_id=8507].name") == "MALE"


def test_integer_does_not_match_string():
    assert grab(CONCEPTS, '[concept_id="8507"].name') is None


def test_multiple_matches_return_list():
    data = {
        "coding": [
            {"system": SNOMED, "code": "1"},
            {"system": ICD10, "code": "2"},
            {"system": SNOMED, "code": "3"},
        ]
    }
    assert grab(data, f'coding[system="{SNOMED}"].code') == ["1", "3"]


def test_filter_without_trailing_key_returns_matched_item():
    assert (
        grab(CONDITION, f'code.coding[system="{ICD10}"]')
        == CONDITION["code"]["coding"][1]
    )


def test_no_match_returns_none():
    assert grab(CONDITION, 'code.coding[system="http://loinc.org"].code') is None
    assert grab(CONCEPTS, "[concept_id=0].name") is None


def test_no_match_returns_none_in_strict_mode():
    with mapping_context(strict=True):
        assert grab(CONDITION, 'code.coding[system="http://loinc.org"].code') is None
        assert grab(CONCEPTS, "[concept_id=0].name") is None


def test_items_missing_field_or_not_dicts_are_skipped_in_strict_mode():
    data = {
        "coding": [
            {"code": "no-system"},
            "not a dict",
            None,
            {"system": SNOMED, "code": "44054006"},
        ]
    }
    with mapping_context(strict=True):
        assert grab(data, f'coding[system="{SNOMED}"].code') == "44054006"


def test_quoted_value_with_spaces_and_dots():
    data = {
        "component": [
            {"label": "Systolic blood pressure", "value": 120},
            {"label": "Diastolic blood pressure", "value": 80},
            {"label": "v1.2 [beta] a=b", "value": 1},
        ]
    }
    assert grab(data, 'component[label="Systolic blood pressure"].value') == 120
    assert grab(data, 'component[label = "Diastolic blood pressure"] . value') == 80
    assert grab(data, 'component[label="v1.2 [beta] a=b"].value') == 1
    assert grab(data, 'component[label="Systolicbloodpressure"].value') is None


def test_escaped_quote_in_value():
    data = {"items": [{"name": 'say "hi"', "v": 1}]}
    assert grab(data, r'items[name="say \"hi\""].v') == 1


def test_filter_on_non_list_matches_wildcard_behavior():
    data = {"code": {"system": SNOMED}}
    assert grab(data, f'code[system="{SNOMED}"]') is None
    assert grab(data, "code[*]") is None
    with mapping_context(strict=True):
        with pytest.raises(TypeError):
            grab(data, "code[*]")
        with pytest.raises(TypeError):
            grab(data, f'code[system="{SNOMED}"]')


def test_filter_inside_tuple():
    assert grab(
        CONDITION, f'(code.coding[system="{SNOMED}"].code, code.coding[1].code)'
    ) == ("44054006", "E11.9")


def test_existing_paths_unchanged():
    assert grab(CONDITION, "code.coding[*].code") == ["44054006", "E11.9"]
    assert grab(CONDITION, "code.coding[ 1 ].code") == "E11.9"
    assert grab(CONDITION, "code.coding[-1].system") == ICD10
    assert grab(CONCEPTS, "[1:].name") == ["FEMALE", "UNKNOWN"]
    assert grab(CONCEPTS, "[0].name") == "MALE"


def test_filter_over_several_non_lists_returns_none():
    data = {"a": [{"x": 1}, {"x": 2}]}
    assert grab(data, 'a[*].x[k="v"]') is None


def test_whitespace_outside_quotes_is_ignored():
    data = {"a": [{"k": "v w", "b": 1}]}
    assert grab(data, 'a\t[k="v w"]\n.b') == 1
