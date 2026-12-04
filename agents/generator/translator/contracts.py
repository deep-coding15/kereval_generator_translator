from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

KEREVAL_ALLOWED_LIBRARIES: tuple[str, ...] = (
    "RequestsLibrary",
    "BuiltIn",
    "Collections",
    "String",
)
KEREVAL_SCHEMA_MODULE: str = "schema_check.py"
KEREVAL_BLOCKED_KEYWORDS: tuple[str, ...] = (
    "Evaluate",
    "Import Library",
    "Import Resource",
    "Import Variables",
    "Run Process",
    "Start Process",
    "Call Method",
    "Run",
    "Run And Return Rc",
    "Run And Return Rc And Output",
)
KEREVAL_TEST_RUN_ID_HEADER: str = "X-Kereval-Test-Run-ID"
KEREVAL_SUPPORTED_ROLES: tuple[str, ...] = ("editor", "admin-plus")
KEREVAL_MAX_BATCH_SIZE: int = 10
KEREVAL_DEFAULT_ROLE_ENV_VARS: dict[str, str] = {
    "editor": "JWT_EDITOR",
    "admin-plus": "JWT_ADMIN_PLUS",
}

_ENV_VAR_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")

TranslatorStatus = Literal["translated", "not_translated"]
HttpMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
ParameterLocation = Literal["path", "query", "header", "cookie"]
OpenApiSpecFormat = Literal["yaml", "json", "empty", "invalid"]
AuthMode = Literal["none", "env_jwt", "login_endpoint"]

ComplianceCheckId = Literal[
    "unauthorized_libraries",
    "base_url_presence",
    "hardcoded_urls",
    "http_status_assertion",
    "scenario_id_preserved",
    "openapi_method_path_match",
    "plaintext_secrets",
]
CheckExecutionStatus = Literal["executed", "not_executed"]
CheckOutcome = Literal["passed", "failed", "indeterminate", "not_run"]
CheckCoverage = Literal["full", "partial"]
DiagnosticSeverity = Literal["error", "warning", "info"]

AnomalySeverity = Literal["critical", "major", "minor", "info_warning"]
AnomalyNature = Literal["blocking_error", "warning", "info"]
AnomalyOrigin = Literal[
    "deterministic_compliance",
    "openapi_parser",
    "translator_status",
    "translator_assumption",
]
AnomalySourceFile = Literal[
    "generated.robot",
    "openapi.yaml",
    "openapi.json",
    "scenario.feature",
    "translator_output.json",
]
ValidationAcceptanceStatus = Literal["accepted", "rejected", "not_evaluated"]


class LocalizedDefect(BaseModel):
    """Localized defect metadata used for targeted repair (EF-GEN-22)."""

    model_config = ConfigDict(extra="forbid")

    file: str
    line: int | None = None
    rule_id: str
    message: str


class ApiOperation(BaseModel):
    """Matched HTTP operation from the OpenAPI specification."""

    model_config = ConfigDict(extra="forbid")

    method: str
    path: str
    operation_id: str

    @field_validator("method")
    @classmethod
    def _normalize_method(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("api_operation.method must not be empty.")
        return cleaned

    @field_validator("path")
    @classmethod
    def _normalize_path(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("api_operation.path must not be empty.")
        return cleaned

    @field_validator("operation_id")
    @classmethod
    def _strip_operation_id(cls, value: str) -> str:
        return value.strip()


class TranslatorOutput(BaseModel):
    """Strict 7-field JSON contract for the KEREVAL Translator output.

    Distinct from GeneratorOutput: contains no technical metadata or extra fields.
    """

    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    status: TranslatorStatus
    test_name: str
    robot_code: str
    assumptions: list[str] = Field(default_factory=list)
    unsupported_reason: str | None = None
    api_operation: ApiOperation | None = None

    @field_validator("scenario_id")
    @classmethod
    def _validate_scenario_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("scenario_id must not be empty.")
        return cleaned

    @field_validator("assumptions")
    @classmethod
    def _clean_assumptions(cls, items: list[str]) -> list[str]:
        return [item.strip() for item in items if isinstance(item, str) and item.strip()]

    @model_validator(mode="after")
    def _enforce_status_invariants(self) -> TranslatorOutput:
        if self.status == "not_translated":
            if self.robot_code != "":
                raise ValueError('robot_code must be empty ("") when status is "not_translated".')
            if not self.unsupported_reason or not self.unsupported_reason.strip():
                raise ValueError(
                    'unsupported_reason must be a non-empty string when status is "not_translated".'
                )
            self.unsupported_reason = self.unsupported_reason.strip()
        else:
            if not self.robot_code.strip():
                raise ValueError('robot_code must be non-empty when status is "translated".')
            if self.unsupported_reason is not None:
                raise ValueError('unsupported_reason must be None when status is "translated".')
        return self


class TranslatorConstraints(BaseModel):
    """Execution and compliance constraints applied to the Translator."""

    model_config = ConfigDict(extra="forbid")

    base_url_var: str = "${baseUrl}"
    strict_mode: bool = True
    allow_schema_check: bool = False
    custom_rules: str = ""
    model_id: str = ""
    allow_auth: bool = False
    strict_scen_id_format: bool = True
    allow_data_driven: bool = False
    enforce_test_run_id: bool = False


class JsonSchemaConstraints(BaseModel):
    """Deterministic JSON Schema constraints extracted from OpenAPI."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_type: str | None = None
    schema_format: str | None = Field(default=None, alias="format")
    enum_values: list[Any] = Field(default_factory=list)
    minimum: float | None = None
    maximum: float | None = None
    exclusive_minimum: float | None = None
    exclusive_maximum: float | None = None
    min_length: int | None = None
    max_length: int | None = None
    pattern: str | None = None
    example: Any = None
    default: Any = None
    items_type: str | None = None


class OpenApiBodyField(BaseModel):
    """Schema metadata for a single OpenAPI requestBody JSON property."""

    model_config = ConfigDict(extra="forbid")

    name: str
    required: bool = False
    constraints: JsonSchemaConstraints = Field(default_factory=JsonSchemaConstraints)
    nested_fields: list[str] = Field(default_factory=list)


class OpenApiSecuritySchemeDef(BaseModel):
    """Normalized securityScheme entry from components.securitySchemes."""

    model_config = ConfigDict(extra="forbid")

    name: str
    scheme_type: str
    http_scheme: str | None = None
    param_in: str | None = None
    param_name: str | None = None
    bearer_format: str | None = None


class OpenApiLoginContract(BaseModel):
    """Documented login operation metadata extracted deterministically from OpenAPI (Mode B)."""

    model_config = ConfigDict(extra="forbid")

    operation_id: str
    method: HttpMethod
    path: str
    content_type: str = "application/json"
    required_fields: list[str] = Field(default_factory=list)
    all_fields: list[str] = Field(default_factory=list)
    token_field_path: str | None = None
    candidate_token_fields: list[str] = Field(default_factory=list)
    expected_status: str = "200"


class ParsedOpenApiParameter(BaseModel):
    """Normalized parameter extracted from an OpenAPI path or operation."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    name: str
    location: ParameterLocation = Field(alias="in")
    required: bool = False
    schema_type: str | None = Field(default=None, alias="type")
    constraints: JsonSchemaConstraints | None = None
    example: Any = None


class ParsedOpenApiOperation(BaseModel):
    """Normalized HTTP operation extracted from an OpenAPI 3.x specification."""

    model_config = ConfigDict(extra="forbid")

    method: HttpMethod
    path: str
    operation_id: str
    has_explicit_operation_id: bool = False
    resource_name: str = ""
    statuses: list[str] = Field(default_factory=list)
    parameters: list[ParsedOpenApiParameter] = Field(default_factory=list)
    request_body_required: bool = False
    request_body_content_types: list[str] = Field(default_factory=list)
    request_body_required_fields: list[str] = Field(default_factory=list)
    request_body_fields: list[OpenApiBodyField] = Field(default_factory=list)
    request_body_all_fields: list[str] = Field(default_factory=list)
    request_body_example: dict[str, Any] | None = None
    security_schemes: list[str] = Field(default_factory=list)
    security_requirements: list[list[str]] = Field(default_factory=list)
    has_explicit_empty_security: bool = False
    response_schemas: dict[str, bool] = Field(default_factory=dict)
    response_schema_fields: dict[str, list[str]] = Field(default_factory=dict)
    declared_role: str | None = None


class ParsedOpenApiSpec(BaseModel):
    """Result of parsing and validating an OpenAPI 3.x YAML or JSON document."""

    model_config = ConfigDict(extra="forbid")

    valid: bool
    format: OpenApiSpecFormat
    version: str | None = None
    title: str | None = None
    operations: list[ParsedOpenApiOperation] = Field(default_factory=list)
    security_schemes_catalog: dict[str, OpenApiSecuritySchemeDef] = Field(default_factory=dict)
    global_security_requirements: list[list[str]] = Field(default_factory=list)
    login_contracts: list[OpenApiLoginContract] = Field(default_factory=list)
    global_headers: list[ParsedOpenApiParameter] = Field(default_factory=list)
    error: str | None = None
    error_line: int | None = None


class DataAuthContext(BaseModel):
    """Authoritative Data & Authentication context supplied by KEREVAL Data/Auth & Orchestrator.

    All secret references MUST be environment variable names (e.g. JWT_EDITOR), never raw values.
    """

    model_config = ConfigDict(extra="forbid")

    auth_mode: AuthMode = "none"
    role_mappings: dict[str, str] = Field(default_factory=dict)
    role_env_vars: dict[str, str] = Field(default_factory=lambda: dict(KEREVAL_DEFAULT_ROLE_ENV_VARS))
    scheme_env_vars: dict[str, str] = Field(default_factory=dict)
    login_operation_id: str | None = None
    login_token_field: str | None = None
    login_credential_env_vars: dict[str, dict[str, str]] = Field(default_factory=dict)
    orchestrated_run: bool = False
    test_run_id: str | None = None
    test_run_id_var: str = "${KEREVAL_TEST_RUN_ID}"
    inject_test_run_id: bool | None = None
    enable_unique_data_suffix: bool = True

    @field_validator("role_mappings")
    @classmethod
    def _validate_role_mappings(cls, mappings: dict[str, str]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for key, role in mappings.items():
            k = key.strip()
            r = role.strip().lower()
            if not k or not r:
                raise ValueError("role_mappings keys and values must be non-empty.")
            if r not in KEREVAL_SUPPORTED_ROLES:
                raise ValueError(
                    f'Unsupported role "{r}" in DataAuthContext.role_mappings; '
                    f"expected one of {KEREVAL_SUPPORTED_ROLES}."
                )
            cleaned[k] = r
        return cleaned

    @field_validator("role_env_vars")
    @classmethod
    def _validate_role_env_vars(cls, env_map: dict[str, str]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for role, var_name in env_map.items():
            r = role.strip().lower()
            v = var_name.strip()
            if not _ENV_VAR_NAME_RE.match(v):
                raise ValueError(
                    f'role_env_vars["{role}"] must be an environment variable name (e.g. JWT_EDITOR), never a literal secret.'
                )
            cleaned[r] = v
        return cleaned

    @field_validator("scheme_env_vars")
    @classmethod
    def _validate_scheme_env_vars(cls, env_map: dict[str, str]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for key, var_name in env_map.items():
            v = var_name.strip()
            if not _ENV_VAR_NAME_RE.match(v):
                raise ValueError(
                    f'scheme_env_vars["{key}"] must be an environment variable name, never a literal secret.'
                )
            cleaned[key.strip()] = v
        return cleaned

    @field_validator("login_credential_env_vars")
    @classmethod
    def _validate_login_credential_env_vars(
        cls, creds_by_role: dict[str, dict[str, str]]
    ) -> dict[str, dict[str, str]]:
        cleaned: dict[str, dict[str, str]] = {}
        for role, field_map in creds_by_role.items():
            r = role.strip().lower()
            inner: dict[str, str] = {}
            for field_name, var_name in field_map.items():
                v = var_name.strip()
                if not _ENV_VAR_NAME_RE.match(v):
                    raise ValueError(
                        f'login_credential_env_vars["{role}"]["{field_name}"] must be an environment variable name, never a literal credential.'
                    )
                inner[field_name.strip()] = v
            cleaned[r] = inner
        return cleaned

    @field_validator("test_run_id")
    @classmethod
    def _clean_test_run_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ResolvedAuthDirective(BaseModel):
    """Deterministic auth, role, and X-Kereval-Test-Run-ID directive for a single scenario."""

    model_config = ConfigDict(extra="forbid")

    requires_auth: bool = False
    auth_mode: AuthMode = "none"
    resolved_role: str | None = None
    selected_scheme_names: list[str] = Field(default_factory=list)
    required_env_vars: list[str] = Field(default_factory=list)
    expected_auth_headers: list[str] = Field(default_factory=list)
    expected_auth_query_params: list[str] = Field(default_factory=list)
    expected_auth_cookies: list[str] = Field(default_factory=list)
    login_contract: OpenApiLoginContract | None = None
    login_env_vars: dict[str, str] = Field(default_factory=dict)
    test_run_id_required: bool = False
    test_run_id_value: str | None = None
    test_run_id_var: str = "${KEREVAL_TEST_RUN_ID}"
    error: str | None = None
    error_code: str | None = None


class AnalyzedGherkin(BaseModel):
    """Structured pre-analysis of a single Gherkin scenario input."""

    model_config = ConfigDict(extra="forbid")

    scenario_count: int
    scenario_title: str
    scenario_id: str
    has_explicit_scen_id: bool
    invalid_scen_id_format: bool = False
    tags: list[str] = Field(default_factory=list)
    priority_tags: list[str] = Field(default_factory=list)
    role_tags: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    is_scenario_outline: bool = False
    has_examples_table: bool = False
    examples_rows: list[dict[str, str]] = Field(default_factory=list)
    is_negative_scenario: bool = False


class PlanScenarioItem(BaseModel):
    """Single parsed scenario inside plan.feature (EF-GEN-01 / EF-GEN-04)."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    title: str
    tags: list[str] = Field(default_factory=list)
    priority_tags: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    raw_gherkin: str
    start_line: int
    is_scenario_outline: bool = False
    has_explicit_scen_id: bool = False
    invalid_scen_id_format: bool = False
    resource_hint: str = ""
    error: str | None = None


class ValidatedFeaturePlan(BaseModel):
    """Validation result for plan.feature."""

    model_config = ConfigDict(extra="forbid")

    valid: bool
    feature_title: str = ""
    scenarios: list[PlanScenarioItem] = Field(default_factory=list)
    errors: list[LocalizedDefect] = Field(default_factory=list)


class ModelOperationEntry(BaseModel):
    """Operation metadata entry declared in model.json (EF-GEN-01)."""

    model_config = ConfigDict(extra="forbid")

    operation_id: str
    method: HttpMethod
    path: str
    resource: str
    auth_required: bool = False
    role: str | None = None


class KerevalModelDocument(BaseModel):
    """Schema contract for model.json input validation (EF-GEN-01)."""

    model_config = ConfigDict(extra="forbid")

    model_version: str
    api_title: str
    base_url_var: str = "${baseUrl}"
    resources: list[str] = Field(default_factory=list)
    operations: list[ModelOperationEntry] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)

    @field_validator("operations")
    @classmethod
    def _require_non_empty_operations(
        cls, items: list[ModelOperationEntry]
    ) -> list[ModelOperationEntry]:
        if not items:
            raise ValueError("model.json must declare at least one operation.")
        return items


class ScenarioBatch(BaseModel):
    """Resource-grouped batch of up to 10 scenarios (EF-GEN-04)."""

    model_config = ConfigDict(extra="forbid")

    batch_id: str
    resource: str
    scenarios: list[PlanScenarioItem] = Field(default_factory=list)

    @field_validator("scenarios")
    @classmethod
    def _enforce_max_batch_size(cls, items: list[PlanScenarioItem]) -> list[PlanScenarioItem]:
        if len(items) > KEREVAL_MAX_BATCH_SIZE:
            raise ValueError(
                f"Batch exceeds maximum allowed size of {KEREVAL_MAX_BATCH_SIZE} scenarios (EF-GEN-04)."
            )
        return items


class TraceabilityEntry(BaseModel):
    """1-to-1 traceability mapping between Gherkin scenario and Robot test case (EF-GEN-03)."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    test_name: str
    batch_id: str
    resource: str
    status: TranslatorStatus
    robot_test_case: str | None = None
    api_operation: ApiOperation | None = None
    role: str | None = None
    auth_mode: AuthMode = "none"
    test_run_id: str | None = None
    validation_accepted: bool = False
    unsupported_reason: str | None = None
    defects: list[LocalizedDefect] = Field(default_factory=list)


class TraceabilityReport(BaseModel):
    """Serialized traceability.json output model (EF-GEN-03)."""

    model_config = ConfigDict(extra="forbid")

    generated_at: str
    feature_title: str
    total_scenarios: int
    translated_count: int
    not_translated_count: int
    batches_count: int
    test_run_id: str | None = None
    entries: list[TraceabilityEntry] = Field(default_factory=list)


class ComplianceFinding(BaseModel):
    """Single localized finding produced by a deterministic KEREVAL check."""

    model_config = ConfigDict(extra="forbid")

    line: int | None = None
    snippet: str | None = None
    item: str


class ComplianceCheckResult(BaseModel):
    """Result of one deterministic KEREVAL compliance check."""

    model_config = ConfigDict(extra="forbid")

    id: ComplianceCheckId
    execution_status: CheckExecutionStatus
    outcome: CheckOutcome
    coverage: CheckCoverage
    severity: DiagnosticSeverity
    details: str
    matched_items: list[str] = Field(default_factory=list)
    findings: list[ComplianceFinding] = Field(default_factory=list)


class ComplianceSummary(BaseModel):
    """Aggregated counts of executed/failed deterministic checks."""

    model_config = ConfigDict(extra="forbid")

    executed_count: int
    not_executed_count: int
    partial_coverage_count: int
    failed_count: int


class ComplianceReport(BaseModel):
    """Complete deterministic compliance report for generated Robot code."""

    model_config = ConfigDict(extra="forbid")

    executed_at: str
    imported_libraries: list[str] = Field(default_factory=list)
    used_keywords: list[str] = Field(default_factory=list)
    checks: list[ComplianceCheckResult] = Field(default_factory=list)
    summary: ComplianceSummary


class DetectedAnomaly(BaseModel):
    """Structured anomaly derived from deterministic checks or Translator status."""

    model_config = ConfigDict(extra="forbid")

    id: str
    severity: AnomalySeverity
    nature: AnomalyNature
    blocking: bool
    title: str
    description: str
    origin: AnomalyOrigin
    rule_id: str
    file: AnomalySourceFile
    line: int | None = None
    code_snippet: str | None = None
    recommendation: str
    check_executed: bool


class AnomalyCounts(BaseModel):
    """Severity counts for detected anomalies."""

    model_config = ConfigDict(extra="forbid")

    critical: int
    major: int
    minor: int
    info_warning: int
    total: int


class AnomalyReport(BaseModel):
    """Full anomaly summary produced from real deterministic checks."""

    model_config = ConfigDict(extra="forbid")

    validation_status: ValidationAcceptanceStatus
    validation_accepted: bool
    counts: AnomalyCounts
    anomalies: list[DetectedAnomaly] = Field(default_factory=list)


class TranslatorTechnicalInfo(BaseModel):
    """Non-contract execution metadata returned alongside TranslatorOutput."""

    model_config = ConfigDict(extra="forbid")

    model_used: str
    generation_status: Literal["translated", "not_translated", "error"]
    constraints_applied: TranslatorConstraints
    communication_error: str | None = None


class TranslatorExecutionResult(BaseModel):
    """Complete Python result returned by the Translator pipeline to Generator/Orchestrator."""

    model_config = ConfigDict(extra="forbid")

    translator_output: TranslatorOutput
    technical_info: TranslatorTechnicalInfo
    compliance_report: ComplianceReport
    anomaly_report: AnomalyReport


class BatchTranslationResult(BaseModel):
    """Complete orchestrated run output across plan.feature + model.json + batches."""

    model_config = ConfigDict(extra="forbid")

    plan_valid: bool
    model_valid: bool
    validation_errors: list[LocalizedDefect] = Field(default_factory=list)
    batches: list[ScenarioBatch] = Field(default_factory=list)
    results: list[TranslatorExecutionResult] = Field(default_factory=list)
    traceability: TraceabilityReport
