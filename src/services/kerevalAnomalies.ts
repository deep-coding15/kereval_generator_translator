import type {
  AnomalyReport,
  ComplianceCheckId,
  ComplianceReport,
  DetectedAnomaly,
  ParsedOpenApiSpec,
  TranslatorConstraints,
  TranslatorOutput,
  UiLocale,
  ValidationAcceptanceStatus,
} from '../types/translator';

const CHECK_RULE_MAP: Record<ComplianceCheckId, string> = {
  unauthorized_libraries: 'KEREVAL-RULE-01',
  base_url_presence: 'KEREVAL-RULE-02',
  hardcoded_urls: 'KEREVAL-RULE-03',
  http_status_assertion: 'KEREVAL-RULE-04',
  scenario_id_preserved: 'KEREVAL-RULE-05',
  openapi_method_path_match: 'KEREVAL-RULE-06',
  plaintext_secrets: 'KEREVAL-RULE-07',
};

function findGherkinScenarioLine(gherkin: string): number | null {
  const lines = gherkin.split(/\r?\n/);
  const idx = lines.findIndex((line) => /^\s*(Scenario(?: Outline)?|Scénario):/i.test(line));
  return idx >= 0 ? idx + 1 : 1;
}

function getGherkinScenarioSnippet(gherkin: string, lineNum: number | null): string | null {
  if (!lineNum) return null;
  const lines = gherkin.split(/\r?\n/);
  return lines[lineNum - 1]?.trim() || null;
}

function inferOpenApiFilename(rawOpenApi: string, parsedOpenApi: ParsedOpenApiSpec): 'openapi.json' | 'openapi.yaml' {
  if (parsedOpenApi.format === 'json' || rawOpenApi.trim().startsWith('{')) {
    return 'openapi.json';
  }
  return 'openapi.yaml';
}

export function buildKerevalAnomalyReport(params: {
  gherkin: string;
  openapi: string;
  parsedOpenApi: ParsedOpenApiSpec;
  translatorOutput: TranslatorOutput;
  complianceReport: ComplianceReport;
  constraints: TranslatorConstraints;
  locale: UiLocale;
}): AnomalyReport {
  const {gherkin, openapi, parsedOpenApi, translatorOutput, complianceReport, constraints, locale} = params;
  const isFr = locale === 'fr';
  const anomalies: DetectedAnomaly[] = [];
  const openApiFile = inferOpenApiFilename(openapi, parsedOpenApi);

  // 1. Real OpenAPI specification parse/validation failure -> Critical (Blocking)
  if (!parsedOpenApi.valid) {
    anomalies.push({
      id: 'ANOM-SPEC-001',
      severity: 'critical',
      nature: 'blocking_error',
      blocking: true,
      title: isFr ? 'Spécification OpenAPI invalide' : 'Invalid OpenAPI specification',
      description:
        parsedOpenApi.error ||
        (isFr
          ? 'La spécification OpenAPI ne respecte pas le format YAML/JSON 3.x attendu.'
          : 'The OpenAPI specification does not match a valid 3.x YAML/JSON document.'),
      origin: 'openapi_parser',
      rule_id: 'KEREVAL-OPENAPI-01',
      file: openApiFile,
      line: parsedOpenApi.errorLine,
      code_snippet: null,
      recommendation: isFr
        ? 'Corrigez la syntaxe YAML/JSON ainsi que les champs racines "openapi: 3.x" et "paths" avant de relancer la génération.'
        : 'Fix the YAML/JSON syntax and ensure root "openapi: 3.x" and "paths" fields are present before regenerating.',
      check_executed: true,
    });
  }

  // 2. Translator refusal (not_translated) -> Major
  if (translatorOutput.status === 'not_translated') {
    const scenLine = findGherkinScenarioLine(gherkin);
    anomalies.push({
      id: 'ANOM-TR-001',
      severity: 'major',
      nature: 'warning',
      blocking: false,
      title: isFr ? 'Scénario non traduit (not_translated)' : 'Scenario not translated (not_translated)',
      description:
        translatorOutput.unsupported_reason ||
        (isFr
          ? 'Le Traducteur a refusé la génération faute d’informations suffisantes dans les entrées.'
          : 'The Translator refused generation due to insufficient or ambiguous input details.'),
      origin: 'translator_status',
      rule_id: 'KEREVAL-TRANSLATOR-01',
      file: 'scenario.feature',
      line: scenLine,
      code_snippet: getGherkinScenarioSnippet(gherkin, scenLine),
      recommendation: isFr
        ? 'Complétez le scénario Gherkin ou la spécification OpenAPI (route, méthode, statut ou schéma attendu), ou ajustez le mode strict si pertinent.'
        : 'Complete the Gherkin scenario or OpenAPI specification (route, method, status, or schema), or review strict mode settings.',
      check_executed: true,
    });
  }

  // 3. Real deterministic KEREVAL compliance check results
  for (const check of complianceReport.checks) {
    const ruleId = CHECK_RULE_MAP[check.id];

    if (check.execution_status === 'not_executed') {
      anomalies.push({
        id: `ANOM-UNEX-${ruleId.slice(-2)}`,
        severity: 'info_warning',
        nature: 'warning',
        blocking: false,
        title: isFr ? `Contrôle non exécuté (${ruleId})` : `Check not executed (${ruleId})`,
        description: check.details,
        origin: 'deterministic_compliance',
        rule_id: ruleId,
        file: check.id === 'openapi_method_path_match' && !parsedOpenApi.valid ? openApiFile : 'generated.robot',
        line: null,
        code_snippet: null,
        recommendation: isFr
          ? 'Ce contrôle n’a pas été exécuté faute de code Robot ou de spécification exploitable ; ne le considérez jamais comme validé.'
          : 'This check did not run due to missing Robot code or invalid spec; never treat it as passed.',
        check_executed: false,
      });
      continue;
    }

    if (check.outcome === 'failed') {
      const firstFinding = check.findings?.[0];

      switch (check.id) {
        case 'unauthorized_libraries':
          anomalies.push({
            id: 'ANOM-LIB-001',
            severity: 'critical',
            nature: 'blocking_error',
            blocking: true,
            title: isFr ? 'Bibliothèque Robot Framework non autorisée' : 'Unauthorized Robot Framework library',
            description: check.details,
            origin: 'deterministic_compliance',
            rule_id: ruleId,
            file: 'generated.robot',
            line: firstFinding?.line ?? null,
            code_snippet: firstFinding?.snippet ?? null,
            recommendation: isFr
              ? 'Limitez strictement les imports à RequestsLibrary, BuiltIn, Collections, String (et schema_check.py si autorisé).'
              : 'Restrict imports strictly to RequestsLibrary, BuiltIn, Collections, String (and schema_check.py if enabled).',
            check_executed: true,
          });
          break;

        case 'plaintext_secrets':
          anomalies.push({
            id: 'ANOM-SEC-001',
            severity: 'critical',
            nature: 'blocking_error',
            blocking: true,
            title: isFr
              ? 'Secret potentiel en clair détecté (heuristique partielle)'
              : 'Potential plaintext secret detected (partial heuristic)',
            description: check.details,
            origin: 'deterministic_compliance',
            rule_id: ruleId,
            file: 'generated.robot',
            line: firstFinding?.line ?? null,
            code_snippet: firstFinding?.snippet ?? null,
            recommendation: isFr
              ? 'Remplacez tout identifiant ou jeton littéral par une variable Robot injectée à l’exécution (ex. ${API_TOKEN}). Note : cette détection lexicale est partielle.'
              : 'Replace any literal credential or token with a runtime Robot variable (e.g. ${API_TOKEN}). Note: lexical pattern matching is partial.',
            check_executed: true,
          });
          break;

        case 'openapi_method_path_match':
          anomalies.push({
            id: 'ANOM-API-001',
            severity: 'critical',
            nature: 'blocking_error',
            blocking: true,
            title: isFr
              ? 'Incohérence entre appel HTTP et spécification OpenAPI'
              : 'HTTP method or path mismatch with OpenAPI spec',
            description: check.details,
            origin: 'deterministic_compliance',
            rule_id: ruleId,
            file: 'generated.robot',
            line: firstFinding?.line ?? null,
            code_snippet: firstFinding?.snippet ?? null,
            recommendation: isFr
              ? 'Vérifiez que la méthode et la route appelées dans le code Robot existent exactement sous "paths" dans la spécification OpenAPI.'
              : 'Verify that the HTTP method and route called in the Robot code exist under "paths" in the OpenAPI specification.',
            check_executed: true,
          });
          break;

        case 'hardcoded_urls':
          anomalies.push({
            id: 'ANOM-URL-001',
            severity: 'major',
            nature: 'warning',
            blocking: false,
            title: isFr ? 'URL codée en dur détectée' : 'Hardcoded URL detected',
            description: check.details,
            origin: 'deterministic_compliance',
            rule_id: ruleId,
            file: 'generated.robot',
            line: firstFinding?.line ?? null,
            code_snippet: firstFinding?.snippet ?? null,
            recommendation: isFr
              ? `Remplacez l’URL fixe par la variable configurée (${constraints.baseUrlVar}) suivie du chemin relatif.`
              : `Replace the hardcoded URL with the configured base URL variable (${constraints.baseUrlVar}) plus relative path.`,
            check_executed: true,
          });
          break;

        case 'base_url_presence':
          anomalies.push({
            id: 'ANOM-BASE-001',
            severity: 'major',
            nature: 'warning',
            blocking: false,
            title: isFr
              ? `Variable ${constraints.baseUrlVar} absente des appels HTTP`
              : `Missing ${constraints.baseUrlVar} in HTTP calls`,
            description: check.details,
            origin: 'deterministic_compliance',
            rule_id: ruleId,
            file: 'generated.robot',
            line: firstFinding?.line ?? null,
            code_snippet: firstFinding?.snippet ?? null,
            recommendation: isFr
              ? `Assurez-vous que les appels RequestsLibrary ou Create Session utilisent explicitement ${constraints.baseUrlVar}.`
              : `Ensure RequestsLibrary calls or Create Session explicitly reference ${constraints.baseUrlVar}.`,
            check_executed: true,
          });
          break;

        case 'http_status_assertion':
          anomalies.push({
            id: 'ANOM-STAT-001',
            severity: 'major',
            nature: 'warning',
            blocking: false,
            title: isFr ? 'Assertion sur le statut HTTP absente' : 'Missing HTTP status assertion',
            description: check.details,
            origin: 'deterministic_compliance',
            rule_id: ruleId,
            file: 'generated.robot',
            line: firstFinding?.line ?? null,
            code_snippet: firstFinding?.snippet ?? null,
            recommendation: isFr
              ? 'Ajoutez expected_status=... sur l’appel HTTP ou le mot-clé "Status Should Be".'
              : 'Add expected_status=... to the HTTP request or call "Status Should Be".',
            check_executed: true,
          });
          break;

        case 'scenario_id_preserved':
          anomalies.push({
            id: 'ANOM-ID-001',
            severity: 'minor',
            nature: 'warning',
            blocking: false,
            title: isFr ? 'Identifiant de scénario non conservé' : 'Scenario ID not preserved',
            description: check.details,
            origin: 'deterministic_compliance',
            rule_id: ruleId,
            file: 'generated.robot',
            line: firstFinding?.line ?? null,
            code_snippet: firstFinding?.snippet ?? null,
            recommendation: isFr
              ? 'Conservez exactement l’identifiant SCEN-* du Gherkin dans "scenario_id", le nom du cas de test et [Tags].'
              : 'Preserve the exact SCEN-* identifier from Gherkin inside "scenario_id", test case title, and [Tags].',
            check_executed: true,
          });
          break;
      }
    } else if (check.outcome === 'indeterminate') {
      const firstFinding = check.findings?.[0];
      anomalies.push({
        id: 'ANOM-IND-06',
        severity: 'minor',
        nature: 'warning',
        blocking: false,
        title: isFr
          ? 'Correspondance OpenAPI indéterminée (chemin dynamique)'
          : 'Indeterminate OpenAPI route match (dynamic path)',
        description: check.details,
        origin: 'deterministic_compliance',
        rule_id: ruleId,
        file: 'generated.robot',
        line: firstFinding?.line ?? null,
        code_snippet: firstFinding?.snippet ?? null,
        recommendation: isFr
          ? 'Vérifiez manuellement la correspondance entre la route dynamique générée et la spécification OpenAPI.'
          : 'Manually verify that the dynamically constructed route matches the OpenAPI specification.',
        check_executed: true,
      });
    }
  }

  // 4. Model assumptions requiring human review -> Other (Info / Warning)
  translatorOutput.assumptions.forEach((assumption, idx) => {
    anomalies.push({
      id: `ANOM-ASSUMP-${String(idx + 1).padStart(3, '0')}`,
      severity: 'info_warning',
      nature: 'info',
      blocking: false,
      title: isFr ? 'Hypothèse de traduction à vérifier' : 'Translation assumption to review',
      description: assumption,
      origin: 'translator_assumption',
      rule_id: 'KEREVAL-ASSUMP',
      file: 'translator_output.json',
      line: null,
      code_snippet: null,
      recommendation: isFr
        ? 'Confirmez que cette hypothèse correspond bien à l’environnement d’exécution KEREVAL attendu.'
        : 'Confirm this assumption matches your expected KEREVAL runtime environment.',
      check_executed: true,
    });
  });

  const counts = {
    critical: anomalies.filter((a) => a.severity === 'critical').length,
    major: anomalies.filter((a) => a.severity === 'major').length,
    minor: anomalies.filter((a) => a.severity === 'minor').length,
    info_warning: anomalies.filter((a) => a.severity === 'info_warning').length,
    total: anomalies.length,
  };

  let validationStatus: ValidationAcceptanceStatus;
  let validationAccepted: boolean;

  if (counts.critical > 0) {
    validationStatus = 'rejected';
    validationAccepted = false;
  } else if (
    translatorOutput.status === 'not_translated' ||
    complianceReport.summary.executed_count === 0
  ) {
    validationStatus = 'not_evaluated';
    validationAccepted = false;
  } else {
    validationStatus = 'accepted';
    validationAccepted = true;
  }

  return {
    validation_status: validationStatus,
    validation_accepted: validationAccepted,
    counts,
    anomalies,
  };
}
