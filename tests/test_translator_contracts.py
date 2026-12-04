from __future__ import annotations

import pytest
from pydantic import ValidationError

from agents.generator.translator.contracts import (
    KEREVAL_BLOCKED_KEYWORDS,
    ApiOperation,
    LocalizedDefect,
    ParsedOpenApiOperation,
    ParsedOpenApiParameter,
    ParsedOpenApiSpec,
    TranslatorConstraints,
    TranslatorOutput,
)


def test_translator_output_valid_translated_strict_7_fields() -> None:
    output = TranslatorOutput(
        scenario_id="SCEN-ITEM-001",
        status="translated",
        test_name="SCEN-ITEM-001 Retrieve existing items",
        robot_code="*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\nSCEN-ITEM-001\n    GET    ${baseUrl}/items    expected_status=200\n",
        assumptions=[],
        unsupported_reason=None,
        api_operation=ApiOperation(
            method="get",
            path="/items",
            operation_id="getItems",
        ),
    )

    dumped = output.model_dump()
    assert set(dumped.keys()) == {
        "scenario_id",
        "status",
        "test_name",
        "robot_code",
        "assumptions",
        "unsupported_reason",
        "api_operation",
    }
    assert output.api_operation is not None
    assert output.api_operation.method == "GET"


def test_translator_output_valid_not_translated() -> None:
    output = TranslatorOutput(
        scenario_id="SCEN-ERR-001",
        status="not_translated",
        test_name="SCEN-ERR-001 Missing endpoint",
        robot_code="",
        assumptions=[],
        unsupported_reason="Endpoint not found in OpenAPI specification.",
        api_operation=None,
    )
    assert output.status == "not_translated"
    assert output.robot_code == ""
    assert output.api_operation is None


def test_translator_output_forbids_extra_fields() -> None:
    with pytest.raises(ValidationError):
        TranslatorOutput(
            scenario_id="SCEN-001",
            status="translated",
            test_name="Test",
            robot_code="*** Test Cases ***\nTest\n    Log    ok\n",
            assumptions=[],
            unsupported_reason=None,
            api_operation=None,
            model_used="gemini-4-hydrogen",  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError):
        ApiOperation(
            method="GET",
            path="/items",
            operation_id="getItems",
            extra_field="forbidden",  # type: ignore[call-arg]
        )


def test_translator_output_rejects_invalid_status_such_as_partial() -> None:
    with pytest.raises(ValidationError):
        TranslatorOutput(
            scenario_id="SCEN-001",
            status="partial",  # type: ignore[arg-type]
            test_name="Partial test",
            robot_code="*** Test Cases ***\nT\n    Log    x\n",
            assumptions=[],
            unsupported_reason=None,
            api_operation=None,
        )


def test_not_translated_requires_empty_robot_code_and_non_empty_reason() -> None:
    with pytest.raises(ValidationError):
        TranslatorOutput(
            scenario_id="SCEN-001",
            status="not_translated",
            test_name="Refused",
            robot_code="*** Test Cases ***\nShould fail",
            assumptions=[],
            unsupported_reason="Missing auth.",
            api_operation=None,
        )

    with pytest.raises(ValidationError):
        TranslatorOutput(
            scenario_id="SCEN-001",
            status="not_translated",
            test_name="Refused",
            robot_code="",
            assumptions=[],
            unsupported_reason=None,
            api_operation=None,
        )

    with pytest.raises(ValidationError):
        TranslatorOutput(
            scenario_id="SCEN-001",
            status="not_translated",
            test_name="Refused",
            robot_code="",
            assumptions=[],
            unsupported_reason="   ",
            api_operation=None,
        )


def test_translated_requires_none_unsupported_reason_and_non_empty_robot_code() -> None:
    with pytest.raises(ValidationError):
        TranslatorOutput(
            scenario_id="SCEN-001",
            status="translated",
            test_name="Ok",
            robot_code="*** Test Cases ***\nOk\n    Log    1",
            assumptions=[],
            unsupported_reason="Should be None",
            api_operation=None,
        )

    with pytest.raises(ValidationError):
        TranslatorOutput(
            scenario_id="SCEN-001",
            status="translated",
            test_name="Ok",
            robot_code="   ",
            assumptions=[],
            unsupported_reason=None,
            api_operation=None,
        )


def test_constraints_and_parsed_openapi_models_forbid_extra_fields() -> None:
    constraints = TranslatorConstraints()
    assert constraints.base_url_var == "${baseUrl}"
    assert constraints.strict_mode is True

    with pytest.raises(ValidationError):
        TranslatorConstraints(unknown_flag=True)  # type: ignore[call-arg]

    param = ParsedOpenApiParameter(name="itemId", location="path", required=True, schema_type="string")
    op = ParsedOpenApiOperation(
        method="GET",
        path="/items/{itemId}",
        operation_id="getItem",
        has_explicit_operation_id=True,
        statuses=["200", "404"],
        parameters=[param],
        response_schemas={"200": True, "404": False},
    )
    spec = ParsedOpenApiSpec(valid=True, format="yaml", version="3.0.3", title="API", operations=[op])
    assert spec.operations[0].parameters[0].location == "path"
    assert spec.operations[0].response_schemas == {"200": True, "404": False}

    with pytest.raises(ValidationError):
        ParsedOpenApiSpec(valid=True, format="yaml", unknown=1)  # type: ignore[call-arg]


def test_blocked_keywords_and_localized_defect_contract() -> None:
    assert "Evaluate" in KEREVAL_BLOCKED_KEYWORDS
    assert "Import Library" in KEREVAL_BLOCKED_KEYWORDS

    defect = LocalizedDefect(
        file="generated.robot",
        line=12,
        rule_id="ERR-GEN-003",
        message="Missing teardown block.",
    )
    assert defect.line == 12

    with pytest.raises(ValidationError):
        LocalizedDefect(
            file="generated.robot",
            line=12,
            rule_id="ERR-GEN-003",
            message="Missing teardown block.",
            extra="forbidden",  # type: ignore[call-arg]
        )

