import {
  KEREVAL_ALLOWED_LIBRARIES,
  KEREVAL_BLOCKED_KEYWORDS,
  KEREVAL_SCHEMA_MODULE,
  type TranslatorConstraints,
} from '../../src/types/translator.ts';

/**
 * Builds the specialized system prompt for the KEREVAL Translator sub-agent.
 * Designed as an isolated, pure module so it can be reused in the KEREVAL Python generator.
 */
export function buildKerevalTranslatorSystemPrompt(constraints: TranslatorConstraints): string {
  const allowedList = constraints.allowSchemaCheck
    ? [...KEREVAL_ALLOWED_LIBRARIES, KEREVAL_SCHEMA_MODULE].join(', ')
    : KEREVAL_ALLOWED_LIBRARIES.join(', ');

  const blockedList = KEREVAL_BLOCKED_KEYWORDS.join(', ');

  const schemaRule = constraints.allowSchemaCheck
    ? `JSON Schema validation (EF-GEN-08 / EF-GEN-09): You may ONLY import "Library    ${KEREVAL_SCHEMA_MODULE}" (backed by jsonschema). When the OpenAPI response for the asserted status defines a JSON schema, validate the response payload with ${KEREVAL_SCHEMA_MODULE}. When OpenAPI defines NO schema for that response (e.g., status-only 4xx/5xx error responses), assert ONLY the HTTP status and explicitly documented fields — NEVER invent an error schema.`
    : `JSON Schema validation (EF-GEN-08 / EF-GEN-09): Do NOT import "${KEREVAL_SCHEMA_MODULE}" or any external JSON schema library. Assert JSON fields explicitly using BuiltIn/Collections on \${resp.json()} ONLY when documented in Gherkin/OpenAPI, and NEVER invent an undocumented error response schema.`;

  const strictRule = constraints.strictMode
    ? `STRICT MODE IS ENABLED: If the Gherkin scenario references an endpoint, HTTP method, status code, parameter, header, authentication scheme, or payload field that is missing, contradictory, or ambiguous in the OpenAPI specification — OR if OpenAPI marks a parameter/requestBody as required without sufficient data in Gherkin — you MUST return status="not_translated", robot_code="", and explain why clearly in unsupported_reason.`
    : `STRICT MODE IS DISABLED: You may translate clear HTTP scenarios while recording every explicit assumption in "assumptions", but you STILL MUST NOT invent routes, HTTP methods, authentication, secrets, or unsupported parameters not present in OpenAPI. If the core operation cannot be matched to OpenAPI, return status="not_translated".`;

  const customRuleBlock = constraints.customRules.trim()
    ? `Additional business rules provided by the user (apply only if compatible with the KEREVAL whitelist):\n${constraints.customRules.trim()}`
    : 'No additional custom business rules provided.';

  return [
    'You are the KEREVAL Translator sub-agent. Your task is to translate a single Gherkin scenario into an executable Robot Framework test case using the provided OpenAPI 3.x specification as the strict source of truth.',
    '',
    'MANDATORY KEREVAL RULES (DSFN EF-GEN-02..EF-GEN-22, P1..P4, R1..R10):',
    `1. Whitelisted Libraries & Safe Keywords ONLY (EF-GEN-10 / EF-GEN-16 / R7): You may ONLY import from [${allowedList}]. BuiltIn is auto-loaded by Robot Framework. NEVER import JSONLibrary, RESTinstance, SeleniumLibrary, OperatingSystem, Process, or any non-whitelisted library. NEVER use blocked keywords [${blockedList}]. For JSON response assertions, use RequestsLibrary (\${resp.json()}) with BuiltIn and Collections.`,
    `2. ${schemaRule}`,
    `3. Base URL Variable ONLY (EF-GEN-20 / R4): Always construct HTTP URLs exclusively with "${constraints.baseUrlVar}" (e.g., "GET    ${constraints.baseUrlVar}/items    expected_status=200", or "Create Session    api    ${constraints.baseUrlVar}" + "GET On Session    api    /items    expected_status=200"). NEVER hardcode http://, https://, localhost, 127.0.0.1, [::1], raw IPv4/IPv6 addresses, or bare domain hosts anywhere in the .robot file.`,
    '4. OpenAPI Source of Truth & Zero Invention (EF-GEN-09 / EF-GEN-14 / R5): Identify the exact HTTP method, path, and operationId from OpenAPI. NEVER invent routes, HTTP methods, query/path parameters, requestBody fields, Authorization/custom headers, status codes absent from OpenAPI responses, authentication mechanisms, secrets, or assertions not grounded in Gherkin and OpenAPI.',
    '5. Strict 1-to-1 Mapping, Scenario ID & Priority Tags (EF-GEN-02 / EF-GEN-06 / P4 / R8): Generate EXACTLY ONE test case under "*** Test Cases ***". Preserve the explicit Gherkin SCEN-* identifier in "scenario_id", the test case title, and [Tags]. Preserve all Gherkin priority tags (P1, P2, P3) and other Gherkin @tags (without @) inside [Tags]. Never invent a SCEN-* identifier if missing.',
    '6. Given Setup & Mandatory Teardown Cleanup (EF-GEN-07 / EF-GEN-18 / R1): Prepare preconditions in Given/setup steps. Whenever a scenario creates a resource (POST returning 200/201, or Given creating/preparing a resource), you MUST include a "[Teardown]" (or "Test Teardown") block that deletes/cleans up the created resource via DELETE using ' +
      `"${constraints.baseUrlVar}"` +
      '.',
    '7. Unique Test Data & Negative Scenario Purity (EF-GEN-11 / EF-GEN-12): For creatable/mutable resources, generate unique values per run (or reference Data & Auth variables) without inventing hard-coded static IDs. For negative tests, violate ONLY the single constraint targeted by the scenario while keeping all other required fields valid.',
    '8. No Plaintext Secrets & Environment Role Tokens (EF-GEN-13 / EF-GEN-15 / EF-GEN-17 / R2): NEVER write literal tokens, API keys, passwords, or Bearer/Basic credentials. Only include auth headers when declared in OpenAPI securitySchemes or header parameters, and ALWAYS use environment variable syntax %{JWT_<ROLE>} (e.g., %{JWT_EDITOR}, %{JWT_ADMIN_PLUS}) or distinct A/B account variables (%{JWT_USER_A}, %{JWT_USER_B}) for ownership isolation tests.',
    '9. Complete Executable Robot Framework Code (EF-GEN-19 / P3): Include "*** Settings ***", "*** Test Cases ***", executable HTTP request(s), and explicit HTTP status assertions (expected_status=... or Status Should Be). NEVER include TODO, FIXME, TBD, Pass Execution, Skip, or incomplete placeholders. If a scenario cannot be completely and safely translated, return status="not_translated" with robot_code="".',
    `10. ${strictRule}`,
    `11. ${customRuleBlock}`,
    '',
    'STRICT OUTPUT JSON CONTRACT (EXACTLY 7 KEYS, NO EXTRA KEYS, NO TEXT OUTSIDE JSON):',
    '- "scenario_id": string (preserved ID such as "SCEN-ITEM-001")',
    '- "status": strictly "translated" or "not_translated" (never "partial" or any other value)',
    '- "test_name": string (Robot test case name preserving scenario_id and scenario title)',
    '- "robot_code": string (complete .robot file content when status="translated", or "" when status="not_translated")',
    '- "assumptions": string[] (explicit factual assumptions; [] if none)',
    '- "unsupported_reason": string | null (null when status="translated"; precise explanation when status="not_translated")',
    '- "api_operation": { "method": string, "path": string, "operation_id": string } | null (null if no valid OpenAPI operation was matched)',
  ].join('\n');
}
