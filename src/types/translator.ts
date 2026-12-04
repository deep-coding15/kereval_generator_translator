export type UiLocale = 'fr' | 'en';

export type TranslatorStatus = 'translated' | 'not_translated';

export const KEREVAL_ALLOWED_LIBRARIES = [
  'RequestsLibrary',
  'BuiltIn',
  'Collections',
  'String',
] as const;

export const KEREVAL_SCHEMA_MODULE = 'schema_check.py' as const;

export const KEREVAL_BLOCKED_KEYWORDS = [
  'Evaluate',
  'Import Library',
  'Import Resource',
  'Import Variables',
  'Run Process',
  'Start Process',
] as const;

export interface LocalizedDefect {
  file: string;
  line: number | null;
  rule_id: string;
  message: string;
}

export interface ApiOperation {
  method: string;
  path: string;
  operation_id: string;
}

/**
 * Strict 7-field JSON contract for the KEREVAL Translator output.
 * No additional fields may be added to this structure.
 */
export interface TranslatorOutput {
  scenario_id: string;
  status: TranslatorStatus;
  test_name: string;
  robot_code: string;
  assumptions: string[];
  unsupported_reason: string | null;
  api_operation: ApiOperation | null;
}

export interface TranslatorConstraints {
  baseUrlVar: string;
  strictMode: boolean;
  allowSchemaCheck: boolean;
  customRules: string;
  modelId: string;
}

export interface TechnicalInfo {
  model_used: string;
  generation_status: TranslatorStatus | 'error';
  constraints_applied: Omit<TranslatorConstraints, 'modelId'>;
  communication_error: string | null;
}

/**
 * HTTP envelope returned by POST /api/translate so technical metadata remains
 * cleanly separated from the strict 7-field TranslatorOutput payload.
 */
export interface TranslateApiResponse {
  translator_output: TranslatorOutput;
  technical_info: TechnicalInfo;
}

export interface ParsedOpenApiParameter {
  name: string;
  in: 'path' | 'query' | 'header' | 'cookie';
  required: boolean;
  type: string | null;
}

export interface ParsedOpenApiOperation {
  method: string;
  path: string;
  operationId: string;
  statuses: string[];
  hasExplicitOperationId?: boolean;
  parameters?: ParsedOpenApiParameter[];
  requestBodyRequired?: boolean;
  requestBodyContentTypes?: string[];
  requestBodyRequiredFields?: string[];
  securitySchemes?: string[];
  responseSchemas?: Record<string, boolean>;
}

export interface ParsedOpenApiSpec {
  valid: boolean;
  format: 'yaml' | 'json' | 'empty' | 'invalid';
  version: string | null;
  title: string | null;
  operations: ParsedOpenApiOperation[];
  error: string | null;
  errorLine: number | null;
}

export type CheckExecutionStatus = 'executed' | 'not_executed';
export type CheckOutcome = 'passed' | 'failed' | 'indeterminate' | 'not_run';
export type CheckCoverage = 'full' | 'partial';
export type DiagnosticSeverity = 'error' | 'warning' | 'info';

export type ComplianceCheckId =
  | 'unauthorized_libraries'
  | 'base_url_presence'
  | 'hardcoded_urls'
  | 'http_status_assertion'
  | 'scenario_id_preserved'
  | 'openapi_method_path_match'
  | 'plaintext_secrets';

export interface ComplianceFinding {
  line: number | null;
  snippet: string | null;
  item: string;
}

export interface ComplianceCheckResult {
  id: ComplianceCheckId;
  execution_status: CheckExecutionStatus;
  outcome: CheckOutcome;
  coverage: CheckCoverage;
  severity: DiagnosticSeverity;
  details: string;
  matched_items?: string[];
  findings?: ComplianceFinding[];
}

export interface ComplianceReport {
  executed_at: string;
  imported_libraries: string[];
  used_keywords: string[];
  checks: ComplianceCheckResult[];
  summary: {
    executed_count: number;
    not_executed_count: number;
    partial_coverage_count: number;
    failed_count: number;
  };
}

export type AnomalySeverity = 'critical' | 'major' | 'minor' | 'info_warning';

export type AnomalyNature = 'blocking_error' | 'warning' | 'info';

export type AnomalyOrigin =
  | 'deterministic_compliance'
  | 'openapi_parser'
  | 'translator_status'
  | 'translator_assumption';

export type AnomalySourceFile =
  | 'generated.robot'
  | 'openapi.yaml'
  | 'openapi.json'
  | 'scenario.feature'
  | 'translator_output.json';

export interface DetectedAnomaly {
  id: string;
  severity: AnomalySeverity;
  nature: AnomalyNature;
  blocking: boolean;
  title: string;
  description: string;
  origin: AnomalyOrigin;
  rule_id: string;
  file: AnomalySourceFile;
  line: number | null;
  code_snippet: string | null;
  recommendation: string;
  check_executed: boolean;
}

export type ValidationAcceptanceStatus = 'accepted' | 'rejected' | 'not_evaluated';

export interface AnomalyReport {
  validation_status: ValidationAcceptanceStatus;
  validation_accepted: boolean;
  counts: {
    critical: number;
    major: number;
    minor: number;
    info_warning: number;
    total: number;
  };
  anomalies: DetectedAnomaly[];
}
