from __future__ import annotations

import copy
import json

import pytest
from jsonschema import ValidationError

from telos_contracts import (
    CORE_MEASUREMENTS,
    CatalogError,
    examples_dir,
    validate,
    validate_catalog,
)


def system() -> dict:
    return json.loads((examples_dir() / "catalogs" / "system.json").read_text(encoding="utf-8"))


def environment() -> dict:
    path = examples_dir() / "catalogs" / "environment.json"
    return json.loads(path.read_text(encoding="utf-8"))


def slot(catalog: dict, name: str) -> dict:
    return next(s for s in catalog["slots"] if s["name"] == name)


def test_the_example_catalogs_validate():
    assert validate_catalog(system()) == "system_catalog"
    assert validate_catalog(environment()) == "environment_catalog"


def test_the_example_system_catalog_lists_each_slot_of_the_example_submission():
    path = examples_dir() / "episode-001" / "configuration.json"
    configuration = json.loads(path.read_text(encoding="utf-8"))
    assert [s["name"] for s in system()["slots"]] == list(configuration["slots"])
    for name, choice in configuration["slots"].items():
        forms = {f["name"]: f for f in slot(system(), name)["forms"]}
        assert choice["form"] in forms
        assert forms[choice["form"]]["standard"]
        params = {p["name"]: p["example"] for p in forms[choice["form"]]["params"]}
        assert choice["params"] == params
    for name, value in configuration["controls"].items():
        assert system()["controls"][name][0]["name"] == value


def test_each_example_slot_has_null_form_and_one_more_form():
    for s in system()["slots"]:
        names = [f["name"] for f in s["forms"]]
        assert len(names) == 2
        assert "null_form" in names
        assert sum(f["standard"] for f in s["forms"]) == 1


def test_exactly_one_example_form_has_a_param():
    forms = [f for s in system()["slots"] for f in s["forms"] if f["params"]]
    assert len(forms) == 1
    assert len(forms[0]["params"]) == 1


def test_the_example_environment_catalog_has_two_variants_and_one_difficulty_param():
    assert len(environment()["variants"]) == 2
    assert len(environment()["difficulty"]) == 1


def test_two_standard_forms_in_one_slot_fail():
    catalog = system()
    for form in slot(catalog, "interpret")["forms"]:
        form["standard"] = True
    with pytest.raises(CatalogError, match="2 standard forms"):
        validate_catalog(catalog)


def test_no_standard_form_fails():
    catalog = system()
    for form in slot(catalog, "interpret")["forms"]:
        form["standard"] = False
    with pytest.raises(CatalogError, match="0 standard forms"):
        validate_catalog(catalog)


def test_no_null_form_fails():
    catalog = system()
    for form in slot(catalog, "retrieval")["forms"]:
        if form["name"] == "null_form":
            form["name"] = "empty"
    with pytest.raises(CatalogError, match="null_form"):
        validate_catalog(catalog)


def test_two_forms_of_one_name_fail():
    catalog = system()
    forms = slot(catalog, "retrieval")["forms"]
    forms.append(copy.deepcopy(forms[1]))
    with pytest.raises(CatalogError, match="two forms have the name"):
        validate_catalog(catalog)


@pytest.mark.parametrize(
    ("type_name", "example"),
    [("integer", "2000"), ("integer", 2.5), ("integer", True), ("string", 1), ("number", "1")],
)
def test_an_example_of_the_wrong_type_fails(type_name, example):
    catalog = system()
    param = slot(catalog, "selection")["forms"][0]["params"][0]
    param["type"] = type_name
    param["example"] = example
    with pytest.raises(CatalogError, match="is not"):
        validate_catalog(catalog)


@pytest.mark.parametrize(
    ("type_name", "example"),
    [("integer", 7), ("number", 7), ("number", 7.5), ("string", "x"), ("boolean", False)],
)
def test_an_example_of_the_declared_type_passes(type_name, example):
    catalog = system()
    param = slot(catalog, "selection")["forms"][0]["params"][0]
    param["type"] = type_name
    param["example"] = example
    validate_catalog(catalog)


def test_a_difficulty_example_of_the_wrong_type_fails():
    catalog = environment()
    catalog["difficulty"][0]["example"] = "one"
    with pytest.raises(CatalogError, match="is not integer"):
        validate_catalog(catalog)


def test_two_variants_of_one_name_fail():
    catalog = environment()
    catalog["variants"][1]["name"] = catalog["variants"][0]["name"]
    with pytest.raises(CatalogError, match="two variants"):
        validate_catalog(catalog)


def test_two_slots_of_one_name_fail():
    catalog = system()
    catalog["slots"][1]["name"] = catalog["slots"][0]["name"]
    with pytest.raises(CatalogError, match="two slots"):
        validate_catalog(catalog)


def test_the_example_system_catalog_declares_the_four_core_measurements_as_cost():
    roles = {m["name"]: m["role"] for m in system()["measurements"]}
    assert roles == {name: "cost" for name in CORE_MEASUREMENTS}


def test_the_example_environment_catalog_declares_the_progress_count_and_the_score():
    measurements = environment()["measurements"]
    assert [(m["name"], m["role"]) for m in measurements] == [
        ("stages_completed", "progress"), ("score", "progress"),
    ]  # fmt: skip


def test_a_system_catalog_without_a_core_measurement_fails():
    catalog = system()
    catalog["measurements"] = [m for m in catalog["measurements"] if m["name"] != "elapsed_s"]
    with pytest.raises(CatalogError, match="elapsed_s"):
        validate_catalog(catalog)


def test_a_core_measurement_with_another_role_fails():
    catalog = system()
    catalog["measurements"][0]["role"] = "count"
    with pytest.raises(CatalogError, match="role cost"):
        validate_catalog(catalog)


def test_an_environment_catalog_needs_no_core_measurement():
    assert validate_catalog(environment()) == "environment_catalog"


def test_a_catalog_with_no_measurements_list_fails():
    catalog = system()
    del catalog["measurements"]
    with pytest.raises(ValidationError) as error:
        validate_catalog(catalog)
    assert error.value.validator == "required"


def test_an_empty_measurements_list_passes():
    catalog = environment()
    catalog["measurements"] = []
    validate_catalog(catalog)


def test_two_measurements_of_one_name_fail():
    catalog = environment()
    catalog["measurements"].append(copy.deepcopy(catalog["measurements"][0]))
    with pytest.raises(CatalogError, match="two measurements"):
        validate_catalog(catalog)


def test_a_measurement_role_outside_the_list_fails():
    catalog = system()
    catalog["measurements"][0]["role"] = "score"
    with pytest.raises(ValidationError) as error:
        validate_catalog(catalog)
    assert error.value.validator == "enum"


def test_the_environment_measurement_has_the_shape_of_the_system_measurement():
    # The environment schema refers to the measurement definition of the system schema.
    catalog = environment()
    del catalog["measurements"][0]["role"]
    with pytest.raises(ValidationError) as error:
        validate("environment_catalog", catalog)
    assert error.value.validator == "required"


def test_a_schema_error_is_a_validation_error():
    catalog = system()
    del catalog["controls"]["model_id"]
    with pytest.raises(ValidationError):
        validate_catalog(catalog)


def test_the_difficulty_param_has_the_shape_of_a_form_param():
    # The environment schema refers to the param definition of the system schema.
    catalog = environment()
    catalog["difficulty"][0]["type"] = "list"
    with pytest.raises(ValidationError) as error:
        validate("environment_catalog", catalog)
    assert error.value.validator == "enum"


def test_the_example_environment_catalog_declares_the_control_judge_with_stub_first():
    assert [v["name"] for v in environment()["controls"]["judge"]] == ["stub"]


def test_an_environment_catalog_without_controls_fails():
    catalog = environment()
    del catalog["controls"]
    with pytest.raises(ValidationError) as error:
        validate_catalog(catalog)
    assert error.value.validator == "required"


def test_an_environment_control_with_no_value_fails():
    catalog = environment()
    catalog["controls"]["judge"] = []
    with pytest.raises(ValidationError) as error:
        validate_catalog(catalog)
    assert error.value.validator == "minItems"


def test_an_environment_catalog_that_declares_no_control_passes():
    catalog = environment()
    catalog["controls"] = {}
    assert validate_catalog(catalog) == "environment_catalog"


def test_a_system_catalog_without_views_fails():
    catalog = system()
    del catalog["views"]
    with pytest.raises(ValidationError) as error:
        validate_catalog(catalog)
    assert error.value.validator == "required"


def test_two_views_of_one_name_fail():
    catalog = system()
    catalog["views"] = [
        {"name": "loop", "title": "The loop", "description": "The station that runs now."},
        {"name": "loop", "title": "The loop again", "description": "The same name twice."},
    ]
    with pytest.raises(CatalogError, match="two views have the name 'loop'"):
        validate_catalog(catalog)


def test_an_environment_catalog_without_views_fails():
    catalog = environment()
    del catalog["views"]
    with pytest.raises(ValidationError) as error:
        validate_catalog(catalog)
    assert error.value.validator == "required"


def test_an_environment_view_has_the_shape_of_a_system_view():
    catalog = environment()
    catalog["views"] = [{"name": "puzzle", "title": "The puzzle"}]
    with pytest.raises(ValidationError) as error:
        validate_catalog(catalog)
    assert error.value.validator == "required"


def test_two_environment_views_of_one_name_fail():
    catalog = environment()
    catalog["views"] = [
        {"name": "puzzle", "title": "The puzzle", "description": "Where each stage stands."},
        {"name": "puzzle", "title": "The puzzle again", "description": "The same name twice."},
    ]
    with pytest.raises(CatalogError, match="two views have the name 'puzzle'"):
        validate_catalog(catalog)
