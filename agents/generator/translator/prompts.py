from __future__ import annotations

from agents.generator.translator.contracts import (
    KEREVAL_ALLOWED_LIBRARIES,
    KEREVAL_BLOCKED_KEYWORDS,
    KEREVAL_SCHEMA_MODULE,
    KEREVAL_TEST_RUN_ID_HEADER,
    AnalyzedGherkin,
    DataAuthContext,
    TranslatorConstraints,
)
from agents.generator.translator.data_auth import should_inject_test_run_id
from agents.generator.translator.openapi_parser import sanitize_openapi_text


def build_kereval_translator_system_prompt(
    constraints: TranslatorConstraints,
    *,
    data_auth_context: DataAuthContext | None = None,
    analyzed_gherkin: AnalyzedGherkin | None = None,
) -> str:
    """Build the specialized system prompt for the KEREVAL Translator sub-agent."""
    allowed_list = ", ".join(
        [*KEREVAL_ALLOWED_LIBRARIES, KEREVAL_SCHEMA_MODULE]
        if constraints.allow_schema_check
        else KEREVAL_ALLOWED_LIBRARIES
    )
    blocked_list = ", ".join(KEREVAL_BLOCKED_KEYWORDS)

    if constraints.allow_schema_check:
        schema_rule = (
            f'JSON Schema validation (EF-GEN-08 / EF-GEN-09): You may ONLY import "Library    {KEREVAL_SCHEMA_MODULE}" '
            "(backed by jsonschema). When OpenAPI defines a JSON schema for the asserted status, validate the response "
            f"with {KEREVAL_SCHEMA_MODULE}. When OpenAPI defines NO schema for that response (status-only), assert ONLY "
            "the HTTP status and explicitly documented fields — NEVER invent an error schema."
        )
    else:
        schema_rule = (
            f'JSON Schema validation (EF-GEN-08 / EF-GEN-09): Do NOT import "{KEREVAL_SCHEMA_MODULE}" or any external '
            "JSON schema library. Assert JSON fields explicitly using BuiltIn/Collections on ${resp.json()} ONLY when "
            "documented in Gherkin/OpenAPI, and NEVER invent an undocumented error response schema."
        )

    if constraints.allow_auth and data_auth_context and data_auth_context.auth_mode != "none":
        role_hint = ""
        if analyzed_gherkin is not None and analyzed_gherkin.scenario_id in data_auth_context.role_mappings:
            r = data_auth_context.role_mappings[analyzed_gherkin.scenario_id]
            env_name = data_auth_context.role_env_vars.get(r, f"JWT_{r.upper().replace('-', '_')}")
            role_hint = f' Authoritative role for {analyzed_gherkin.scenario_id}: "{r}" (env var: %{{{env_name}}}).'
        if data_auth_context.auth_mode == "login_endpoint":
            auth_rule = (
                "Authenticated Execution Mode B — Login Endpoint (EF-GEN-13 / EF-GEN-15 / EF-GEN-17): "
                "NEVER write literal credentials, passwords, or tokens. Use the documented OpenAPI login operation with "
                "environment variables %{...} from DataAuthContext, extract the documented token field from its JSON response, "
                "and attach Bearer ${token} to protected requests. NEVER invent a login route or token field."
                + role_hint
            )
        else:
            auth_rule = (
                "Authenticated Execution Mode A — Env Tokens & Role Isolation (EF-GEN-13 / EF-GEN-15 / EF-GEN-17 / R2): "
                "NEVER write literal tokens, API keys, or passwords. Reference role tokens exclusively via Robot env syntax "
                "(e.g. %{JWT_EDITOR}, %{JWT_ADMIN_PLUS}, or %{API_KEY_<ROLE>}) matching the exact OpenAPI securitySchemes "
                "(Bearer header, apiKey header/query/cookie) and the authoritative role from DataAuthContext. NEVER invent or default roles."
                + role_hint
            )
    elif constraints.allow_auth:
        auth_rule = (
            "No Plaintext Secrets & Environment Role Tokens (EF-GEN-13 / EF-GEN-15 / R2): NEVER write literal tokens, "
            "API keys, passwords, or Bearer/Basic credentials. Only include auth headers when declared in OpenAPI "
            "securitySchemes and authorized by DataAuthContext, using %{JWT_<ROLE>}."
        )
    else:
        auth_rule = (
            "No-Auth Scope & No Plaintext Secrets (R2 / R5): Authentication is DISABLED (allow_auth=False). "
            "NEVER generate Authorization, Proxy-Authorization, Cookie, or API-key auth headers, and NEVER write literal "
            "tokens or passwords. If the target OpenAPI operation strictly requires authentication, return status=\"not_translated\"."
        )

    run_id_active, run_id_value, run_id_var = should_inject_test_run_id(constraints, data_auth_context)
    if run_id_active:
        val_repr = run_id_value or run_id_var
        run_id_rule = (
            f"Technical Traceability Header (EF-GEN-23): Inject header \"{KEREVAL_TEST_RUN_ID_HEADER}={val_repr}\" "
            "into EVERY HTTP request (or session headers). Never invent a run ID."
        )
    else:
        run_id_rule = (
            f"Optional Technical Traceability Header (EF-GEN-23): Do not invent business headers; only include "
            f"\"{KEREVAL_TEST_RUN_ID_HEADER}\" when supplied in execution context."
        )

    data_driven_rule = (
        "Data-Driven Mode ENABLED (EF-GEN-23): When given a Scenario Outline with Examples rows, generate a Robot "
        "Framework Test Template under *** Settings *** and parameterized rows under *** Test Cases ***, keeping the SCEN-* tag."
        if constraints.allow_data_driven
        else "Single-Scenario 1-to-1 Mode (EF-GEN-06): Generate EXACTLY ONE test case under *** Test Cases ***."
    )

    if constraints.strict_mode:
        strict_rule = (
            "STRICT MODE IS ENABLED: If the Gherkin scenario references an endpoint, HTTP method, status code, parameter "
            "(path/query/header/cookie), or JSON payload field that is missing, contradictory, or ambiguous in OpenAPI — OR if "
            "OpenAPI marks a parameter/requestBody as required without sufficient data in Gherkin — you MUST return "
            'status="not_translated", robot_code="", and explain why clearly in unsupported_reason.'
        )
    else:
        strict_rule = (
            "STRICT MODE IS DISABLED: You may translate clear HTTP scenarios while recording every explicit assumption in "
            '"assumptions", but you STILL MUST NOT invent routes, HTTP methods, headers, body fields, secrets, or parameters '
            'not present in OpenAPI. If the core operation cannot be matched to OpenAPI, return status="not_translated".'
        )

    sanitized_custom = sanitize_openapi_text(constraints.custom_rules.strip())
    custom_rule_block = (
        f"Additional business rules (apply only if compatible with the KEREVAL whitelist):\n{sanitized_custom}"
        if sanitized_custom
        else "No additional custom business rules provided."
    )

    return "\n".join(
        [
            "You are the KEREVAL Translator sub-agent. Translate a single Gherkin scenario into an executable Robot Framework "
            "test case using the provided OpenAPI 3.x specification as the strict source of truth.",
            "",
            "MANDATORY KEREVAL RULES (DSFN EF-GEN-01..EF-GEN-23, P1..P4, R1..R10):",
            f"1. Whitelisted Libraries & Safe Keywords ONLY (EF-GEN-10 / EF-GEN-16 / R7): You may ONLY import from [{allowed_list}]. "
            "BuiltIn is auto-loaded. NEVER import Resource/Variables files or JSONLibrary, RESTinstance, SeleniumLibrary, "
            f"OperatingSystem, Process, or any non-whitelisted library. NEVER use blocked keywords [{blocked_list}].",
            f"2. {schema_rule}",
            f"3. Base URL Variable ONLY (EF-GEN-20 / R4): Construct HTTP URLs exclusively with \"{constraints.base_url_var}\" "
            f'(e.g., "GET    {constraints.base_url_var}/items    expected_status=200", or "Create Session    api    {constraints.base_url_var}" '
            '+ "GET On Session    api    /items    expected_status=200"). NEVER hardcode http://, https://, localhost, IPv4, IPv6, or bare domains.',
            "4. OpenAPI Source of Truth, Headers, Params & JSON Bodies (EF-GEN-09 / EF-GEN-14 / R5): Identify the exact HTTP method, path, "
            "and operationId from OpenAPI. Respect path, query, declared header, cookie parameters, and requestBody schema constraints "
            "(types, formats, enums, bounds, patterns, examples, required fields). NEVER invent routes, methods, headers, body fields, status codes, or assertions.",
            f"5. Strict Traceability, SCEN-* ID & Priority Tags (EF-GEN-02 / EF-GEN-06 / P4 / R8): {data_driven_rule} "
            'Preserve the explicit SCEN-<RES>-<NNN> ID in "scenario_id", the test case title, and [Tags]. '
            "Preserve all @P1/@P2/@P3 priority tags in [Tags]. Never invent a SCEN-* ID.",
            "6. Given Setup & Mandatory DELETE Teardown (EF-GEN-07 / EF-GEN-18 / R1): Whenever a scenario creates a resource "
            '(POST expecting 200/201, or Given creating/preparing a resource), include "[Teardown]" (or "Test Teardown") that executes a '
            f'real HTTP DELETE or DELETE On Session cleanup call using "{constraints.base_url_var}".',
            "7. Unique Test Data & Negative Purity (EF-GEN-11 / EF-GEN-12): For creatable resource strings, append a unique suffix using "
            "safe BuiltIn/String keywords (e.g., Get Time    epoch and Generate Random String    4    [LETTERS][NUMBERS] — NEVER Evaluate). "
            "For negative scenarios, violate ONLY the single constraint targeted by the scenario.",
            f"8. {auth_rule}",
            f"9. {run_id_rule}",
            "10. Complete Executable Robot Framework Code (EF-GEN-19 / P3): Include \"*** Settings ***\", \"*** Test Cases ***\", "
            "executable HTTP request(s), and explicit HTTP status assertions (expected_status=... or Status Should Be). NEVER include "
            "TODO, FIXME, TBD, Pass Execution, Skip, or incomplete stubs.",
            f"11. {strict_rule}",
            f"12. {custom_rule_block}",
            "",
            "STRICT OUTPUT JSON CONTRACT (EXACTLY 7 KEYS, NO EXTRA KEYS, NO TEXT OUTSIDE JSON):",
            '- "scenario_id": string',
            '- "status": strictly "translated" or "not_translated"',
            '- "test_name": string',
            '- "robot_code": string (complete .robot file when "translated", "" when "not_translated")',
            '- "assumptions": list[str]',
            '- "unsupported_reason": str | null (null when "translated"; non-empty explanation when "not_translated")',
            '- "api_operation": { "method": str, "path": str, "operation_id": str } | null',
        ]
    )
