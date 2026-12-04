from __future__ import annotations

import re

from agents.generator.translator.contracts import (
    AnalyzedGherkin,
    DataAuthContext,
    ParsedOpenApiSpec,
    TranslatorConstraints,
    TranslatorOutput,
)
from agents.generator.translator.data_auth import resolve_scenario_auth_directive

_SCENARIO_HEADER_RE = re.compile(
    r"^\s*(?:Scenario Outline|Scenario Template|Scenario|Plan du scénario|Scénario)\s*:\s*(.*)$",
    re.IGNORECASE,
)
_SCENARIO_OUTLINE_RE = re.compile(
    r"^\s*(?:Scenario Outline|Scenario Template|Plan du scénario)\s*:",
    re.IGNORECASE,
)
_EXAMPLES_RE = re.compile(r"^\s*(?:Examples|Exemples)\s*:", re.IGNORECASE)
_GHERKIN_STEP_RE = re.compile(
    r"^\s*(?:Given|When|Then|And|But|Soit|Étant donné|Etant donne|Quand|Lorsque|Lorsqu'|Alors|Et|Mais|\*)\b",
    re.IGNORECASE,
)
_STRICT_SCEN_ID_RE = re.compile(r"^SCEN-[A-Z0-9]+-\d{3}$")
_LOOSE_SCEN_ID_RE = re.compile(r"^SCEN-[A-Za-z0-9_-]+$", re.IGNORECASE)
_PRIORITY_TAG_RE = re.compile(r"^P[1-3]$", re.IGNORECASE)
_ROLE_TAG_RE = re.compile(r"^(?:role[:=])?(editor|admin-plus|admin_plus)$", re.IGNORECASE)
_NEGATIVE_STATUS_RE = re.compile(r"\b4\d{2}|5\d{2}\b")
_NEGATIVE_KEYWORD_RE = re.compile(
    r"\b(?:invalid|invalide|missing|manquant|absent|forbidden|interdit|unauthorized|non autoris[ée]|conflict|rejected|refus[ée]|hors bornes|out of range)\b",
    re.IGNORECASE,
)


def _normalize_role_tag(tag: str) -> str | None:
    m = _ROLE_TAG_RE.match(tag.strip())
    if not m:
        return None
    raw = m.group(1).lower()
    return "admin-plus" if raw == "admin_plus" else raw


def analyze_gherkin_input(
    gherkin: str,
    *,
    strict_scen_id_format: bool = True,
) -> AnalyzedGherkin:
    """Extract deterministic metadata from a Gherkin scenario without inventing IDs."""
    tags: list[str] = []
    priority_tags: list[str] = []
    role_tags: list[str] = []
    steps: list[str] = []
    scenario_count = 0
    scenario_title = ""
    explicit_scen_id: str | None = None
    invalid_scen_id_format = False
    is_scenario_outline = False
    has_examples_table = False
    examples_headers: list[str] = []
    examples_rows: list[dict[str, str]] = []
    in_examples = False

    for raw_line in gherkin.splitlines():
        trimmed = raw_line.strip()
        if not trimmed or trimmed.startswith("#"):
            continue

        if trimmed.startswith("@") and not in_examples:
            for token in trimmed.split():
                if not token.startswith("@"):
                    continue
                clean_tag = token[1:].strip()
                if not clean_tag:
                    continue
                if clean_tag not in tags:
                    tags.append(clean_tag)

                if _PRIORITY_TAG_RE.match(clean_tag):
                    upper_prio = clean_tag.upper()
                    if upper_prio not in priority_tags:
                        priority_tags.append(upper_prio)

                role_norm = _normalize_role_tag(clean_tag)
                if role_norm and role_norm not in role_tags:
                    role_tags.append(role_norm)

                if clean_tag.upper().startswith("SCEN-"):
                    if strict_scen_id_format:
                        if _STRICT_SCEN_ID_RE.match(clean_tag):
                            if explicit_scen_id is None:
                                explicit_scen_id = clean_tag
                        else:
                            invalid_scen_id_format = True
                            if explicit_scen_id is None:
                                explicit_scen_id = clean_tag
                    elif _LOOSE_SCEN_ID_RE.match(clean_tag) and explicit_scen_id is None:
                        explicit_scen_id = clean_tag
            continue

        header_match = _SCENARIO_HEADER_RE.match(trimmed)
        if header_match:
            scenario_count += 1
            in_examples = False
            if scenario_count == 1:
                scenario_title = (header_match.group(1) or "").strip()
                if _SCENARIO_OUTLINE_RE.match(trimmed):
                    is_scenario_outline = True
            continue

        if _EXAMPLES_RE.match(trimmed):
            has_examples_table = True
            in_examples = True
            examples_headers = []
            continue

        if in_examples and trimmed.startswith("|") and trimmed.endswith("|"):
            cells = [c.strip() for c in trimmed[1:-1].split("|")]
            if not examples_headers:
                examples_headers = cells
            elif len(cells) == len(examples_headers):
                examples_rows.append(dict(zip(examples_headers, cells)))
            continue

        if _GHERKIN_STEP_RE.match(trimmed):
            in_examples = False
            steps.append(trimmed)

    then_lines = [
        s
        for s in steps
        if re.match(r"^(?:Then|And|But|Alors|Et|Mais)\b", s, re.IGNORECASE)
    ]
    is_negative = any(_NEGATIVE_STATUS_RE.search(line) for line in then_lines) or any(
        _NEGATIVE_KEYWORD_RE.search(line) for line in [scenario_title, *steps]
    )

    return AnalyzedGherkin(
        scenario_count=scenario_count,
        scenario_title=scenario_title,
        scenario_id=explicit_scen_id or "",
        has_explicit_scen_id=bool(explicit_scen_id) and not invalid_scen_id_format,
        invalid_scen_id_format=invalid_scen_id_format,
        tags=tags,
        priority_tags=priority_tags,
        role_tags=role_tags,
        steps=steps,
        is_scenario_outline=is_scenario_outline,
        has_examples_table=has_examples_table,
        examples_rows=examples_rows,
        is_negative_scenario=is_negative,
    )


def validate_pre_translation_inputs(
    gherkin: str,
    parsed_openapi: ParsedOpenApiSpec,
    constraints: TranslatorConstraints | None = None,
    data_auth_context: DataAuthContext | None = None,
) -> tuple[AnalyzedGherkin | None, TranslatorOutput | None]:
    """Run blocking pre-validation before any Gemini call.

    Returns (analyzed_gherkin, None) when valid, or (None, refusal_output) when refused.
    """
    active_constraints = constraints or TranslatorConstraints()
    analyzed = analyze_gherkin_input(
        gherkin,
        strict_scen_id_format=active_constraints.strict_scen_id_format,
    )

    if not gherkin.strip():
        return None, TranslatorOutput(
            scenario_id="SCEN-UNKNOWN",
            status="not_translated",
            test_name="",
            robot_code="",
            assumptions=[],
            unsupported_reason="Gherkin input is empty.",
            api_operation=None,
        )

    if analyzed.scenario_count == 0:
        return None, TranslatorOutput(
            scenario_id=analyzed.scenario_id or "SCEN-UNKNOWN",
            status="not_translated",
            test_name="",
            robot_code="",
            assumptions=[],
            unsupported_reason='No "Scenario:" or "Scénario:" block found in the Gherkin input.',
            api_operation=None,
        )

    if analyzed.scenario_count > 1:
        scen_id = analyzed.scenario_id or "SCEN-UNKNOWN"
        test_name = f"{scen_id} {analyzed.scenario_title}".strip() if analyzed.scenario_title else scen_id
        return None, TranslatorOutput(
            scenario_id=scen_id,
            status="not_translated",
            test_name=test_name,
            robot_code="",
            assumptions=[],
            unsupported_reason=(
                f"Detected {analyzed.scenario_count} Gherkin scenarios. "
                "The Translator handles exactly one scenario at a time (EF-GEN-06)."
            ),
            api_operation=None,
        )

    if analyzed.is_scenario_outline and not active_constraints.allow_data_driven:
        scen_id = analyzed.scenario_id or "SCEN-MISSING"
        test_name = f"{scen_id} {analyzed.scenario_title}".strip() if analyzed.scenario_title else scen_id
        return None, TranslatorOutput(
            scenario_id=scen_id,
            status="not_translated",
            test_name=test_name,
            robot_code="",
            assumptions=[],
            unsupported_reason=(
                "ERR-GEN-002: Scenario Outline / Examples tables are not enabled "
                "(enable allow_data_driven=True for Data-Driven generation under EF-GEN-23)."
            ),
            api_operation=None,
        )

    if analyzed.is_scenario_outline and active_constraints.allow_data_driven and not analyzed.examples_rows:
        scen_id = analyzed.scenario_id or "SCEN-MISSING"
        test_name = f"{scen_id} {analyzed.scenario_title}".strip() if analyzed.scenario_title else scen_id
        return None, TranslatorOutput(
            scenario_id=scen_id,
            status="not_translated",
            test_name=test_name,
            robot_code="",
            assumptions=[],
            unsupported_reason="ERR-GEN-002: Data-Driven Scenario Outline contains no Examples rows (EF-GEN-23).",
            api_operation=None,
        )

    if analyzed.invalid_scen_id_format:
        scen_id = analyzed.scenario_id or "SCEN-MISSING"
        test_name = f"{scen_id} {analyzed.scenario_title}".strip() if analyzed.scenario_title else scen_id
        return None, TranslatorOutput(
            scenario_id=scen_id,
            status="not_translated",
            test_name=test_name,
            robot_code="",
            assumptions=[],
            unsupported_reason=(
                f"ERR-GEN-001: Scenario identifier '@{scen_id}' does not match strict format "
                "SCEN-<RES>-<NNN> (e.g., @SCEN-ITEM-001) (EF-GEN-02)."
            ),
            api_operation=None,
        )

    if not analyzed.has_explicit_scen_id:
        return None, TranslatorOutput(
            scenario_id="SCEN-MISSING",
            status="not_translated",
            test_name=analyzed.scenario_title or "SCEN-MISSING",
            robot_code="",
            assumptions=[],
            unsupported_reason=(
                "ERR-GEN-001: Missing explicit @SCEN-<RES>-<NNN> identifier tag in Gherkin scenario. "
                "Traceability IDs are never invented (EF-GEN-02 / P4)."
            ),
            api_operation=None,
        )

    if not analyzed.steps:
        test_name = (
            f"{analyzed.scenario_id} {analyzed.scenario_title}".strip()
            if analyzed.scenario_title
            else analyzed.scenario_id
        )
        return None, TranslatorOutput(
            scenario_id=analyzed.scenario_id,
            status="not_translated",
            test_name=test_name,
            robot_code="",
            assumptions=[],
            unsupported_reason="Gherkin scenario contains no Given/When/Then steps.",
            api_operation=None,
        )

    if not parsed_openapi.valid:
        test_name = (
            f"{analyzed.scenario_id} {analyzed.scenario_title}".strip()
            if analyzed.scenario_title
            else analyzed.scenario_id
        )
        return None, TranslatorOutput(
            scenario_id=analyzed.scenario_id,
            status="not_translated",
            test_name=test_name,
            robot_code="",
            assumptions=[],
            unsupported_reason=(
                f"Invalid OpenAPI 3.x specification: {parsed_openapi.error or 'Unable to parse OpenAPI.'}"
            ),
            api_operation=None,
        )

    if not parsed_openapi.operations:
        test_name = (
            f"{analyzed.scenario_id} {analyzed.scenario_title}".strip()
            if analyzed.scenario_title
            else analyzed.scenario_id
        )
        return None, TranslatorOutput(
            scenario_id=analyzed.scenario_id,
            status="not_translated",
            test_name=test_name,
            robot_code="",
            assumptions=[],
            unsupported_reason='OpenAPI specification defines zero HTTP operations under "paths".',
            api_operation=None,
        )

    pre_directive = resolve_scenario_auth_directive(
        analyzed_gherkin=analyzed,
        matched_operation=None,
        parsed_openapi=parsed_openapi,
        constraints=active_constraints,
        data_auth_context=data_auth_context,
    )
    if pre_directive.error:
        test_name = (
            f"{analyzed.scenario_id} {analyzed.scenario_title}".strip()
            if analyzed.scenario_title
            else analyzed.scenario_id
        )
        return None, TranslatorOutput(
            scenario_id=analyzed.scenario_id,
            status="not_translated",
            test_name=test_name,
            robot_code="",
            assumptions=[],
            unsupported_reason=pre_directive.error,
            api_operation=None,
        )

    return analyzed, None
