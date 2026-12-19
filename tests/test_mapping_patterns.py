"""End-to-end mapping patterns: nested records to flat rows and back.

Modeled on converting clinical bundles to CSV-style tables, using small
synthetic records rather than any real dataset.
"""

import pytest

from chidian import DROP, KEEP, Table, coalesce, grab, mapper, mapping_context

SNOMED = "http://snomed.info/sct"
COST_URL = "http://example.org/ext/cost"
STATS_URL = "http://example.org/ext/stats"


def ref_id(reference: str) -> str:
    return reference.rsplit("/", 1)[-1]


def date_only(timestamp: str) -> str:
    return timestamp[:10]


BUNDLE = {
    "entry": [
        {
            "resource": {
                "resourceType": "Patient",
                "id": "pat-1",
                "birthDate": "1980-04-02",
                "address": [{"city": "Springfield"}, {"city": "Shelbyville"}],
            }
        },
        {
            "resource": {
                "resourceType": "Patient",
                "id": "pat-2",
                "birthDate": "1975-11-30",
            }
        },
        {
            "resource": {
                "resourceType": "Encounter",
                "id": "enc-1",
                "subject": {"reference": "Patient/pat-1"},
                "period": {"start": "2024-03-01T09:30:00Z"},
                "type": [
                    {
                        "coding": [
                            {"system": "http://example.org/local", "code": "L1"},
                            {
                                "system": SNOMED,
                                "code": "185349003",
                                "display": "Checkup",
                            },
                        ]
                    }
                ],
                "extension": [{"url": COST_URL, "valueDecimal": 129.5}],
            }
        },
        {
            "resource": {
                "resourceType": "Encounter",
                "id": "enc-2",
                "subject": {"reference": "Patient/pat-2"},
                "period": {"start": "2024-05-12T14:00:00Z"},
                "type": [
                    {
                        "coding": [
                            {"system": "http://example.org/local", "code": "L9"}
                        ],
                        "text": "Walk-in",
                    }
                ],
            }
        },
        {
            "resource": {
                "resourceType": "Encounter",
                "id": "enc-orphan",
                "period": {"start": "2024-06-01T00:00:00Z"},
            }
        },
    ]
}


@pytest.fixture
def resources() -> Table:
    return Table(grab(BUNDLE, "entry[*].resource"))


@mapper
def encounter_row(d):
    return {
        "id": d["id"],
        "patient": grab(d, "subject.reference", apply=ref_id, default=DROP.THIS_OBJECT),
        "start": grab(d, "period.start", apply=date_only),
        "code": coalesce(
            d, f'type[0].coding[system="{SNOMED}"][0].code', "type[0].coding[0].code"
        ),
        "description": coalesce(
            d,
            "type[0].coding[0].display",
            f'type[0].coding[system="{SNOMED}"][0].display',
            "type[0].text",
            default="Unknown",
        ),
        "cost": str(grab(d, f'extension[url="{COST_URL}"][0].valueDecimal', default=0)),
    }


def test_bundle_routes_into_tables_by_resource_type(resources):
    by_type = resources.group_by("resourceType")

    assert list(by_type) == ["Patient", "Encounter"]
    assert by_type["Patient"].grab("id") == ["pat-1", "pat-2"]
    assert len(by_type["Encounter"]) == 3


def test_nested_resource_maps_to_flat_row_with_fallbacks(resources):
    rows = resources.filter(lambda r: r["resourceType"] == "Encounter").map(
        encounter_row
    )

    assert rows.to_list() == [
        {
            "id": "enc-1",
            "patient": "pat-1",
            "start": "2024-03-01",
            "code": "185349003",
            "description": "Checkup",
            "cost": "129.5",
        },
        {
            "id": "enc-2",
            "patient": "pat-2",
            "start": "2024-05-12",
            "code": "L9",
            "description": "Walk-in",
            "cost": "0",
        },
    ]


def test_rows_join_to_parent_table_by_id(resources):
    by_type = resources.group_by("resourceType")
    patients = by_type["Patient"].index_by("id")

    @mapper
    def visit_with_age_context(d):
        patient = patients.get(grab(d, "patient"), {})
        return {
            "encounter": d["id"],
            "birth_date": grab(patient, "birthDate"),
            "first_city": grab(patient, "address[0].city"),
        }

    rows = by_type["Encounter"].map(encounter_row).map(visit_with_age_context)

    assert rows.to_list() == [
        {"encounter": "enc-1", "birth_date": "1980-04-02", "first_city": "Springfield"},
        {"encounter": "enc-2", "birth_date": "1975-11-30"},
    ]


def test_one_resource_fans_out_to_rows_in_several_tables():
    panel = Table(
        [
            {
                "id": "obs-1",
                "subject": {"reference": "Patient/pat-1"},
                "component": [
                    {"code": {"text": "systolic"}, "valueQuantity": {"value": 120}},
                    {"code": {"text": "diastolic"}, "valueQuantity": {"value": 80}},
                    {"code": {"text": "pulse"}},
                ],
            }
        ]
    )

    @mapper
    def measurement(component, parent_id):
        return {
            "_table": "measurement",
            "parent": parent_id,
            "name": grab(component, "code.text"),
            "value": grab(component, "valueQuantity.value", default=DROP.THIS_OBJECT),
        }

    def to_rows(obs):
        header = {
            "_table": "observation",
            "id": obs["id"],
            "patient": grab(obs, "subject.reference", apply=ref_id),
        }
        return [
            header,
            *(measurement(c, obs["id"]) for c in grab(obs, "component", default=[])),
        ]

    tables = panel.flat_map(to_rows).group_by("_table")

    assert tables["observation"].to_list() == [
        {"_table": "observation", "id": "obs-1", "patient": "pat-1"}
    ]
    assert tables["measurement"].grab("name") == ["systolic", "diastolic"]
    assert tables["measurement"].grab("value") == [120, 80]


def test_nested_extension_values():
    org = {
        "extension": [
            {"url": "http://example.org/ext/other", "valueString": "ignored"},
            {
                "url": STATS_URL,
                "extension": [
                    {"url": "revenue", "valueDecimal": 1500.25},
                    {"url": "utilization", "valueInteger": 42},
                ],
            },
        ]
    }

    @mapper
    def org_row(d):
        stats = f'extension[url="{STATS_URL}"][0]'
        return {
            "revenue": grab(d, f'{stats}.extension[url="revenue"][0].valueDecimal'),
            "utilization": grab(
                d, f'{stats}.extension[url="utilization"][0].valueInteger'
            ),
            "missing": grab(d, f'{stats}.extension[url="payroll"][0].valueDecimal'),
        }

    assert org_row(org) == {"revenue": 1500.25, "utilization": 42}


def test_flat_row_maps_back_to_nested_resource_without_empty_parts():
    @mapper
    def row_to_condition(row):
        return {
            "resourceType": "Condition",
            "subject": {"reference": f"Patient/{row['patient']}"},
            "code": {
                "coding": [
                    {
                        "system": SNOMED,
                        "code": row["code"],
                        "display": row["description"],
                    }
                ]
            },
            "onsetDateTime": row["start"],
            "abatementDateTime": row["stop"],
            "note": [{"text": row["note"]}],
            "verified": KEEP(row["verified"]),
        }

    row = {
        "patient": "pat-1",
        "code": "44054006",
        "description": "Diabetes",
        "start": "2020-01-01",
        "stop": "",
        "note": "",
        "verified": None,
    }
    resource = row_to_condition(row)

    assert resource == {
        "resourceType": "Condition",
        "subject": {"reference": "Patient/pat-1"},
        "code": {
            "coding": [{"system": SNOMED, "code": "44054006", "display": "Diabetes"}]
        },
        "onsetDateTime": "2020-01-01",
        "verified": None,
    }

    @mapper
    def condition_to_row(d):
        return {
            "patient": grab(d, "subject.reference", apply=ref_id),
            "code": grab(d, f'code.coding[system="{SNOMED}"][0].code'),
            "description": grab(d, "code.coding[0].display"),
            "start": grab(d, "onsetDateTime"),
        }

    assert condition_to_row(resource) == {
        "patient": "pat-1",
        "code": "44054006",
        "description": "Diabetes",
        "start": "2020-01-01",
    }


def test_code_lookup_with_default():
    gender = {"male": "M", "female": "F"}

    @mapper
    def person(d):
        return {"id": d["id"], "gender": gender.get(grab(d, "gender"), "UNK")}

    out = Table(
        [{"id": "a", "gender": "female"}, {"id": "b", "gender": "other"}, {"id": "c"}]
    ).map(person)
    assert out.grab("gender") == ["F", "UNK", "UNK"]


def test_strict_mode_flags_typos_but_allows_fallbacks(resources):
    encounter = resources[2]

    with mapping_context(strict=True):
        assert coalesce(encounter, "type[0].text", "type[0].coding[0].code") == "L1"
        with pytest.raises(KeyError):
            grab(encounter, "subjet.reference")
