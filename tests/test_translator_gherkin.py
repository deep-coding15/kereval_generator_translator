from __future__ import annotations

from agents.generator.translator.contracts import (
    ParsedOpenApiOperation,
    ParsedOpenApiSpec,
    TranslatorConstraints,
)
from agents.generator.translator.gherkin_analyzer import (
    analyze_gherkin_input,
    validate_pre_translation_inputs,
)


def _valid_spec() -> ParsedOpenApiSpec:
    return ParsedOpenApiSpec(
        valid=True,
        format="yaml",
        version="3.0.3",
        title="Items API",
        operations=[
            ParsedOpenApiOperation(
                method="GET",
                path="/items",
                operation_id="listItems",
                has_explicit_operation_id=True,
                statuses=["200"],
                response_schemas={"200": True},
            )
        ],
    )


def test_analyze_gherkin_extracts_strict_scen_id_tags_and_french_steps() -> None:
    gherkin = """
@SCEN-ITEM-001 @P1 @smoke
Scénario: Lister les articles disponibles
  Soit l'API catalogue est prête
  Quand j'envoie une requête GET sur /items
  Alors le code de statut HTTP est 200
"""
    analyzed = analyze_gherkin_input(gherkin, strict_scen_id_format=True)
    assert analyzed.scenario_count == 1
    assert analyzed.scenario_id == "SCEN-ITEM-001"
    assert analyzed.has_explicit_scen_id is True
    assert analyzed.invalid_scen_id_format is False
    assert analyzed.priority_tags == ["P1"]
    assert analyzed.tags == ["SCEN-ITEM-001", "P1", "smoke"]
    assert analyzed.scenario_title == "Lister les articles disponibles"
    assert len(analyzed.steps) == 3
    assert analyzed.is_scenario_outline is False


def test_pre_validation_rejects_missing_scen_id_without_inventing_one() -> None:
    gherkin = """
@P2
Scenario: List items without SCEN tag
  Given the API is ready
  When I send GET /items
  Then the status code is 200
"""
    analyzed, refusal = validate_pre_translation_inputs(gherkin, _valid_spec())
    assert analyzed is None
    assert refusal is not None
    assert refusal.status == "not_translated"
    assert refusal.robot_code == ""
    assert refusal.scenario_id == "SCEN-MISSING"
    assert refusal.unsupported_reason is not None and "ERR-GEN-001" in refusal.unsupported_reason


def test_pre_validation_rejects_malformed_scen_id_when_strict_format_enabled() -> None:
    gherkin = """
@SCEN-1 @P1
Scenario: Short malformed tag
  Given the API is ready
  When I send GET /items
  Then the status code is 200
"""
    analyzed, refusal = validate_pre_translation_inputs(
        gherkin,
        _valid_spec(),
        TranslatorConstraints(strict_scen_id_format=True),
    )
    assert analyzed is None
    assert refusal is not None
    assert refusal.status == "not_translated"
    assert refusal.unsupported_reason is not None and "ERR-GEN-001" in refusal.unsupported_reason

    analyzed_loose, refusal_loose = validate_pre_translation_inputs(
        gherkin,
        _valid_spec(),
        TranslatorConstraints(strict_scen_id_format=False),
    )
    assert refusal_loose is None
    assert analyzed_loose is not None
    assert analyzed_loose.scenario_id == "SCEN-1"
    assert analyzed_loose.has_explicit_scen_id is True


def test_pre_validation_rejects_scenario_outline_and_multi_scenarios() -> None:
    outline = """
@SCEN-ITEM-002 @P2
Scenario Outline: Query items by status
  When I request GET /items?status=<status>
  Then the response status is <code>

  Examples:
    | status | code |
    | active | 200  |
"""
    analyzed, refusal = validate_pre_translation_inputs(outline, _valid_spec())
    assert analyzed is None
    assert refusal is not None
    assert refusal.status == "not_translated"
    assert refusal.unsupported_reason is not None and "ERR-GEN-002" in refusal.unsupported_reason

    multi = """
@SCEN-ITEM-001 @P1
Scenario: First
  When I call GET /items
  Then status is 200

@SCEN-ITEM-002 @P2
Scenario: Second
  When I call GET /items
  Then status is 200
"""
    analyzed_multi, refusal_multi = validate_pre_translation_inputs(multi, _valid_spec())
    assert analyzed_multi is None
    assert refusal_multi is not None
    assert refusal_multi.status == "not_translated"
    assert refusal_multi.unsupported_reason is not None and "EF-GEN-06" in refusal_multi.unsupported_reason


def test_pre_validation_rejects_empty_no_steps_or_invalid_openapi() -> None:
    _, refusal_empty = validate_pre_translation_inputs("   ", _valid_spec())
    assert refusal_empty is not None and refusal_empty.status == "not_translated"

    _, refusal_no_steps = validate_pre_translation_inputs(
        "@SCEN-ITEM-003\nScenario: Empty body",
        _valid_spec(),
    )
    assert refusal_no_steps is not None and refusal_no_steps.status == "not_translated"

    bad_spec = ParsedOpenApiSpec(valid=False, format="invalid", error="Missing paths.")
    _, refusal_spec = validate_pre_translation_inputs(
        "@SCEN-ITEM-004\nScenario: Valid gherkin\n  When I GET /items\n  Then status is 200",
        bad_spec,
    )
    assert refusal_spec is not None and refusal_spec.status == "not_translated"
    assert refusal_spec.unsupported_reason is not None and "Missing paths." in refusal_spec.unsupported_reason

    empty_ops_spec = ParsedOpenApiSpec(valid=True, format="yaml", version="3.0.3", operations=[])
    _, refusal_ops = validate_pre_translation_inputs(
        "@SCEN-ITEM-005\nScenario: Valid gherkin\n  When I GET /items\n  Then status is 200",
        empty_ops_spec,
    )
    assert refusal_ops is not None and refusal_ops.status == "not_translated"
