from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from agents.generator.translator.contracts import (
    KEREVAL_MAX_BATCH_SIZE,
    DataAuthContext,
    KerevalModelDocument,
    LocalizedDefect,
    ParsedOpenApiSpec,
    PlanScenarioItem,
    ScenarioBatch,
    TraceabilityEntry,
    TraceabilityReport,
    TranslatorExecutionResult,
    ValidatedFeaturePlan,
)
from agents.generator.translator.gherkin_analyzer import analyze_gherkin_input

_FEATURE_HEADER_RE = re.compile(r"^\s*(?:Feature|Fonctionnalité|Fonctionnalite)\s*:\s*(.*)$", re.IGNORECASE)
_SCENARIO_START_RE = re.compile(
    r"^\s*(?:Scenario Outline|Scenario Template|Scenario|Plan du scénario|Scénario)\s*:\s*(.*)$",
    re.IGNORECASE,
)
_HTTP_STEP_PATH_RE = re.compile(r"\b(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(/[^\s]+)", re.IGNORECASE)


def _infer_resource_from_scenario(
    steps: list[str],
    parsed_openapi: ParsedOpenApiSpec | None = None,
) -> str:
    for step in steps:
        m = _HTTP_STEP_PATH_RE.search(step)
        if not m:
            continue
        raw_path = m.group(1).split("?")[0]
        if parsed_openapi and parsed_openapi.valid:
            for op in parsed_openapi.operations:
                if op.path == raw_path:
                    return op.resource_name or "general"
            segs = [s for s in raw_path.split("/") if s and not s.startswith("{")]
            if segs:
                for op in parsed_openapi.operations:
                    op_segs = [s for s in op.path.split("/") if s and not s.startswith("{")]
                    if op_segs and op_segs[0].lower() == segs[0].lower():
                        return op.resource_name or segs[0].lower()
                return segs[0].lower()
        segs = [s for s in raw_path.split("/") if s and not s.startswith("{")]
        if segs:
            return segs[0].lower()
    return "general"


def validate_plan_feature(
    plan_text: str,
    *,
    strict_scen_id_format: bool = True,
    parsed_openapi: ParsedOpenApiSpec | None = None,
) -> ValidatedFeaturePlan:
    """Parse and validate a multi-scenario plan.feature document (EF-GEN-01 / EF-GEN-02)."""
    if not plan_text or not plan_text.strip():
        return ValidatedFeaturePlan(
            valid=False,
            errors=[
                LocalizedDefect(
                    file="plan.feature",
                    line=1,
                    rule_id="EF-GEN-01",
                    message="plan.feature is empty.",
                )
            ],
        )

    lines = plan_text.splitlines()
    feature_title = ""
    feature_tags: list[str] = []
    saw_feature_header = False

    pending_tags: list[str] = []
    blocks: list[tuple[int, list[str], list[str]]] = []
    current_start: int | None = None
    current_lines: list[str] = []
    current_tags: list[str] = []

    for idx, raw_line in enumerate(lines, start=1):
        trimmed = raw_line.strip()
        if not trimmed or trimmed.startswith("#"):
            if current_start is not None:
                current_lines.append(raw_line)
            continue

        feat_m = _FEATURE_HEADER_RE.match(trimmed)
        if feat_m and not saw_feature_header:
            saw_feature_header = True
            feature_title = (feat_m.group(1) or "").strip()
            feature_tags = list(pending_tags)
            pending_tags = []
            continue

        if trimmed.startswith("@"):
            if current_start is not None and not any(
                _SCENARIO_START_RE.match(l.strip()) for l in current_lines[-1:]
            ):
                # New scenario tag group starts after previous scenario body
                blocks.append((current_start, current_tags, current_lines))
                current_start = None
                current_lines = []
                current_tags = []
            pending_tags.append(raw_line)
            continue

        if _SCENARIO_START_RE.match(trimmed):
            if current_start is not None:
                blocks.append((current_start, current_tags, current_lines))
            current_start = idx - len(pending_tags)
            current_tags = [*feature_tags, *pending_tags]
            current_lines = [raw_line]
            pending_tags = []
            continue

        if current_start is not None:
            current_lines.append(raw_line)

    if current_start is not None:
        blocks.append((current_start, current_tags, current_lines))

    errors: list[LocalizedDefect] = []
    if not saw_feature_header:
        errors.append(
            LocalizedDefect(
                file="plan.feature",
                line=1,
                rule_id="EF-GEN-01",
                message='plan.feature is missing a "Feature:" header.',
            )
        )

    if not blocks:
        errors.append(
            LocalizedDefect(
                file="plan.feature",
                line=1,
                rule_id="EF-GEN-01",
                message="plan.feature declares zero Scenario / Scenario Outline blocks.",
            )
        )
        return ValidatedFeaturePlan(valid=False, feature_title=feature_title, scenarios=[], errors=errors)

    scenarios: list[PlanScenarioItem] = []
    seen_ids: dict[str, int] = {}

    for start_line, tag_lines, body_lines in blocks:
        raw_block = "\n".join([*tag_lines, *body_lines]).strip()
        analyzed = analyze_gherkin_input(raw_block, strict_scen_id_format=strict_scen_id_format)

        item_err: str | None = None
        if analyzed.invalid_scen_id_format:
            item_err = (
                f"ERR-GEN-001: Invalid SCEN identifier '@{analyzed.scenario_id}' at line {start_line}; "
                "expected strict format SCEN-<RES>-<NNN>."
            )
            errors.append(
                LocalizedDefect(
                    file="plan.feature",
                    line=start_line,
                    rule_id="ERR-GEN-001",
                    message=item_err,
                )
            )
        elif not analyzed.has_explicit_scen_id:
            item_err = (
                f"ERR-GEN-001: Missing explicit @SCEN-<RES>-<NNN> identifier at line {start_line}. "
                "Identifiers are never invented (EF-GEN-02)."
            )
            errors.append(
                LocalizedDefect(
                    file="plan.feature",
                    line=start_line,
                    rule_id="ERR-GEN-001",
                    message=item_err,
                )
            )
        elif analyzed.scenario_id in seen_ids:
            item_err = (
                f'ERR-GEN-001: Duplicate scenario identifier "{analyzed.scenario_id}" '
                f"(first declared at line {seen_ids[analyzed.scenario_id]})."
            )
            errors.append(
                LocalizedDefect(
                    file="plan.feature",
                    line=start_line,
                    rule_id="ERR-GEN-001",
                    message=item_err,
                )
            )
        else:
            seen_ids[analyzed.scenario_id] = start_line

        scen_id = analyzed.scenario_id or f"SCEN-MISSING-LINE-{start_line}"
        scenarios.append(
            PlanScenarioItem(
                scenario_id=scen_id,
                title=analyzed.scenario_title,
                tags=analyzed.tags,
                priority_tags=analyzed.priority_tags,
                steps=analyzed.steps,
                raw_gherkin=raw_block,
                start_line=start_line,
                is_scenario_outline=analyzed.is_scenario_outline,
                has_explicit_scen_id=analyzed.has_explicit_scen_id,
                invalid_scen_id_format=analyzed.invalid_scen_id_format,
                resource_hint=_infer_resource_from_scenario(analyzed.steps, parsed_openapi),
                error=item_err,
            )
        )

    return ValidatedFeaturePlan(
        valid=len(errors) == 0,
        feature_title=feature_title,
        scenarios=scenarios,
        errors=errors,
    )


def validate_model_json(
    raw_model: str | dict[str, Any],
    *,
    parsed_openapi: ParsedOpenApiSpec | None = None,
) -> tuple[KerevalModelDocument | None, list[LocalizedDefect]]:
    """Validate model.json against KerevalModelDocument schema and OpenAPI consistency (EF-GEN-01)."""
    payload: Any
    if isinstance(raw_model, str):
        if not raw_model.strip():
            return None, [
                LocalizedDefect(
                    file="model.json",
                    line=1,
                    rule_id="EF-GEN-01",
                    message="model.json is empty.",
                )
            ]
        try:
            payload = json.loads(raw_model)
        except json.JSONDecodeError as exc:
            return None, [
                LocalizedDefect(
                    file="model.json",
                    line=exc.lineno,
                    rule_id="EF-GEN-01",
                    message=f"Invalid JSON in model.json: {exc.msg}",
                )
            ]
    else:
        payload = raw_model

    try:
        model = KerevalModelDocument.model_validate(payload)
    except ValidationError as exc:
        defects = [
            LocalizedDefect(
                file="model.json",
                line=None,
                rule_id="EF-GEN-01",
                message=f"Schema error at {'.'.join(str(p) for p in err.get('loc', [])) or 'root'}: {err.get('msg')}",
            )
            for err in exc.errors()
        ]
        return None, defects

    if parsed_openapi is not None and parsed_openapi.valid:
        op_sigs = {(op.method, op.path) for op in parsed_openapi.operations}
        op_ids = {op.operation_id for op in parsed_openapi.operations}
        cross_defects: list[LocalizedDefect] = []
        for entry in model.operations:
            if (entry.method, entry.path) not in op_sigs and entry.operation_id not in op_ids:
                cross_defects.append(
                    LocalizedDefect(
                        file="model.json",
                        line=None,
                        rule_id="EF-GEN-01",
                        message=(
                            f'model.json operation "{entry.operation_id}" ({entry.method} {entry.path}) '
                            "does not match any operation in OpenAPI."
                        ),
                    )
                )
        if cross_defects:
            return None, cross_defects

    return model, []


def build_resource_batches(
    plan: ValidatedFeaturePlan,
    *,
    model: KerevalModelDocument | None = None,
    max_batch_size: int = KEREVAL_MAX_BATCH_SIZE,
) -> list[ScenarioBatch]:
    """Group scenarios by API resource and split into batches of at most 10 scenarios (EF-GEN-04)."""
    if max_batch_size <= 0 or max_batch_size > KEREVAL_MAX_BATCH_SIZE:
        raise ValueError(f"max_batch_size must be between 1 and {KEREVAL_MAX_BATCH_SIZE}.")

    resource_by_op_path: dict[str, str] = {}
    if model is not None:
        for op in model.operations:
            segs = [s for s in op.path.split("/") if s and not s.startswith("{")]
            if segs:
                resource_by_op_path[segs[0].lower()] = op.resource.strip().lower() or segs[0].lower()

    grouped: dict[str, list[PlanScenarioItem]] = {}
    for scen in plan.scenarios:
        res_key = resource_by_op_path.get(scen.resource_hint, scen.resource_hint or "general")
        grouped.setdefault(res_key, []).append(scen)

    batches: list[ScenarioBatch] = []
    batch_counter = 1
    for resource_name in grouped:
        items = grouped[resource_name]
        for start in range(0, len(items), max_batch_size):
            chunk = items[start : start + max_batch_size]
            batches.append(
                ScenarioBatch(
                    batch_id=f"BATCH-{batch_counter:03d}",
                    resource=resource_name,
                    scenarios=chunk,
                )
            )
            batch_counter += 1

    return batches


def _extract_first_robot_test_case_name(robot_code: str) -> str | None:
    in_tc = False
    for line in robot_code.splitlines():
        trimmed = line.strip()
        if not trimmed or trimmed.startswith("#"):
            continue
        if re.match(r"^\*\*\*\s+.+\s+\*\*\*$", trimmed):
            in_tc = trimmed.replace("*", "").strip().lower() in {"test cases", "tasks"}
            continue
        if in_tc and not line.startswith((" ", "\t")):
            return trimmed
    return None


def build_traceability_report(
    *,
    feature_title: str,
    batches: list[ScenarioBatch],
    results_by_scenario_id: dict[str, TranslatorExecutionResult],
    resolved_roles_by_scenario: dict[str, str | None] | None = None,
    data_auth_context: DataAuthContext | None = None,
) -> TraceabilityReport:
    """Build strict 1-to-1 traceability.json preserving every translated & refused scenario (EF-GEN-03)."""
    entries: list[TraceabilityEntry] = []
    roles_map = resolved_roles_by_scenario or {}
    auth_mode = data_auth_context.auth_mode if data_auth_context else "none"
    run_id = data_auth_context.test_run_id if data_auth_context else None

    for batch in batches:
        for scen in batch.scenarios:
            res = results_by_scenario_id.get(scen.scenario_id)
            if res is None:
                entries.append(
                    TraceabilityEntry(
                        scenario_id=scen.scenario_id,
                        test_name=f"{scen.scenario_id} {scen.title}".strip(),
                        batch_id=batch.batch_id,
                        resource=batch.resource,
                        status="not_translated",
                        robot_test_case=None,
                        api_operation=None,
                        role=roles_map.get(scen.scenario_id),
                        auth_mode=auth_mode,
                        test_run_id=run_id,
                        validation_accepted=False,
                        unsupported_reason=scen.error or "Scenario was not processed by Translator.",
                        defects=(
                            [
                                LocalizedDefect(
                                    file="plan.feature",
                                    line=scen.start_line,
                                    rule_id="ERR-GEN-001",
                                    message=scen.error,
                                )
                            ]
                            if scen.error
                            else []
                        ),
                    )
                )
                continue

            out = res.translator_output
            defects: list[LocalizedDefect] = []
            for anom in res.anomaly_report.anomalies:
                if anom.severity in {"critical", "major"}:
                    defects.append(
                        LocalizedDefect(
                            file=anom.file,
                            line=anom.line,
                            rule_id=anom.rule_id,
                            message=anom.description,
                        )
                    )

            entries.append(
                TraceabilityEntry(
                    scenario_id=out.scenario_id,
                    test_name=out.test_name,
                    batch_id=batch.batch_id,
                    resource=batch.resource,
                    status=out.status,
                    robot_test_case=(
                        _extract_first_robot_test_case_name(out.robot_code)
                        if out.status == "translated"
                        else None
                    ),
                    api_operation=out.api_operation,
                    role=roles_map.get(scen.scenario_id),
                    auth_mode=auth_mode,
                    test_run_id=run_id,
                    validation_accepted=res.anomaly_report.validation_accepted,
                    unsupported_reason=out.unsupported_reason,
                    defects=defects,
                )
            )

    translated_count = sum(1 for e in entries if e.status == "translated")
    return TraceabilityReport(
        generated_at=datetime.now(timezone.utc).isoformat(),
        feature_title=feature_title,
        total_scenarios=len(entries),
        translated_count=translated_count,
        not_translated_count=len(entries) - translated_count,
        batches_count=len(batches),
        test_run_id=run_id,
        entries=entries,
    )


def serialize_traceability_json(report: TraceabilityReport) -> str:
    return json.dumps(report.model_dump(), indent=2, ensure_ascii=False)
