from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from agents.generator.translator.compliance import (
    inject_test_run_id_header,
    run_kereval_compliance_checks,
    validate_teardown_for_resource_creation,
)
from agents.generator.translator.contracts import (
    KEREVAL_SCHEMA_MODULE,
    AnalyzedGherkin,
    ApiOperation,
    ComplianceReport,
    DataAuthContext,
    LocalizedDefect,
    ParsedOpenApiOperation,
    ParsedOpenApiParameter,
    ParsedOpenApiSpec,
    ResolvedAuthDirective,
    TranslatorConstraints,
    TranslatorOutput,
)
from agents.generator.translator.data_auth import resolve_scenario_auth_directive
from agents.generator.translator.openapi_parser import sanitize_openapi_text


def _format_param_for_prompt(p: ParsedOpenApiParameter) -> str:
    parts = [p.location, "required" if p.required else "optional"]
    c = p.constraints
    if c is not None:
        if c.schema_type:
            parts.append(c.schema_type)
        if c.schema_format:
            parts.append(f"format={c.schema_format}")
        if c.enum_values:
            parts.append(f"enum={c.enum_values}")
        if c.minimum is not None:
            parts.append(f"min={c.minimum}")
        if c.maximum is not None:
            parts.append(f"max={c.maximum}")
        if c.min_length is not None:
            parts.append(f"minLen={c.min_length}")
        if c.max_length is not None:
            parts.append(f"maxLen={c.max_length}")
        if c.pattern:
            parts.append(f"pattern={c.pattern}")
    elif p.schema_type:
        parts.append(p.schema_type)
    if p.example is not None:
        parts.append(f"example={p.example!r}")
    return f"{p.name} ({', '.join(parts)})"


def format_openapi_catalog_for_prompt(parsed_openapi: ParsedOpenApiSpec) -> str:
    """Format a compact, sanitized OpenAPI catalog (constraints, schemas, auth, login) for Gemini."""
    if not parsed_openapi.valid or not parsed_openapi.operations:
        return "No valid OpenAPI operations parsed."

    safe_title = sanitize_openapi_text(parsed_openapi.title or "Untitled API")
    lines: list[str] = [
        f"OpenAPI {parsed_openapi.version or '3.x'} ({safe_title}) — Authorized Operations:",
    ]

    if parsed_openapi.security_schemes_catalog:
        scheme_parts = []
        for s in parsed_openapi.security_schemes_catalog.values():
            detail = s.scheme_type
            if s.http_scheme:
                detail += f":{s.http_scheme}"
            if s.param_in and s.param_name:
                detail += f" ({s.param_in} '{s.param_name}')"
            scheme_parts.append(f"{s.name}={detail}")
        lines.append(f"Declared securitySchemes: {', '.join(scheme_parts)}")

    if parsed_openapi.login_contracts:
        login_parts = [
            f"{lc.operation_id} ({lc.method} {lc.path}, reqFields={lc.required_fields}, tokenField={lc.token_field_path or 'ambiguous'})"
            for lc in parsed_openapi.login_contracts
        ]
        lines.append(f"Documented Login Endpoints: {'; '.join(login_parts)}")

    for op in parsed_openapi.operations:
        param_desc = "; ".join(_format_param_for_prompt(p) for p in op.parameters) or "none"
        if op.request_body_content_types:
            field_details = []
            for bf in op.request_body_fields:
                c = bf.constraints
                meta = [
                    "req" if bf.required else "opt",
                    c.schema_type or "any",
                ]
                if c.schema_format:
                    meta.append(f"format={c.schema_format}")
                if c.enum_values:
                    meta.append(f"enum={c.enum_values}")
                if c.min_length is not None or c.max_length is not None:
                    meta.append(f"len={c.min_length}..{c.max_length}")
                if c.minimum is not None or c.maximum is not None:
                    meta.append(f"range={c.minimum}..{c.maximum}")
                if c.pattern:
                    meta.append(f"pattern={c.pattern}")
                if c.example is not None:
                    meta.append(f"example={c.example!r}")
                field_details.append(f"{bf.name}({','.join(meta)})")
            fields_desc = f"; fields: {', '.join(field_details)}" if field_details else (
                f"; required fields: {', '.join(op.request_body_required_fields)}"
                if op.request_body_required_fields
                else ""
            )
            body_desc = (
                f"body[{'required' if op.request_body_required else 'optional'}: "
                f"{','.join(op.request_body_content_types)}{fields_desc}]"
            )
        else:
            body_desc = "no requestBody"

        security_desc = (
            f"security[{', '.join(op.security_schemes)}]" if op.security_schemes else "no security scheme"
        )
        responses_desc = (
            ", ".join(
                f"{status}{'(schema)' if op.response_schemas.get(status) else '(status-only)'}"
                for status in op.statuses
            )
            or "none"
        )
        lines.append(
            f"- {op.method} {op.path} | operationId: {op.operation_id} | responses: [{responses_desc}] "
            f"| params: [{param_desc}] | {body_desc} | {security_desc}"
        )

    return "\n".join(lines)


def _does_operation_path_match(candidate_path: str, spec_path: str) -> bool:
    clean_candidate = candidate_path.split("?")[0].rstrip("/") or "/"
    clean_spec = spec_path.rstrip("/") or "/"
    if clean_candidate == clean_spec:
        return True

    cand_segs = [s for s in clean_candidate.split("/") if s]
    spec_segs = [s for s in clean_spec.split("/") if s]
    if len(cand_segs) != len(spec_segs):
        return False

    for spec_seg, cand_seg in zip(spec_segs, cand_segs):
        if spec_seg.startswith("{") and spec_seg.endswith("}"):
            continue
        if re.match(r"^\$\{[^}]+\}$", cand_seg):
            continue
        if spec_seg != cand_seg:
            return False
    return True


def match_operation_in_openapi(
    candidate: ApiOperation | None,
    parsed_openapi: ParsedOpenApiSpec,
) -> ParsedOpenApiOperation | None:
    if candidate is None or not parsed_openapi.valid:
        return None
    method_upper = candidate.method.strip().upper()
    path_clean = candidate.path.strip()
    if not method_upper or not path_clean:
        return None

    for op in parsed_openapi.operations:
        if op.method == method_upper and op.path == path_clean:
            return op
    for op in parsed_openapi.operations:
        if op.method == method_upper and _does_operation_path_match(path_clean, op.path):
            return op
    return None


def _normalize_api_operation_strict(raw: Any) -> ApiOperation | None:
    if not isinstance(raw, dict):
        return None
    method = str(raw.get("method", "")).strip().upper()
    path = str(raw.get("path", "")).strip()
    operation_id = str(raw.get("operation_id", "")).strip()
    if not method or not path:
        return None
    return ApiOperation(method=method, path=path, operation_id=operation_id)


def detect_partial_translation_markers(robot_code: str) -> list[LocalizedDefect]:
    """Reject unfinished stubs, TODO/FIXME/TBD markers, Pass Execution, and Skip."""
    defects: list[LocalizedDefect] = []
    current_section = ""

    for idx, raw_line in enumerate(robot_code.splitlines()):
        line_num = idx + 1
        trimmed = raw_line.strip()
        if not trimmed:
            continue

        if re.match(r"^\*\*\*\s+.+\s+\*\*\*$", trimmed):
            current_section = trimmed.replace("*", "").strip().lower()
            continue

        if re.match(r"^\[Documentation\]", trimmed, re.IGNORECASE):
            continue

        if re.search(r"\b(TODO|FIXME|TBD|NOT IMPLEMENTED|PLACEHOLDER)\b", trimmed, re.IGNORECASE):
            defects.append(
                LocalizedDefect(
                    file="generated.robot",
                    line=line_num,
                    rule_id="EF-GEN-19",
                    message=f'Line {line_num}: unfinished marker detected ("{trimmed}").',
                )
            )

        if current_section in {"test cases", "tasks"}:
            if re.match(r"^\s*(?:Pass Execution|Skip|Fail\s+Not implemented)\b", trimmed, re.IGNORECASE):
                defects.append(
                    LocalizedDefect(
                        file="generated.robot",
                        line=line_num,
                        rule_id="EF-GEN-19",
                        message=f'Line {line_num}: stub/skip keyword detected ("{trimmed}").',
                    )
                )
            if trimmed == "...":
                defects.append(
                    LocalizedDefect(
                        file="generated.robot",
                        line=line_num,
                        rule_id="EF-GEN-19",
                        message=f'Line {line_num}: empty ellipsis continuation stub ("...").',
                    )
                )

    return defects


def validate_schema_check_usage(
    *,
    robot_code: str,
    matched_spec_op: ParsedOpenApiOperation | None,
    allow_schema_check: bool,
) -> tuple[bool, str | None]:
    """Verify EF-GEN-08 / EF-GEN-09: schema_check.py required when schema exists, forbidden on status-only."""
    if not matched_spec_op or not matched_spec_op.response_schemas:
        return True, None

    asserted_codes: set[str] = set()
    for m in re.finditer(r"expected_status\s*=\s*([2-5]\d{2})\b", robot_code, re.IGNORECASE):
        asserted_codes.add(m.group(1))
    for m in re.finditer(r"\bStatus Should Be(?:\s{2,}|\t+)([2-5]\d{2})\b", robot_code, re.IGNORECASE):
        asserted_codes.add(m.group(1))
    for m in re.finditer(
        r"\bShould Be (?:Equal(?: As (?:Integers|Strings))?)(?:\s{2,}|\t+)\$\{[^}]*\.status_code\}(?:\s{2,}|\t+)([2-5]\d{2})\b",
        robot_code,
        re.IGNORECASE,
    ):
        asserted_codes.add(m.group(1))

    imports_schema_check = bool(
        re.search(rf"Library\s+{re.escape(KEREVAL_SCHEMA_MODULE)}", robot_code, re.IGNORECASE)
    )
    invokes_schema_validation = bool(
        re.search(r"\b(?:Validate|Check)\s+[^\n]*Schema\b|\bschema_check\b", robot_code, re.IGNORECASE)
    )

    codes_with_schema = [c for c in sorted(asserted_codes) if matched_spec_op.response_schemas.get(c) is True]
    codes_without_schema = [
        c for c in sorted(asserted_codes) if matched_spec_op.response_schemas.get(c) is False
    ]

    if allow_schema_check and codes_with_schema:
        if not imports_schema_check or not invokes_schema_validation:
            return (
                False,
                f"ERR-GEN-SCHEMA: OpenAPI defines a JSON schema for response {', '.join(codes_with_schema)} "
                f"and allow_schema_check is enabled; Robot code must import {KEREVAL_SCHEMA_MODULE} "
                "and invoke schema validation (EF-GEN-08).",
            )

    if invokes_schema_validation and codes_without_schema and not codes_with_schema:
        return (
            False,
            f"ERR-GEN-SCHEMA: OpenAPI defines NO response schema for status {', '.join(codes_without_schema)} "
            "(status-only); Robot code must not invent schema validation (EF-GEN-09).",
        )

    return True, None


@dataclass
class PostValidationOutcome:
    output: TranslatorOutput
    violations: list[str]
    defects: list[LocalizedDefect]
    repairable: bool
    compliance_report: ComplianceReport
    auth_directive: ResolvedAuthDirective


def validate_and_normalize_translator_payload(
    *,
    raw_payload: Any,
    gherkin: str,
    analyzed_gherkin: AnalyzedGherkin,
    parsed_openapi: ParsedOpenApiSpec,
    constraints: TranslatorConstraints,
    data_auth_context: DataAuthContext | None = None,
) -> PostValidationOutcome:
    """Validate model JSON payload strictly against 7-field contract and KEREVAL checks."""
    if not isinstance(raw_payload, dict):
        raise ValueError("Gemini returned a non-object JSON payload.")

    raw_status = raw_payload.get("status")
    has_valid_status = raw_status in {"translated", "not_translated"}
    status = "translated" if raw_status == "translated" else "not_translated"

    raw_scen_id = raw_payload.get("scenario_id")
    model_scen_id = raw_scen_id.strip() if isinstance(raw_scen_id, str) and raw_scen_id.strip() else analyzed_gherkin.scenario_id
    scenario_id = analyzed_gherkin.scenario_id if analyzed_gherkin.has_explicit_scen_id else (model_scen_id or "SCEN-MISSING")

    default_test_name = (
        f"{scenario_id} {analyzed_gherkin.scenario_title}".strip()
        if analyzed_gherkin.scenario_title
        else scenario_id
    )
    raw_test_name = raw_payload.get("test_name")
    test_name = raw_test_name.strip() if isinstance(raw_test_name, str) and raw_test_name.strip() else default_test_name

    raw_robot = raw_payload.get("robot_code")
    robot_code = raw_robot if status == "translated" and isinstance(raw_robot, str) else ""

    raw_assumptions = raw_payload.get("assumptions")
    assumptions = (
        [item.strip() for item in raw_assumptions if isinstance(item, str) and item.strip()]
        if isinstance(raw_assumptions, list)
        else []
    )

    raw_reason = raw_payload.get("unsupported_reason")
    unsupported_reason = raw_reason.strip() if isinstance(raw_reason, str) and raw_reason.strip() else None

    raw_api_op = _normalize_api_operation_strict(raw_payload.get("api_operation"))
    matched_spec_op = match_operation_in_openapi(raw_api_op, parsed_openapi)
    canonical_api_op = (
        ApiOperation(
            method=matched_spec_op.method,
            path=matched_spec_op.path,
            operation_id=matched_spec_op.operation_id,
        )
        if matched_spec_op is not None
        else None
    )

    auth_directive = resolve_scenario_auth_directive(
        analyzed_gherkin=analyzed_gherkin,
        matched_operation=matched_spec_op,
        parsed_openapi=parsed_openapi,
        constraints=constraints,
        data_auth_context=data_auth_context,
    )

    if status == "not_translated":
        reason = (
            f'ERR-GEN-CONTRACT: Model returned invalid status "{raw_status}"; only "translated" or "not_translated" is allowed.'
            if not has_valid_status
            else unsupported_reason
            or "Insufficient or incompatible specification details for safe translation."
        )
        refused = TranslatorOutput(
            scenario_id=scenario_id,
            status="not_translated",
            test_name=test_name,
            robot_code="",
            assumptions=assumptions,
            unsupported_reason=reason,
            api_operation=canonical_api_op,
        )
        compliance = run_kereval_compliance_checks(
            gherkin=gherkin,
            parsed_openapi=parsed_openapi,
            translator_output=refused,
            constraints=constraints,
            auth_directive=auth_directive,
        )
        return PostValidationOutcome(
            output=refused,
            violations=[],
            defects=[],
            repairable=False,
            compliance_report=compliance,
            auth_directive=auth_directive,
        )

    violations: list[str] = []
    defects: list[LocalizedDefect] = []
    repairable = True

    if not robot_code.strip():
        msg = 'Model marked status="translated" but returned empty robot_code.'
        violations.append(msg)
        defects.append(LocalizedDefect(file="generated.robot", line=None, rule_id="ERR-GEN-EMPTY", message=msg))
        repairable = False

    if raw_api_op is None:
        msg = "No valid api_operation was identified in the translation output."
        violations.append(msg)
        defects.append(LocalizedDefect(file="translator_output.json", line=None, rule_id="ERR-GEN-OP", message=msg))
        repairable = False
    elif matched_spec_op is None:
        msg = f'Operation "{raw_api_op.method} {raw_api_op.path}" does not exist in the OpenAPI specification.'
        violations.append(msg)
        defects.append(
            LocalizedDefect(file="translator_output.json", line=None, rule_id="openapi_method_path_match", message=msg)
        )
        repairable = False

    # Authoritative DataAuthContext / Role / Mode B / Run-ID errors are non-repairable by LLM
    if auth_directive.error:
        violations.append(auth_directive.error)
        defects.append(
            LocalizedDefect(
                file="translator_output.json",
                line=None,
                rule_id=auth_directive.error_code or "ERR-GEN-AUTH",
                message=auth_directive.error,
            )
        )
        repairable = False

    # Deterministically inject X-Kereval-Test-Run-ID when active (EF-GEN-23)
    if robot_code.strip() and auth_directive.test_run_id_required and not auth_directive.error:
        robot_code = inject_test_run_id_header(
            robot_code,
            test_run_id=auth_directive.test_run_id_value,
            test_run_id_var=auth_directive.test_run_id_var,
        )

    if robot_code.strip():
        candidate_output = TranslatorOutput(
            scenario_id=scenario_id,
            status="translated",
            test_name=test_name,
            robot_code=robot_code,
            assumptions=assumptions,
            unsupported_reason=None,
            api_operation=canonical_api_op,
        )
    else:
        candidate_output = TranslatorOutput(
            scenario_id=scenario_id,
            status="not_translated",
            test_name=test_name,
            robot_code="",
            assumptions=assumptions,
            unsupported_reason="Empty robot_code returned by model.",
            api_operation=canonical_api_op,
        )

    if robot_code.strip():
        for marker in detect_partial_translation_markers(robot_code):
            violations.append(marker.message)
            defects.append(marker)

    compliance_report = run_kereval_compliance_checks(
        gherkin=gherkin,
        parsed_openapi=parsed_openapi,
        translator_output=candidate_output,
        constraints=constraints,
        auth_directive=auth_directive,
    )

    for check in compliance_report.checks:
        if check.execution_status == "not_executed":
            msg = f"[{check.id}] Check could not execute: {check.details}"
            violations.append(msg)
            defects.append(LocalizedDefect(file="generated.robot", line=None, rule_id=check.id, message=msg))
        elif check.outcome == "failed":
            msg = f"[{check.id}] {check.details}"
            violations.append(msg)
            defects.append(
                LocalizedDefect(
                    file="generated.robot",
                    line=check.findings[0].line if check.findings else None,
                    rule_id=check.id,
                    message=msg,
                )
            )
            if check.id == "openapi_method_path_match" and matched_spec_op is None:
                repairable = False
        elif check.outcome == "indeterminate" and check.id == "openapi_method_path_match":
            msg = f"[{check.id}] {check.details}"
            violations.append(msg)
            defects.append(
                LocalizedDefect(
                    file="generated.robot",
                    line=check.findings[0].line if check.findings else None,
                    rule_id=check.id,
                    message=msg,
                )
            )

    if robot_code.strip():
        teardown_req, teardown_ok, teardown_reason = validate_teardown_for_resource_creation(
            gherkin=gherkin,
            robot_code=robot_code,
            matched_operation=matched_spec_op,
        )
        if teardown_req and not teardown_ok and teardown_reason:
            violations.append(teardown_reason)
            defects.append(
                LocalizedDefect(file="generated.robot", line=None, rule_id="ERR-GEN-003", message=teardown_reason)
            )

        schema_ok, schema_msg = validate_schema_check_usage(
            robot_code=robot_code,
            matched_spec_op=matched_spec_op,
            allow_schema_check=constraints.allow_schema_check,
        )
        if not schema_ok and schema_msg:
            violations.append(schema_msg)
            defects.append(
                LocalizedDefect(file="generated.robot", line=None, rule_id="ERR-GEN-SCHEMA", message=schema_msg)
            )

    return PostValidationOutcome(
        output=candidate_output,
        violations=violations,
        defects=defects,
        repairable=bool(violations) and repairable,
        compliance_report=compliance_report,
        auth_directive=auth_directive,
    )


def build_refusal_from_violations(
    candidate: TranslatorOutput,
    violations: list[str],
) -> TranslatorOutput:
    has_openapi_mismatch = any(
        "does not exist in the OpenAPI" in v
        or "No valid api_operation" in v
        or "[openapi_method_path_match]" in v
        for v in violations
    )
    return TranslatorOutput(
        scenario_id=candidate.scenario_id,
        status="not_translated",
        test_name=candidate.test_name,
        robot_code="",
        assumptions=candidate.assumptions,
        unsupported_reason=f"Translation rejected by deterministic KEREVAL verification: {' '.join(violations)}",
        api_operation=None if has_openapi_mismatch else candidate.api_operation,
    )
