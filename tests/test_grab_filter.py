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


class TestFilterShape:
    def test_filter_returns_list_of_matches(self):
        assert grab(CONDITION, f'code.coding[system="{ICD10}"]') == [
            CONDITION["code"]["coding"][1]
        ]

    def test_key_after_filter_returns_list(self):
        assert grab(CONDITION, f'code.coding[system="{SNOMED}"].code') == ["44054006"]

    def test_index_after_filter_picks_one_match(self):
        assert grab(CONDITION, f'code.coding[system="{SNOMED}"][0].code') == "44054006"
        assert (
            grab(CONDITION, f'code.coding[system="{ICD10}"][0].display')
            == "Type 2 diabetes"
        )

    def test_multiple_matches(self):
        data = {
            "coding": [
                {"system": SNOMED, "code": "1"},
                {"system": ICD10, "code": "2"},
                {"system": SNOMED, "code": "3"},
            ]
        }
        assert grab(data, f'coding[system="{SNOMED}"].code') == ["1", "3"]
        assert grab(data, f'coding[system="{SNOMED}"][-1].code') == "3"

    def test_no_match_is_empty_list(self):
        assert grab(CONDITION, 'code.coding[system="http://loinc.org"]') == []
        assert grab(CONDITION, 'code.coding[system="http://loinc.org"].code') == []
        assert grab(CONCEPTS, "[concept_id=0].name") == []

    def test_no_match_then_index_is_missing(self):
        path = 'code.coding[system="http://loinc.org"][0].code'
        assert grab(CONDITION, path) is None
        assert grab(CONDITION, path, default="n/a") == "n/a"
        with mapping_context(strict=True), pytest.raises(IndexError):
            grab(CONDITION, path)

    def test_filter_on_missing_key_is_missing(self):
        assert grab(CONDITION, 'nope[system="x"]', default="d") == "d"


class TestFilterMatching:
    def test_extension_by_url(self):
        path = 'extension[url="http://synthetichealth.github.io/synthea/disability-adjusted-life-years"][0].valueDecimal'
        assert grab(PATIENT, path) == 1.25

    def test_nested_filters(self):
        path = 'extension[url="a"][0].extension[url="b"][0].valueString'
        assert grab(PATIENT, path) == "nested-b"
        assert grab(PATIENT, 'extension[url="a"].extension[url="b"].valueString') == [
            "nested-b"
        ]

    def test_integer_match_at_root(self):
        assert grab(CONCEPTS, "[concept_id=8507][0].name") == "MALE"

    def test_integer_does_not_match_string(self):
        assert grab(CONCEPTS, '[concept_id="8507"]') == []

    def test_items_missing_field_or_not_dicts_are_skipped_in_strict_mode(self):
        data = {
            "coding": [
                {"code": "no-system"},
                "not a dict",
                None,
                {"system": SNOMED, "code": "44054006"},
            ]
        }
        with mapping_context(strict=True):
            assert grab(data, f'coding[system="{SNOMED}"].code') == ["44054006"]

    def test_quoted_values_with_spaces_dots_and_brackets(self):
        data = {
            "component": [
                {"label": "Systolic blood pressure", "value": 120},
                {"label": "Diastolic blood pressure", "value": 80},
                {"label": "v1.2 [beta] a=b", "value": 1},
            ]
        }
        assert grab(data, 'component[label="Systolic blood pressure"].value') == [120]
        assert grab(data, 'component[label = "Diastolic blood pressure"] . value') == [
            80
        ]
        assert grab(data, 'component[label="v1.2 [beta] a=b"].value') == [1]
        assert grab(data, "component[label='v1.2 [beta] a=b'].value") == [1]
        assert grab(data, 'component[label="Systolicbloodpressure"].value') == []

    def test_escaped_quote_in_value(self):
        data = {"items": [{"name": 'say "hi"', "v": 1}]}
        assert grab(data, r'items[name="say \"hi\""].v') == [1]

    def test_filter_on_non_list_matches_wildcard_behavior(self):
        data = {"code": {"system": SNOMED}}
        assert grab(data, f'code[system="{SNOMED}"]') is None
        assert grab(data, "code[*]") is None
        with mapping_context(strict=True):
            with pytest.raises(TypeError):
                grab(data, "code[*]")
            with pytest.raises(TypeError):
                grab(data, f'code[system="{SNOMED}"]')

    def test_filter_after_fan_out_applies_per_item(self):
        data = {"a": [{"x": [{"k": "v", "n": 1}]}, {"x": [{"k": "w", "n": 2}]}]}
        assert grab(data, 'a[*].x[k="v"]') == [[{"k": "v", "n": 1}], []]

    def test_filter_inside_tuple(self):
        assert grab(
            CONDITION, f'(code.coding[system="{SNOMED}"][0].code, code.coding[1].code)'
        ) == ("44054006", "E11.9")

    def test_whitespace_outside_quotes_is_ignored(self):
        data = {"a": [{"k": "v w", "b": 1}]}
        assert grab(data, 'a\t[k="v w"]\n[0].b') == 1


class TestQuotedKeys:
    @pytest.mark.parametrize(
        "path, expected",
        [
            ('["@id"]', "x-1"),
            ("['a.b']", "dotted"),
            ('["0"]', "zero"),
            ('["a b"]', "spaced"),
            ('nested["@type"].name', "typed"),
            ('nested["@type"]["name"]', "typed"),
        ],
    )
    def test_quoted_keys(self, path, expected):
        data = {
            "@id": "x-1",
            "a.b": "dotted",
            "0": "zero",
            "a b": "spaced",
            "nested": {"@type": {"name": "typed"}},
        }
        assert grab(data, path) == expected


class TestDefault:
    def test_default_not_used_for_explicit_none(self):
        assert grab({"x": None}, "x", default=9) is None

    def test_default_used_for_missing(self):
        assert grab({}, "x", default=9) == 9
        assert grab({"a": None}, "a.b", default=9) == 9

    def test_default_keeps_falsy_values(self):
        assert grab({"x": 0}, "x", default=9) == 0
        assert grab({"x": ""}, "x", default=9) == ""

    def test_apply_skips_default(self):
        assert grab({}, "x", default="d", apply=str.upper) == "d"
        assert grab({"x": "v"}, "x", default="d", apply=str.upper) == "V"


def test_existing_paths_unchanged():
    assert grab(CONDITION, "code.coding[*].code") == ["44054006", "E11.9"]
    assert grab(CONDITION, "code.coding[ 1 ].code") == "E11.9"
    assert grab(CONDITION, "code.coding[-1].system") == ICD10
    assert grab(CONCEPTS, "[1:].name") == ["FEMALE", "UNKNOWN"]
    assert grab(CONCEPTS, "[0].name") == "MALE"
