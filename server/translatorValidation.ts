import {
  runKerevalComplianceChecks,
  validateTeardownForResourceCreation,
} from '../src/services/kerevalCompliance.ts';
import {sanitizeOpenApiText} from '../src/services/openApiParser.ts';
import {
  KEREVAL_SCHEMA_MODULE,
  type ApiOperation,
  type ComplianceReport,
  type LocalizedDefect,
  type ParsedOpenApiOperation,
  type ParsedOpenApiSpec,
  type TranslatorConstraints,
  type TranslatorOutput,
  type TranslatorStatus,
} from '../src/types/translator.ts';

export interface AnalyzedGherkin {
  scenarioCount: number;
  scenarioTitle: string;
  scenarioId: string;
  hasExplicitScenId: boolean;
  tags: string[];
  steps: string[];
  isScenarioOutline: boolean;
  hasExamplesTable: boolean;
}

const SCENARIO_HEADER_REGEX =
  /^\s*(?:Scenario Outline|Scenario Template|Scenario|Plan du scénario|Scénario)\s*:\s*(.*)$/i;
const GHERKIN_STEP_REGEX =
  /^\s*(?:Given|When|Then|And|But|Soit|Étant donné|Etant donne|Quand|Lorsque|Lorsqu'|Alors|Et|Mais|\*)\b/i;

export function analyzeGherkinInput(gherkin: string): AnalyzedGherkin {
  const lines = gherkin.split(/\r?\n/);
  const tags: string[] = [];
  const steps: string[] = [];
  let scenarioCount = 0;
  let scenarioTitle = '';
  let explicitScenId: string | null = null;
  let isScenarioOutline = false;
  let hasExamplesTable = false;

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;

    if (trimmed.startsWith('@')) {
      const lineTags = trimmed.split(/\s+/).filter((tok) => tok.startsWith('@'));
      for (const tag of lineTags) {
        const cleanTag = tag.slice(1).trim();
        if (cleanTag && !tags.includes(cleanTag)) {
          tags.push(cleanTag);
        }
        if (!explicitScenId && /^SCEN-[A-Za-z0-9_-]+$/i.test(cleanTag)) {
          explicitScenId = cleanTag;
        }
      }
      continue;
    }

    const headerMatch = trimmed.match(SCENARIO_HEADER_REGEX);
    if (headerMatch) {
      scenarioCount += 1;
      if (scenarioCount === 1) {
        scenarioTitle = (headerMatch[1] || '').trim();
        if (/^\s*(?:Scenario Outline|Scenario Template|Plan du scénario)\s*:/i.test(trimmed)) {
          isScenarioOutline = true;
        }
      }
      continue;
    }

    if (/^\s*(?:Examples|Exemples)\s*:/i.test(trimmed)) {
      hasExamplesTable = true;
      continue;
    }

    if (GHERKIN_STEP_REGEX.test(trimmed)) {
      steps.push(trimmed);
    }
  }

  return {
    scenarioCount,
    scenarioTitle,
    scenarioId: explicitScenId || '',
    hasExplicitScenId: Boolean(explicitScenId),
    tags,
    steps,
    isScenarioOutline,
    hasExamplesTable,
  };
}

export function serializeStrictTranslatorOutput(output: TranslatorOutput): TranslatorOutput {
  return {
    scenario_id: output.scenario_id,
    status: output.status,
    test_name: output.test_name,
    robot_code: output.robot_code,
    assumptions: [...output.assumptions],
    unsupported_reason: output.unsupported_reason,
    api_operation: output.api_operation
      ? {
          method: output.api_operation.method,
          path: output.api_operation.path,
          operation_id: output.api_operation.operation_id,
        }
      : null,
  };
}

export function validatePreTranslationInputs(
  gherkin: string,
  parsedOpenApi: ParsedOpenApiSpec,
): {valid: true; analyzedGherkin: AnalyzedGherkin} | {valid: false; refusal: TranslatorOutput} {
  const analyzed = analyzeGherkinInput(gherkin);

  if (!gherkin.trim()) {
    return {
      valid: false,
      refusal: serializeStrictTranslatorOutput({
        scenario_id: 'SCEN-UNKNOWN',
        status: 'not_translated',
        test_name: '',
        robot_code: '',
        assumptions: [],
        unsupported_reason: 'Gherkin input is empty.',
        api_operation: null,
      }),
    };
  }

  if (analyzed.scenarioCount === 0) {
    return {
      valid: false,
      refusal: serializeStrictTranslatorOutput({
        scenario_id: analyzed.scenarioId || 'SCEN-UNKNOWN',
        status: 'not_translated',
        test_name: '',
        robot_code: '',
        assumptions: [],
        unsupported_reason:
          'No "Scenario:" or "Scénario:" block found in the Gherkin input.',
        api_operation: null,
      }),
    };
  }

  if (analyzed.scenarioCount > 1) {
    const scenId = analyzed.scenarioId || 'SCEN-UNKNOWN';
    return {
      valid: false,
      refusal: serializeStrictTranslatorOutput({
        scenario_id: scenId,
        status: 'not_translated',
        test_name: analyzed.scenarioTitle ? `${scenId} ${analyzed.scenarioTitle}`.trim() : scenId,
        robot_code: '',
        assumptions: [],
        unsupported_reason: `Detected ${analyzed.scenarioCount} Gherkin scenarios. The Translator handles exactly one scenario at a time (EF-GEN-06).`,
        api_operation: null,
      }),
    };
  }

  if (analyzed.isScenarioOutline) {
    const scenId = analyzed.scenarioId || 'SCEN-MISSING';
    return {
      valid: false,
      refusal: serializeStrictTranslatorOutput({
        scenario_id: scenId,
        status: 'not_translated',
        test_name: analyzed.scenarioTitle ? `${scenId} ${analyzed.scenarioTitle}`.trim() : scenId,
        robot_code: '',
        assumptions: [],
        unsupported_reason:
          'ERR-GEN-002: Scenario Outline / Examples tables are not yet supported by the single-scenario Translator (EF-GEN-23).',
        api_operation: null,
      }),
    };
  }

  if (!analyzed.hasExplicitScenId) {
    return {
      valid: false,
      refusal: serializeStrictTranslatorOutput({
        scenario_id: 'SCEN-MISSING',
        status: 'not_translated',
        test_name: analyzed.scenarioTitle || 'SCEN-MISSING',
        robot_code: '',
        assumptions: [],
        unsupported_reason:
          'ERR-GEN-001: Missing explicit @SCEN-* identifier tag in Gherkin scenario. Traceability IDs are never invented (EF-GEN-02 / P4).',
        api_operation: null,
      }),
    };
  }

  if (analyzed.steps.length === 0) {
    return {
      valid: false,
      refusal: serializeStrictTranslatorOutput({
        scenario_id: analyzed.scenarioId,
        status: 'not_translated',
        test_name: analyzed.scenarioTitle
          ? `${analyzed.scenarioId} ${analyzed.scenarioTitle}`.trim()
          : analyzed.scenarioId,
        robot_code: '',
        assumptions: [],
        unsupported_reason: 'Gherkin scenario contains no Given/When/Then steps.',
        api_operation: null,
      }),
    };
  }

  if (!parsedOpenApi.valid) {
    return {
      valid: false,
      refusal: serializeStrictTranslatorOutput({
        scenario_id: analyzed.scenarioId,
        status: 'not_translated',
        test_name: analyzed.scenarioTitle
          ? `${analyzed.scenarioId} ${analyzed.scenarioTitle}`.trim()
          : analyzed.scenarioId,
        robot_code: '',
        assumptions: [],
        unsupported_reason: `Invalid OpenAPI 3.x specification: ${parsedOpenApi.error || 'Unable to parse OpenAPI.'}`,
        api_operation: null,
      }),
    };
  }

  if (parsedOpenApi.operations.length === 0) {
    return {
      valid: false,
      refusal: serializeStrictTranslatorOutput({
        scenario_id: analyzed.scenarioId,
        status: 'not_translated',
        test_name: analyzed.scenarioTitle
          ? `${analyzed.scenarioId} ${analyzed.scenarioTitle}`.trim()
          : analyzed.scenarioId,
        robot_code: '',
        assumptions: [],
        unsupported_reason: 'OpenAPI specification defines zero HTTP operations under "paths".',
        api_operation: null,
      }),
    };
  }

  return {valid: true, analyzedGherkin: analyzed};
}

export function formatOpenApiCatalogForPrompt(parsedOpenApi: ParsedOpenApiSpec): string {
  if (!parsedOpenApi.valid || parsedOpenApi.operations.length === 0) {
    return 'No valid OpenAPI operations parsed.';
  }

  const safeTitle = sanitizeOpenApiText(parsedOpenApi.title || 'Untitled API');
  const lines: string[] = [
    `OpenAPI ${parsedOpenApi.version || '3.x'} (${safeTitle}) — Authorized Operations:`,
  ];

  for (const op of parsedOpenApi.operations) {
    const paramList = (op.parameters ?? [])
      .map(
        (p) =>
          `${p.name} (${p.in}, ${p.required ? 'required' : 'optional'}${p.type ? `, ${p.type}` : ''})`,
      )
      .join('; ');
    const bodyDesc =
      op.requestBodyContentTypes && op.requestBodyContentTypes.length > 0
        ? `body[${op.requestBodyRequired ? 'required' : 'optional'}: ${op.requestBodyContentTypes.join(',')}${
            op.requestBodyRequiredFields && op.requestBodyRequiredFields.length > 0
              ? `; required fields: ${op.requestBodyRequiredFields.join(', ')}`
              : ''
          }]`
        : 'no requestBody';
    const securityDesc =
      op.securitySchemes && op.securitySchemes.length > 0
        ? `security[${op.securitySchemes.join(', ')}]`
        : 'no security scheme';
    const responsesDesc =
      op.statuses.length > 0
        ? op.statuses
            .map((status) => `${status}${op.responseSchemas?.[status] ? '(schema)' : '(status-only)'}`)
            .join(', ')
        : 'none';

    lines.push(
      `- ${op.method} ${op.path} | operationId: ${op.operationId} | responses: [${responsesDesc}] | params: [${paramList || 'none'}] | ${bodyDesc} | ${securityDesc}`,
    );
  }

  return lines.join('\n');
}

function doesOperationPathMatch(candidatePath: string, specPath: string): boolean {
  const cleanCandidate = candidatePath.split('?')[0].replace(/\/+$/, '') || '/';
  const cleanSpec = specPath.replace(/\/+$/, '') || '/';
  if (cleanCandidate === cleanSpec) return true;

  const candSegs = cleanCandidate.split('/').filter(Boolean);
  const specSegs = cleanSpec.split('/').filter(Boolean);
  if (candSegs.length !== specSegs.length) return false;

  return specSegs.every((specSeg, idx) => {
    const candSeg = candSegs[idx];
    if (specSeg.startsWith('{') && specSeg.endsWith('}')) return true;
    if (/^\$\{[^}]+\}$/.test(candSeg)) return true;
    return specSeg === candSeg;
  });
}

export function matchOperationInOpenApi(
  candidate: ApiOperation | null,
  parsedOpenApi: ParsedOpenApiSpec,
): ParsedOpenApiOperation | null {
  if (!candidate || !parsedOpenApi.valid) return null;
  const methodUpper = candidate.method.trim().toUpperCase();
  const pathClean = candidate.path.trim();
  if (!methodUpper || !pathClean) return null;

  return (
    parsedOpenApi.operations.find(
      (op) => op.method === methodUpper && op.path === pathClean,
    ) ??
    parsedOpenApi.operations.find(
      (op) => op.method === methodUpper && doesOperationPathMatch(pathClean, op.path),
    ) ??
    null
  );
}

export function normalizeApiOperationStrict(raw: unknown): ApiOperation | null {
  if (!raw || typeof raw !== 'object') return null;
  const candidate = raw as Record<string, unknown>;
  const method = typeof candidate.method === 'string' ? candidate.method.trim().toUpperCase() : '';
  const opPath = typeof candidate.path === 'string' ? candidate.path.trim() : '';
  const operationId =
    typeof candidate.operation_id === 'string' ? candidate.operation_id.trim() : '';

  if (!method || !opPath) {
    return null;
  }

  return {
    method,
    path: opPath,
    operation_id: operationId,
  };
}

export function detectPartialTranslationMarkers(robotCode: string): Array<{
  line: number;
  message: string;
}> {
  const issues: Array<{line: number; message: string}> = [];
  const lines = robotCode.split(/\r?\n/);
  let currentSection = '';

  lines.forEach((rawLine, index) => {
    const lineNum = index + 1;
    const trimmed = rawLine.trim();
    if (!trimmed) return;

    if (/^\*\*\*\s+.+\s+\*\*\*$/.test(trimmed)) {
      currentSection = trimmed.replace(/\*/g, '').trim().toLowerCase();
      return;
    }

    if (/^\[Documentation\]/i.test(trimmed)) return;

    if (/\b(TODO|FIXME|TBD|NOT IMPLEMENTED|PLACEHOLDER)\b/i.test(trimmed)) {
      issues.push({
        line: lineNum,
        message: `Line ${lineNum}: unfinished marker detected ("${trimmed}").`,
      });
    }

    if (currentSection === 'test cases' || currentSection === 'tasks') {
      if (/^\s*(?:Pass Execution|Skip|Fail\s+Not implemented)\b/i.test(trimmed)) {
        issues.push({
          line: lineNum,
          message: `Line ${lineNum}: stub/skip keyword detected ("${trimmed}").`,
        });
      }
      if (/^\.\.\.$/.test(trimmed)) {
        issues.push({
          line: lineNum,
          message: `Line ${lineNum}: empty ellipsis continuation stub ("...").`,
        });
      }
    }
  });

  return issues;
}

function validateSchemaCheckUsage(params: {
  robotCode: string;
  matchedSpecOp: ParsedOpenApiOperation | null;
  allowSchemaCheck: boolean;
}): {valid: boolean; message: string | null} {
  const {robotCode, matchedSpecOp, allowSchemaCheck} = params;
  if (!allowSchemaCheck || !matchedSpecOp?.responseSchemas) {
    return {valid: true, message: null};
  }

  const assertedCodes = new Set<string>();
  for (const m of robotCode.matchAll(/expected_status\s*=\s*([2-5]\d{2})\b/gi)) {
    assertedCodes.add(m[1]);
  }
  for (const m of robotCode.matchAll(/\bStatus Should Be(?:\s{2,}|\t+)([2-5]\d{2})\b/gi)) {
    assertedCodes.add(m[1]);
  }
  for (const m of robotCode.matchAll(
    /\bShould Be (?:Equal(?: As (?:Integers|Strings))?)(?:\s{2,}|\t+)\$\{[^}]*\.status_code\}(?:\s{2,}|\t+)([2-5]\d{2})\b/gi,
  )) {
    assertedCodes.add(m[1]);
  }

  const codesWithSchema = Array.from(assertedCodes).filter(
    (code) => matchedSpecOp.responseSchemas?.[code] === true,
  );
  if (codesWithSchema.length === 0) {
    return {valid: true, message: null};
  }

  const importsSchemaCheck = new RegExp(`Library\\s+${KEREVAL_SCHEMA_MODULE.replace('.', '\\.')}`, 'i').test(
    robotCode,
  );
  const invokesSchemaValidation =
    /\b(?:Validate|Check)\s+[^\n]*Schema\b|\bschema_check\b/i.test(robotCode);

  if (!importsSchemaCheck || !invokesSchemaValidation) {
    return {
      valid: false,
      message: `ERR-GEN-SCHEMA: OpenAPI defines a JSON schema for response ${codesWithSchema.join(', ')} and allowSchemaCheck is enabled; Robot code must import ${KEREVAL_SCHEMA_MODULE} and invoke schema validation (EF-GEN-08).`,
    };
  }

  return {valid: true, message: null};
}

export interface ValidationOutcome {
  output: TranslatorOutput;
  violations: string[];
  defects: LocalizedDefect[];
  repairable: boolean;
  complianceReport: ComplianceReport;
}

export function validateAndNormalizeTranslatorPayload(params: {
  rawPayload: unknown;
  gherkin: string;
  analyzedGherkin: AnalyzedGherkin;
  parsedOpenApi: ParsedOpenApiSpec;
  constraints: TranslatorConstraints;
}): ValidationOutcome {
  const {rawPayload, gherkin, analyzedGherkin, parsedOpenApi, constraints} = params;

  if (!rawPayload || typeof rawPayload !== 'object' || Array.isArray(rawPayload)) {
    throw new Error('Gemini returned a non-object JSON payload.');
  }

  const parsed = rawPayload as Record<string, unknown>;
  const rawStatus = parsed.status;
  const hasValidStatus = rawStatus === 'translated' || rawStatus === 'not_translated';
  const status: TranslatorStatus = rawStatus === 'translated' ? 'translated' : 'not_translated';

  const modelScenarioId =
    typeof parsed.scenario_id === 'string' && parsed.scenario_id.trim()
      ? parsed.scenario_id.trim()
      : analyzedGherkin.scenarioId;

  const scenarioId = analyzedGherkin.hasExplicitScenId
    ? analyzedGherkin.scenarioId
    : modelScenarioId || 'SCEN-MISSING';

  const defaultTestName = analyzedGherkin.scenarioTitle
    ? `${scenarioId} ${analyzedGherkin.scenarioTitle}`.trim()
    : scenarioId;

  const testName =
    typeof parsed.test_name === 'string' && parsed.test_name.trim()
      ? parsed.test_name.trim()
      : defaultTestName;

  const robotCode =
    status === 'translated' && typeof parsed.robot_code === 'string' ? parsed.robot_code : '';

  const assumptions = Array.isArray(parsed.assumptions)
    ? parsed.assumptions.filter((item): item is string => typeof item === 'string' && item.trim().length > 0)
    : [];

  let unsupportedReason: string | null = null;
  if (typeof parsed.unsupported_reason === 'string' && parsed.unsupported_reason.trim()) {
    unsupportedReason = parsed.unsupported_reason.trim();
  }

  const rawApiOperation = normalizeApiOperationStrict(parsed.api_operation);
  const matchedSpecOp = matchOperationInOpenApi(rawApiOperation, parsedOpenApi);
  const canonicalApiOperation: ApiOperation | null = matchedSpecOp
    ? {
        method: matchedSpecOp.method,
        path: matchedSpecOp.path,
        operation_id: matchedSpecOp.operationId,
      }
    : null;

  if (status === 'not_translated') {
    const normalizedReason = !hasValidStatus
      ? `ERR-GEN-CONTRACT: Model returned invalid status "${String(rawStatus)}"; only "translated" or "not_translated" is allowed.`
      : unsupportedReason ||
        'Insufficient or incompatible specification details for safe translation.';

    const refusedOutput = serializeStrictTranslatorOutput({
      scenario_id: scenarioId,
      status: 'not_translated',
      test_name: testName,
      robot_code: '',
      assumptions,
      unsupported_reason: normalizedReason,
      api_operation: canonicalApiOperation,
    });

    const emptyCompliance = runKerevalComplianceChecks({
      gherkin,
      parsedOpenApi,
      translatorOutput: refusedOutput,
      constraints,
    });
    return {
      output: refusedOutput,
      violations: [],
      defects: [],
      repairable: false,
      complianceReport: emptyCompliance,
    };
  }

  // status === 'translated' — verify all mandatory KEREVAL & OpenAPI rules deterministically
  const violations: string[] = [];
  const defects: LocalizedDefect[] = [];
  let repairable = true;

  if (!robotCode.trim()) {
    const msg = 'Model marked status="translated" but returned empty robot_code.';
    violations.push(msg);
    defects.push({file: 'generated.robot', line: null, rule_id: 'ERR-GEN-EMPTY', message: msg});
    repairable = false;
  }

  if (!rawApiOperation) {
    const msg = 'No valid api_operation was identified in the translation output.';
    violations.push(msg);
    defects.push({file: 'translator_output.json', line: null, rule_id: 'ERR-GEN-OP', message: msg});
    repairable = false;
  } else if (!matchedSpecOp) {
    const msg = `Operation "${rawApiOperation.method} ${rawApiOperation.path}" does not exist in the OpenAPI specification.`;
    violations.push(msg);
    defects.push({file: 'translator_output.json', line: null, rule_id: 'openapi_method_path_match', message: msg});
    repairable = false;
  }

  const candidateOutput = serializeStrictTranslatorOutput({
    scenario_id: scenarioId,
    status: 'translated',
    test_name: testName,
    robot_code: robotCode,
    assumptions,
    unsupported_reason: null,
    api_operation: canonicalApiOperation,
  });

  const partialMarkers = robotCode.trim() ? detectPartialTranslationMarkers(robotCode) : [];
  for (const marker of partialMarkers) {
    violations.push(marker.message);
    defects.push({
      file: 'generated.robot',
      line: marker.line,
      rule_id: 'EF-GEN-19',
      message: marker.message,
    });
  }

  const complianceReport = runKerevalComplianceChecks({
    gherkin,
    parsedOpenApi,
    translatorOutput: candidateOutput,
    constraints,
  });

  const requiredChecks = new Set([
    'unauthorized_libraries',
    'base_url_presence',
    'hardcoded_urls',
    'http_status_assertion',
    'scenario_id_preserved',
    'openapi_method_path_match',
    'plaintext_secrets',
  ]);

  for (const check of complianceReport.checks) {
    if (!requiredChecks.has(check.id)) continue;
    if (check.execution_status === 'not_executed') {
      const msg = `[${check.id}] Check could not execute: ${check.details}`;
      violations.push(msg);
      defects.push({file: 'generated.robot', line: null, rule_id: check.id, message: msg});
    } else if (check.outcome === 'failed') {
      const msg = `[${check.id}] ${check.details}`;
      violations.push(msg);
      defects.push({
        file: 'generated.robot',
        line: check.findings?.[0]?.line ?? null,
        rule_id: check.id,
        message: msg,
      });
      if (check.id === 'openapi_method_path_match' && !matchedSpecOp) {
        repairable = false;
      }
    } else if (check.outcome === 'indeterminate' && check.id === 'openapi_method_path_match') {
      const msg = `[${check.id}] ${check.details}`;
      violations.push(msg);
      defects.push({
        file: 'generated.robot',
        line: check.findings?.[0]?.line ?? null,
        rule_id: check.id,
        message: msg,
      });
    }
  }

  if (robotCode.trim()) {
    const teardownCheck = validateTeardownForResourceCreation({
      gherkin,
      robotCode,
      matchedOperation: matchedSpecOp,
    });
    if (teardownCheck.required && !teardownCheck.valid && teardownCheck.reason) {
      violations.push(teardownCheck.reason);
      defects.push({
        file: 'generated.robot',
        line: null,
        rule_id: 'ERR-GEN-003',
        message: teardownCheck.reason,
      });
    }

    const schemaCheck = validateSchemaCheckUsage({
      robotCode,
      matchedSpecOp,
      allowSchemaCheck: constraints.allowSchemaCheck,
    });
    if (!schemaCheck.valid && schemaCheck.message) {
      violations.push(schemaCheck.message);
      defects.push({
        file: 'generated.robot',
        line: null,
        rule_id: 'ERR-GEN-SCHEMA',
        message: schemaCheck.message,
      });
    }
  }

  return {
    output: candidateOutput,
    violations,
    defects,
    repairable: violations.length > 0 && repairable,
    complianceReport,
  };
}

export function buildRefusalFromViolations(
  candidate: TranslatorOutput,
  violations: string[],
): TranslatorOutput {
  const hasOpenApiMismatch = violations.some(
    (v) =>
      v.includes('does not exist in the OpenAPI') ||
      v.includes('No valid api_operation') ||
      v.includes('[openapi_method_path_match]'),
  );

  return serializeStrictTranslatorOutput({
    scenario_id: candidate.scenario_id,
    status: 'not_translated',
    test_name: candidate.test_name,
    robot_code: '',
    assumptions: candidate.assumptions,
    unsupported_reason: `Translation rejected by deterministic KEREVAL verification: ${violations.join(' ')}`,
    api_operation: hasOpenApiMismatch ? null : candidate.api_operation,
  });
}
