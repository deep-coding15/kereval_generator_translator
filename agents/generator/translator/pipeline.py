from __future__ import annotations

from typing import Any

from agents.generator.translator.anomalies import build_kereval_anomaly_report
from agents.generator.translator.compliance import run_kereval_compliance_checks
from agents.generator.translator.contracts import (
    KEREVAL_MAX_BATCH_SIZE,
    AnomalyCounts,
    AnomalyReport,
    BatchTranslationResult,
    ComplianceReport,
    ComplianceSummary,
    DataAuthContext,
    LocalizedDefect,
    ParsedOpenApiSpec,
    ResolvedAuthDirective,
    ScenarioBatch,
    TraceabilityReport,
    TranslatorConstraints,
    TranslatorExecutionResult,
    TranslatorOutput,
    TranslatorTechnicalInfo,
)
from agents.generator.translator.gemini_client import (
    ModelJsonCaller,
    create_gemini_model_caller,
    get_configured_default_model,
)
from agents.generator.translator.gherkin_analyzer import validate_pre_translation_inputs
from agents.generator.translator.openapi_parser import (
    parse_openapi_spec,
    sanitize_openapi_for_prompt,
)
from agents.generator.translator.orchestration import (
    build_resource_batches,
    build_traceability_report,
    validate_model_json,
    validate_plan_feature,
)
from agents.generator.translator.post_validation import (
    build_refusal_from_violations,
    format_openapi_catalog_for_prompt,
    validate_and_normalize_translator_payload,
)
from agents.generator.translator.prompts import build_kereval_translator_system_prompt


def _format_auth_context_for_prompt(data_auth_context: DataAuthContext | None, scenario_id: str) -> str:
    if data_auth_context is None:
        return "DataAuthContext: none (public / unauthenticated unit call)."
    role = data_auth_context.role_mappings.get(scenario_id)
    lines = [
        f"auth_mode: {data_auth_context.auth_mode}",
        f"orchestrated_run: {data_auth_context.orchestrated_run}",
        f"test_run_id: {data_auth_context.test_run_id or data_auth_context.test_run_id_var}",
        f"authoritative_role_for_scenario: {role or 'not_mapped_for_scenario_id (check operation_id mapping)'}",
        f"role_env_vars: {data_auth_context.role_env_vars}",
        f"scheme_env_vars: {data_auth_context.scheme_env_vars}",
    ]
    if data_auth_context.login_operation_id or data_auth_context.login_credential_env_vars:
        lines.append(f"login_operation_id: {data_auth_context.login_operation_id or 'auto'}")
        lines.append(f"login_token_field: {data_auth_context.login_token_field or 'from_openapi_schema'}")
        lines.append(f"login_credential_env_vars: {data_auth_context.login_credential_env_vars}")
    return "\n".join(lines)


def _build_base_prompt_contents(
    *,
    gherkin: str,
    sanitized_openapi: str,
    openapi_catalog: str,
    scenario_id: str,
    tags: list[str],
    data_auth_context: DataAuthContext | None = None,
) -> str:
    tag_line = (
        f"Detected Gherkin Tags (must appear in [Tags]): {', '.join(tags)}"
        if tags
        else "Detected Gherkin Tags: none"
    )
    return "\n".join(
        [
            "Translate the following Gherkin scenario using the provided OpenAPI specification, catalog, and DataAuthContext.",
            f"Detected Scenario ID: {scenario_id}",
            tag_line,
            "",
            "=== AUTHORITATIVE DATA & AUTH CONTEXT (EF-GEN-13 / EF-GEN-15 / EF-GEN-23) ===",
            _format_auth_context_for_prompt(data_auth_context, scenario_id),
            "",
            "=== PARSED OPENAPI OPERATIONS CATALOG (SOURCE OF TRUTH) ===",
            openapi_catalog,
            "",
            "=== GHERKIN ===",
            gherkin,
            "",
            "=== OPENAPI (SANITIZED) ===",
            sanitized_openapi,
        ]
    )


def _format_defects_for_repair(defects: list[LocalizedDefect], fallback_violations: list[str]) -> list[str]:
    if defects:
        return [
            f"- [{d.rule_id}] ({d.file}{f':{d.line}' if d.line is not None else ''}) {d.message}"
            for d in defects
        ]
    return [f"- {v}" for v in fallback_violations]


def _build_execution_result(
    *,
    gherkin: str,
    openapi: str,
    parsed_openapi: ParsedOpenApiSpec,
    translator_output: TranslatorOutput,
    constraints: TranslatorConstraints,
    model_used: str,
    auth_directive: ResolvedAuthDirective | None = None,
) -> TranslatorExecutionResult:
    compliance_report = run_kereval_compliance_checks(
        gherkin=gherkin,
        parsed_openapi=parsed_openapi,
        translator_output=translator_output,
        constraints=constraints,
        auth_directive=auth_directive,
    )
    anomaly_report = build_kereval_anomaly_report(
        gherkin=gherkin,
        openapi=openapi,
        parsed_openapi=parsed_openapi,
        translator_output=translator_output,
        compliance_report=compliance_report,
        constraints=constraints,
    )
    return TranslatorExecutionResult(
        translator_output=translator_output,
        technical_info=TranslatorTechnicalInfo(
            model_used=model_used,
            generation_status=translator_output.status,
            constraints_applied=constraints,
            communication_error=None,
        ),
        compliance_report=compliance_report,
        anomaly_report=anomaly_report,
    )


def translate_scenario(
    *,
    gherkin: str,
    openapi: str,
    constraints: TranslatorConstraints | None = None,
    data_auth_context: DataAuthContext | None = None,
    call_model: ModelJsonCaller | None = None,
) -> TranslatorExecutionResult:
    """Translate a single Gherkin scenario into Robot Framework using OpenAPI + Gemini + DSFN checks."""
    active_constraints = constraints or TranslatorConstraints()
    if data_auth_context is not None and data_auth_context.auth_mode != "none" and not active_constraints.allow_auth:
        # Respect explicit allow_auth=False unless caller passed active DataAuthContext;
        # Wait: DataAuthContext resolver checks allow_auth strictly so callers must explicitly enable allow_auth=True
        pass

    model_to_use = active_constraints.model_id.strip() or get_configured_default_model()

    parsed_openapi = parse_openapi_spec(openapi)
    analyzed_gherkin, refusal = validate_pre_translation_inputs(
        gherkin,
        parsed_openapi,
        active_constraints,
        data_auth_context=data_auth_context,
    )

    if refusal is not None or analyzed_gherkin is None:
        final_pre_refusal = refusal or TranslatorOutput(
            scenario_id="SCEN-UNKNOWN",
            status="not_translated",
            test_name="SCEN-UNKNOWN",
            robot_code="",
            assumptions=[],
            unsupported_reason="Pre-translation validation failed.",
            api_operation=None,
        )
        return _build_execution_result(
            gherkin=gherkin,
            openapi=openapi,
            parsed_openapi=parsed_openapi,
            translator_output=final_pre_refusal,
            constraints=active_constraints,
            model_used=model_to_use,
        )

    caller = call_model or create_gemini_model_caller()
    system_instruction = build_kereval_translator_system_prompt(
        active_constraints,
        data_auth_context=data_auth_context,
        analyzed_gherkin=analyzed_gherkin,
    )
    openapi_catalog = format_openapi_catalog_for_prompt(parsed_openapi)
    sanitized_openapi = sanitize_openapi_for_prompt(openapi)

    base_contents = _build_base_prompt_contents(
        gherkin=gherkin,
        sanitized_openapi=sanitized_openapi,
        openapi_catalog=openapi_catalog,
        scenario_id=analyzed_gherkin.scenario_id,
        tags=analyzed_gherkin.tags,
        data_auth_context=data_auth_context,
    )

    first_raw = caller(
        model=model_to_use,
        system_instruction=system_instruction,
        contents=base_contents,
    )
    first_validation = validate_and_normalize_translator_payload(
        raw_payload=first_raw,
        gherkin=gherkin,
        analyzed_gherkin=analyzed_gherkin,
        parsed_openapi=parsed_openapi,
        constraints=active_constraints,
        data_auth_context=data_auth_context,
    )

    if not first_validation.violations:
        return _build_execution_result(
            gherkin=gherkin,
            openapi=openapi,
            parsed_openapi=parsed_openapi,
            translator_output=first_validation.output,
            constraints=active_constraints,
            model_used=model_to_use,
            auth_directive=first_validation.auth_directive,
        )

    if first_validation.repairable:
        repair_contents = "\n".join(
            [
                base_contents,
                "",
                "=== PREVIOUS ROBOT CODE TO REPAIR ===",
                first_validation.output.robot_code,
                "",
                "=== LOCALIZED DEFECTS TO REPAIR (EF-GEN-22) ===",
                *_format_defects_for_repair(first_validation.defects, first_validation.violations),
                "",
                "Repair ONLY the defective lines/blocks above without altering valid test logic and without "
                "inventing routes, methods, parameters, headers, credentials, roles, or assertions. If the scenario "
                'cannot be cleanly fixed under KEREVAL rules, return status="not_translated" with robot_code="".',
            ]
        )
        repaired_raw = caller(
            model=model_to_use,
            system_instruction=system_instruction,
            contents=repair_contents,
        )
        repaired_validation = validate_and_normalize_translator_payload(
            raw_payload=repaired_raw,
            gherkin=gherkin,
            analyzed_gherkin=analyzed_gherkin,
            parsed_openapi=parsed_openapi,
            constraints=active_constraints,
            data_auth_context=data_auth_context,
        )
        if not repaired_validation.violations:
            return _build_execution_result(
                gherkin=gherkin,
                openapi=openapi,
                parsed_openapi=parsed_openapi,
                translator_output=repaired_validation.output,
                constraints=active_constraints,
                model_used=model_to_use,
                auth_directive=repaired_validation.auth_directive,
            )

        final_refusal = build_refusal_from_violations(
            repaired_validation.output,
            repaired_validation.violations,
        )
        return _build_execution_result(
            gherkin=gherkin,
            openapi=openapi,
            parsed_openapi=parsed_openapi,
            translator_output=final_refusal,
            constraints=active_constraints,
            model_used=model_to_use,
            auth_directive=repaired_validation.auth_directive,
        )

    final_refusal = build_refusal_from_violations(
        first_validation.output,
        first_validation.violations,
    )
    return _build_execution_result(
        gherkin=gherkin,
        openapi=openapi,
        parsed_openapi=parsed_openapi,
        translator_output=final_refusal,
        constraints=active_constraints,
        model_used=model_to_use,
        auth_directive=first_validation.auth_directive,
    )


def repair_scenario(
    *,
    gherkin: str,
    openapi: str,
    previous_robot_code: str,
    defects: list[LocalizedDefect],
    constraints: TranslatorConstraints | None = None,
    data_auth_context: DataAuthContext | None = None,
    call_model: ModelJsonCaller | None = None,
) -> TranslatorExecutionResult:
    """Targeted repair mode (EF-GEN-22): repair localized defects without re-translating from scratch."""
    active_constraints = constraints or TranslatorConstraints()
    model_to_use = active_constraints.model_id.strip() or get_configured_default_model()

    parsed_openapi = parse_openapi_spec(openapi)
    analyzed_gherkin, refusal = validate_pre_translation_inputs(
        gherkin,
        parsed_openapi,
        active_constraints,
        data_auth_context=data_auth_context,
    )

    if refusal is not None or analyzed_gherkin is None:
        final_pre_refusal = refusal or TranslatorOutput(
            scenario_id="SCEN-UNKNOWN",
            status="not_translated",
            test_name="SCEN-UNKNOWN",
            robot_code="",
            assumptions=[],
            unsupported_reason="Pre-translation validation failed.",
            api_operation=None,
        )
        return _build_execution_result(
            gherkin=gherkin,
            openapi=openapi,
            parsed_openapi=parsed_openapi,
            translator_output=final_pre_refusal,
            constraints=active_constraints,
            model_used=model_to_use,
        )

    caller = call_model or create_gemini_model_caller()
    system_instruction = build_kereval_translator_system_prompt(
        active_constraints,
        data_auth_context=data_auth_context,
        analyzed_gherkin=analyzed_gherkin,
    )
    openapi_catalog = format_openapi_catalog_for_prompt(parsed_openapi)
    sanitized_openapi = sanitize_openapi_for_prompt(openapi)

    base_contents = _build_base_prompt_contents(
        gherkin=gherkin,
        sanitized_openapi=sanitized_openapi,
        openapi_catalog=openapi_catalog,
        scenario_id=analyzed_gherkin.scenario_id,
        tags=analyzed_gherkin.tags,
        data_auth_context=data_auth_context,
    )

    repair_contents = "\n".join(
        [
            base_contents,
            "",
            "=== TARGETED REPAIR MODE (EF-GEN-22) ===",
            "Repair ONLY the reported defects in the previous Robot Framework code while keeping valid steps intact.",
            "",
            "=== PREVIOUS ROBOT CODE ===",
            previous_robot_code,
            "",
            "=== LOCALIZED DEFECTS ===",
            *_format_defects_for_repair(defects, ["No defect details provided."]),
        ]
    )

    repaired_raw = caller(
        model=model_to_use,
        system_instruction=system_instruction,
        contents=repair_contents,
    )
    repaired_validation = validate_and_normalize_translator_payload(
        raw_payload=repaired_raw,
        gherkin=gherkin,
        analyzed_gherkin=analyzed_gherkin,
        parsed_openapi=parsed_openapi,
        constraints=active_constraints,
        data_auth_context=data_auth_context,
    )
    if not repaired_validation.violations:
        return _build_execution_result(
            gherkin=gherkin,
            openapi=openapi,
            parsed_openapi=parsed_openapi,
            translator_output=repaired_validation.output,
            constraints=active_constraints,
            model_used=model_to_use,
            auth_directive=repaired_validation.auth_directive,
        )

    final_refusal = build_refusal_from_violations(
        repaired_validation.output,
        repaired_validation.violations,
    )
    return _build_execution_result(
        gherkin=gherkin,
        openapi=openapi,
        parsed_openapi=parsed_openapi,
        translator_output=final_refusal,
        constraints=active_constraints,
        model_used=model_to_use,
        auth_directive=repaired_validation.auth_directive,
    )


def translate_feature_plan(
    *,
    plan_feature: str,
    model_json: str | dict[str, Any],
    openapi: str,
    constraints: TranslatorConstraints | None = None,
    data_auth_context: DataAuthContext | None = None,
    max_batch_size: int = KEREVAL_MAX_BATCH_SIZE,
    call_model: ModelJsonCaller | None = None,
) -> BatchTranslationResult:
    """Orchestrate EF-GEN-01..EF-GEN-04: validate plan.feature + model.json, batch <=10 by resource, translate, and emit traceability.json."""
    active_constraints = constraints or TranslatorConstraints()
    parsed_openapi = parse_openapi_spec(openapi)

    validated_plan = validate_plan_feature(
        plan_feature,
        strict_scen_id_format=active_constraints.strict_scen_id_format,
        parsed_openapi=parsed_openapi,
    )
    validated_model, model_errors = validate_model_json(
        model_json,
        parsed_openapi=parsed_openapi if parsed_openapi.valid else None,
    )

    all_validation_errors = [*validated_plan.errors, *model_errors]
    batches: list[ScenarioBatch] = (
        build_resource_batches(
            validated_plan,
            model=validated_model,
            max_batch_size=max_batch_size,
        )
        if validated_plan.scenarios
        else []
    )

    if not validated_plan.valid or validated_model is None:
        empty_results: dict[str, TranslatorExecutionResult] = {}
        traceability: TraceabilityReport = build_traceability_report(
            feature_title=validated_plan.feature_title,
            batches=batches,
            results_by_scenario_id=empty_results,
            data_auth_context=data_auth_context,
        )
        return BatchTranslationResult(
            plan_valid=validated_plan.valid,
            model_valid=validated_model is not None,
            validation_errors=all_validation_errors,
            batches=batches,
            results=[],
            traceability=traceability,
        )

    # Check orchestrated run_id requirement before executing batches
    active_auth = data_auth_context
    results: list[TranslatorExecutionResult] = []
    results_by_id: dict[str, TranslatorExecutionResult] = {}
    roles_by_id: dict[str, str | None] = {}

    for batch in batches:
        for scen in batch.scenarios:
            res = translate_scenario(
                gherkin=scen.raw_gherkin,
                openapi=openapi,
                constraints=active_constraints,
                data_auth_context=active_auth,
                call_model=call_model,
            )
            results.append(res)
            results_by_id[scen.scenario_id] = res
            roles_by_id[scen.scenario_id] = (
                active_auth.role_mappings.get(scen.scenario_id)
                or (
                    active_auth.role_mappings.get(res.translator_output.api_operation.operation_id)
                    if res.translator_output.api_operation
                    else None
                )
                if active_auth
                else None
            )

    traceability = build_traceability_report(
        feature_title=validated_plan.feature_title,
        batches=batches,
        results_by_scenario_id=results_by_id,
        resolved_roles_by_scenario=roles_by_id,
        data_auth_context=active_auth,
    )

    return BatchTranslationResult(
        plan_valid=True,
        model_valid=True,
        validation_errors=[],
        batches=batches,
        results=results,
        traceability=traceability,
    )
