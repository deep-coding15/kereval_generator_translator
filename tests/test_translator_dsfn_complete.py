from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import ValidationError

from agents.generator.translator.contracts import (
    KEREVAL_TEST_RUN_ID_HEADER,
    DataAuthContext,
    TranslatorConstraints,
)
from agents.generator.translator.openapi_parser import parse_openapi_spec
from agents.generator.translator.orchestration import serialize_traceability_json
from agents.generator.translator.pipeline import translate_feature_plan, translate_scenario

_FULL_DSFN_OPENAPI = """
openapi: 3.0.3
info:
  title: KEREVAL DSFN Reference API
  version: 2.0.0
components:
  securitySchemes:
    bearerAuth:
      type: http
      scheme: bearer
      bearerFormat: JWT
    apiKeyHeader:
      type: apiKey
      in: header
      name: X-API-Key
    apiKeyQuery:
      type: apiKey
      in: query
      name: api_key
    sessionCookie:
      type: apiKey
      in: cookie
      name: session_id
paths:
  /public/health:
    get:
      operationId: getPublicHealth
      responses:
        "200":
          description: Healthy
          content:
            application/json:
              schema:
                type: object
                properties:
                  status:
                    type: string
  /auth/login:
    post:
      operationId: loginUser
      x-kereval-login: true
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required:
                - username
                - password
              properties:
                username:
                  type: string
                password:
                  type: string
      responses:
        "200":
          description: Authenticated
          content:
            application/json:
              schema:
                type: object
                required:
                  - access_token
                properties:
                  access_token:
                    type: string
  /articles:
    get:
      operationId: listArticles
      security:
        - bearerAuth: []
      parameters:
        - name: status
          in: query
          required: false
          schema:
            type: string
            enum: [draft, published]
      responses:
        "200":
          description: Articles list
          content:
            application/json:
              schema:
                type: array
        "401":
          description: Unauthorized
    post:
      operationId: createArticle
      security:
        - bearerAuth: []
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required:
                - title
                - category
              properties:
                title:
                  type: string
                  minLength: 3
                  maxLength: 80
                  example: "Article initial"
                category:
                  type: string
                  enum: [news, guide]
                summary:
                  type: string
      responses:
        "201":
          description: Created
          content:
            application/json:
              schema:
                type: object
                properties:
                  id:
                    type: string
        "400":
          description: Bad request
  /articles/{articleId}:
    get:
      operationId: getArticle
      security:
        - bearerAuth: []
      parameters:
        - name: articleId
          in: path
          required: true
          schema:
            type: string
            pattern: "^[a-z0-9-]+$"
        - name: page
          in: query
          required: false
          schema:
            type: integer
            minimum: 1
            maximum: 100
      responses:
        "200":
          description: Article details
          content:
            application/json:
              schema:
                type: object
        "404":
          description: Not found
    delete:
      operationId: deleteArticle
      security:
        - bearerAuth: []
      parameters:
        - name: articleId
          in: path
          required: true
          schema:
            type: string
      responses:
        "204":
          description: Deleted
  /partners/orders:
    get:
      operationId: listPartnerOrders
      security:
        - apiKeyHeader: []
      parameters:
        - name: X-Tenant-Id
          in: header
          required: true
          schema:
            type: string
        - name: X-Correlation-Id
          in: header
          required: true
          schema:
            type: string
      responses:
        "200":
          description: Partner orders
  /legacy/query-reports:
    get:
      operationId: listQueryKeyReports
      security:
        - apiKeyQuery: []
      responses:
        "200":
          description: Reports
  /legacy/cookie-profile:
    get:
      operationId: getCookieProfile
      security:
        - sessionCookie: []
      responses:
        "200":
          description: Profile
  /admin/audit:
    get:
      operationId: getAdminAudit
      security:
        - bearerAuth: []
          apiKeyHeader: []
      responses:
        "200":
          description: Admin audit logs
          content:
            application/json:
              schema:
                type: object
"""


def _ok_caller(payload: dict[str, Any]):
    def _call(*, model: str, system_instruction: str, contents: str) -> dict[str, Any]:
        return payload

    return _call


def test_01_public_get_without_auth() -> None:
    res = translate_scenario(
        gherkin="@SCEN-PUB-001 @P1\nScenario: Public health\n  When I GET /public/health\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=False),
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-PUB-001",
                "status": "translated",
                "test_name": "SCEN-PUB-001 Public health",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-PUB-001 Public health\n    [Tags]    SCEN-PUB-001    P1\n"
                    "    ${resp}=    GET    ${baseUrl}/public/health    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/public/health", "operation_id": "getPublicHealth"},
            }
        ),
    )
    assert res.translator_output.status == "translated"
    assert res.compliance_report.summary.failed_count == 0


def test_02_and_12_get_bearer_mode_a_editor_role_and_isolation() -> None:
    ctx = DataAuthContext(
        auth_mode="env_jwt",
        role_mappings={"SCEN-ART-001": "editor"},
    )
    res = translate_scenario(
        gherkin="@SCEN-ART-001 @P1\nScenario: List articles as editor\n  When GET /articles\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-ART-001",
                "status": "translated",
                "test_name": "SCEN-ART-001 List articles as editor",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-ART-001 List articles as editor\n    [Tags]    SCEN-ART-001    P1\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_EDITOR}\n"
                    "    ${resp}=    GET    ${baseUrl}/articles    headers=${hdrs}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/articles", "operation_id": "listArticles"},
            }
        ),
    )
    assert res.translator_output.status == "translated"
    assert "%{JWT_EDITOR}" in res.translator_output.robot_code
    assert res.compliance_report.summary.failed_count == 0

    # Isolation guard (EF-GEN-17): editor scenario referencing %{JWT_ADMIN_PLUS} is rejected
    bad_iso = translate_scenario(
        gherkin="@SCEN-ART-001 @P1\nScenario: List articles as editor\n  When GET /articles\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-ART-001",
                "status": "translated",
                "test_name": "SCEN-ART-001 List articles as editor",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-ART-001 List articles as editor\n    [Tags]    SCEN-ART-001    P1\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_ADMIN_PLUS}\n"
                    "    ${resp}=    GET    ${baseUrl}/articles    headers=${hdrs}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/articles", "operation_id": "listArticles"},
            }
        ),
    )
    assert bad_iso.translator_output.status == "not_translated"
    assert bad_iso.compliance_report.summary.failed_count >= 1


def test_03_and_05_get_api_key_header_and_query_and_multiple_required_headers() -> None:
    ctx = DataAuthContext(
        auth_mode="env_jwt",
        role_mappings={"listPartnerOrders": "editor", "listQueryKeyReports": "editor"},
        scheme_env_vars={"apiKeyHeader:editor": "API_KEY_PARTNER", "apiKeyQuery": "QUERY_KEY_REPORT"},
    )
    res_headers = translate_scenario(
        gherkin="@SCEN-ORD-001 @P1\nScenario: Partner orders with API key and required headers\n  When GET /partners/orders\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-ORD-001",
                "status": "translated",
                "test_name": "SCEN-ORD-001 Partner orders",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-ORD-001 Partner orders\n    [Tags]    SCEN-ORD-001    P1\n"
                    "    ${hdrs}=    Create Dictionary    X-API-Key=%{API_KEY_PARTNER}    X-Tenant-Id=tenant-1    X-Correlation-Id=corr-1\n"
                    "    ${resp}=    GET    ${baseUrl}/partners/orders    headers=${hdrs}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/partners/orders", "operation_id": "listPartnerOrders"},
            }
        ),
    )
    assert res_headers.translator_output.status == "translated"
    assert res_headers.compliance_report.summary.failed_count == 0

    # Missing second required header (X-Correlation-Id) MUST be rejected
    res_missing_hdr = translate_scenario(
        gherkin="@SCEN-ORD-002 @P1\nScenario: Missing required header\n  When GET /partners/orders\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=DataAuthContext(
            auth_mode="env_jwt",
            role_mappings={"SCEN-ORD-002": "editor"},
            scheme_env_vars={"apiKeyHeader:editor": "API_KEY_PARTNER"},
        ),
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-ORD-002",
                "status": "translated",
                "test_name": "SCEN-ORD-002 Missing required header",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-ORD-002 Missing required header\n    [Tags]    SCEN-ORD-002    P1\n"
                    "    ${hdrs}=    Create Dictionary    X-API-Key=%{API_KEY_PARTNER}    X-Tenant-Id=tenant-1\n"
                    "    ${resp}=    GET    ${baseUrl}/partners/orders    headers=${hdrs}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/partners/orders", "operation_id": "listPartnerOrders"},
            }
        ),
    )
    assert res_missing_hdr.translator_output.status == "not_translated"

    # Query API Key
    res_query_key = translate_scenario(
        gherkin="@SCEN-REP-001 @P2\nScenario: Query API key\n  When GET /legacy/query-reports\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-REP-001",
                "status": "translated",
                "test_name": "SCEN-REP-001 Query API key",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-REP-001 Query API key\n    [Tags]    SCEN-REP-001    P2\n"
                    "    ${params}=    Create Dictionary    api_key=%{QUERY_KEY_REPORT}\n"
                    "    ${resp}=    GET    ${baseUrl}/legacy/query-reports    params=${params}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/legacy/query-reports", "operation_id": "listQueryKeyReports"},
            }
        ),
    )
    assert res_query_key.translator_output.status == "translated"


def test_04_get_cookie_auth_declared_in_openapi() -> None:
    ctx = DataAuthContext(
        auth_mode="env_jwt",
        role_mappings={"SCEN-CK-001": "editor"},
        scheme_env_vars={"sessionCookie": "SESSION_COOKIE_EDITOR"},
    )
    res = translate_scenario(
        gherkin="@SCEN-CK-001 @P2\nScenario: Cookie profile\n  When GET /legacy/cookie-profile\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-CK-001",
                "status": "translated",
                "test_name": "SCEN-CK-001 Cookie profile",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-CK-001 Cookie profile\n    [Tags]    SCEN-CK-001    P2\n"
                    "    ${cookies}=    Create Dictionary    session_id=%{SESSION_COOKIE_EDITOR}\n"
                    "    ${resp}=    GET    ${baseUrl}/legacy/cookie-profile    cookies=${cookies}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/legacy/cookie-profile", "operation_id": "getCookieProfile"},
            }
        ),
    )
    assert res.translator_output.status == "translated"
    assert res.compliance_report.summary.failed_count == 0


def test_06_get_with_path_and_query_params_and_schema_constraints_parsed() -> None:
    spec = parse_openapi_spec(_FULL_DSFN_OPENAPI)
    get_art = next(op for op in spec.operations if op.operation_id == "getArticle")
    by_name = {p.name: p for p in get_art.parameters}
    assert by_name["articleId"].constraints is not None
    assert by_name["articleId"].constraints.pattern == "^[a-z0-9-]+$"
    assert by_name["page"].constraints is not None
    assert by_name["page"].constraints.minimum == 1.0
    assert by_name["page"].constraints.maximum == 100.0

    ctx = DataAuthContext(auth_mode="env_jwt", role_mappings={"SCEN-ART-002": "editor"})
    res = translate_scenario(
        gherkin="@SCEN-ART-002 @P1\nScenario: Get single article\n  When GET /articles/art-1?page=2\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-ART-002",
                "status": "translated",
                "test_name": "SCEN-ART-002 Get single article",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-ART-002 Get single article\n    [Tags]    SCEN-ART-002    P1\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_EDITOR}\n"
                    "    ${params}=    Create Dictionary    page=2\n"
                    "    ${resp}=    GET    ${baseUrl}/articles/art-1    headers=${hdrs}    params=${params}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/articles/{articleId}", "operation_id": "getArticle"},
            }
        ),
    )
    assert res.translator_output.status == "translated"


def test_07_08_09_17_post_required_fields_dynamic_unique_and_teardown_delete_with_run_id() -> None:
    ctx = DataAuthContext(
        auth_mode="env_jwt",
        role_mappings={"SCEN-ART-003": "editor"},
        orchestrated_run=True,
        test_run_id="run-2026-001",
    )
    res = translate_scenario(
        gherkin="@SCEN-ART-003 @P1\nScenario: Create unique article with teardown\n  When I POST /articles\n  Then HTTP status is 201\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-ART-003",
                "status": "translated",
                "test_name": "SCEN-ART-003 Create unique article with teardown",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\nLibrary    String\n*** Test Cases ***\n"
                    "SCEN-ART-003 Create unique article with teardown\n    [Tags]    SCEN-ART-003    P1\n"
                    "    ${ts}=    Get Time    epoch\n"
                    "    ${rnd}=    Generate Random String    4    [LETTERS][NUMBERS]\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_EDITOR}\n"
                    "    ${payload}=    Create Dictionary    title=Article-${ts}-${rnd}    category=news\n"
                    "    ${resp}=    POST    ${baseUrl}/articles    headers=${hdrs}    json=${payload}    expected_status=201\n"
                    "    [Teardown]    DELETE    ${baseUrl}/articles/${resp.json()['id']}    headers=${hdrs}    expected_status=204\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "POST", "path": "/articles", "operation_id": "createArticle"},
            }
        ),
    )
    assert res.translator_output.status == "translated"
    # Verify X-Kereval-Test-Run-ID was deterministically injected by Python without LLM needing to provide it
    assert f"{KEREVAL_TEST_RUN_ID_HEADER}=run-2026-001" in res.translator_output.robot_code
    assert res.compliance_report.summary.failed_count == 0


def test_10_and_16_post_negative_single_constraint_and_error_without_schema() -> None:
    ctx = DataAuthContext(auth_mode="env_jwt", role_mappings={"SCEN-ART-004": "editor"})
    # 400 has no response schema (status-only) -> no Teardown required and schema_check.py forbidden
    res_ok = translate_scenario(
        gherkin="@SCEN-ART-004 @P2\nScenario: Invalid short title only\n  When POST /articles with title ab\n  Then status is 400\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True, allow_schema_check=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-ART-004",
                "status": "translated",
                "test_name": "SCEN-ART-004 Invalid short title only",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-ART-004 Invalid short title only\n    [Tags]    SCEN-ART-004    P2\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_EDITOR}\n"
                    "    ${payload}=    Create Dictionary    title=ab    category=news\n"
                    "    ${resp}=    POST    ${baseUrl}/articles    headers=${hdrs}    json=${payload}    expected_status=400\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "POST", "path": "/articles", "operation_id": "createArticle"},
            }
        ),
    )
    assert res_ok.translator_output.status == "translated"

    # Attempting to invent schema_check on status-only 400 must be rejected (EF-GEN-09)
    res_invented_schema = translate_scenario(
        gherkin="@SCEN-ART-004 @P2\nScenario: Invalid short title only\n  When POST /articles with title ab\n  Then status is 400\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True, allow_schema_check=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-ART-004",
                "status": "translated",
                "test_name": "SCEN-ART-004 Invalid short title only",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\nLibrary    schema_check.py\n*** Test Cases ***\n"
                    "SCEN-ART-004 Invalid short title only\n    [Tags]    SCEN-ART-004    P2\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_EDITOR}\n"
                    "    ${payload}=    Create Dictionary    title=ab    category=news\n"
                    "    ${resp}=    POST    ${baseUrl}/articles    headers=${hdrs}    json=${payload}    expected_status=400\n"
                    "    Validate Response Schema    ${resp.json()}\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "POST", "path": "/articles", "operation_id": "createArticle"},
            }
        ),
    )
    assert res_invented_schema.translator_output.status == "not_translated"
    assert "EF-GEN-09" in (res_invented_schema.translator_output.unsupported_reason or "")


def test_11_mode_b_login_endpoint_with_documented_token_extraction() -> None:
    ctx = DataAuthContext(
        auth_mode="login_endpoint",
        role_mappings={"SCEN-AUTH-001": "editor"},
        login_operation_id="loginUser",
        login_credential_env_vars={
            "editor": {"username": "LOGIN_EDITOR_USER", "password": "LOGIN_EDITOR_PASS"}
        },
    )
    res = translate_scenario(
        gherkin="@SCEN-AUTH-001 @P1\nScenario: Login and list articles\n  When I login and GET /articles\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-AUTH-001",
                "status": "translated",
                "test_name": "SCEN-AUTH-001 Login and list articles",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-AUTH-001 Login and list articles\n    [Tags]    SCEN-AUTH-001    P1\n"
                    "    ${login_body}=    Create Dictionary    username=%{LOGIN_EDITOR_USER}    password=%{LOGIN_EDITOR_PASS}\n"
                    "    ${login_resp}=    POST    ${baseUrl}/auth/login    json=${login_body}    expected_status=200\n"
                    "    ${token}=    Set Variable    ${login_resp.json()['access_token']}\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer ${token}\n"
                    "    ${resp}=    GET    ${baseUrl}/articles    headers=${hdrs}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/articles", "operation_id": "listArticles"},
            }
        ),
    )
    assert res.translator_output.status == "translated"
    assert res.compliance_report.summary.failed_count == 0


def test_13_and_14_and_15_admin_plus_multi_security_and_schema_check() -> None:
    ctx = DataAuthContext(
        auth_mode="env_jwt",
        role_mappings={"SCEN-ADM-001": "admin-plus"},
        scheme_env_vars={"apiKeyHeader:admin-plus": "API_KEY_ADMIN_PLUS"},
    )
    res = translate_scenario(
        gherkin="@SCEN-ADM-001 @P1 @admin-plus\nScenario: Admin audit with schema\n  When GET /admin/audit\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True, allow_schema_check=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-ADM-001",
                "status": "translated",
                "test_name": "SCEN-ADM-001 Admin audit with schema",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\nLibrary    schema_check.py\n*** Test Cases ***\n"
                    "SCEN-ADM-001 Admin audit with schema\n    [Tags]    SCEN-ADM-001    P1    admin-plus\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_ADMIN_PLUS}    X-API-Key=%{API_KEY_ADMIN_PLUS}\n"
                    "    ${resp}=    GET    ${baseUrl}/admin/audit    headers=${hdrs}    expected_status=200\n"
                    "    Validate Response Schema    ${resp.json()}\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/admin/audit", "operation_id": "getAdminAudit"},
            }
        ),
    )
    assert res.translator_output.status == "translated"
    assert res.compliance_report.summary.failed_count == 0


def test_18_19_20_reject_undeclared_header_invented_body_field_invented_auth_and_missing_role() -> None:
    ctx = DataAuthContext(auth_mode="env_jwt", role_mappings={"SCEN-REJ-001": "editor"})

    # 18. Undeclared header
    res_hdr = translate_scenario(
        gherkin="@SCEN-REJ-001 @P1\nScenario: Undeclared header\n  When GET /articles\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-REJ-001",
                "status": "translated",
                "test_name": "SCEN-REJ-001 Undeclared header",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-REJ-001 Undeclared header\n    [Tags]    SCEN-REJ-001    P1\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_EDITOR}    X-Invented-Header=boom\n"
                    "    GET    ${baseUrl}/articles    headers=${hdrs}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/articles", "operation_id": "listArticles"},
            }
        ),
    )
    assert res_hdr.translator_output.status == "not_translated"

    # 19. Invented requestBody field
    res_field = translate_scenario(
        gherkin="@SCEN-REJ-001 @P2\nScenario: Invented body field\n  When POST /articles\n  Then status is 400\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-REJ-001",
                "status": "translated",
                "test_name": "SCEN-REJ-001 Invented body field",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-REJ-001 Invented body field\n    [Tags]    SCEN-REJ-001    P2\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_EDITOR}\n"
                    "    ${payload}=    Create Dictionary    title=ValidTitle    category=news    phantom_field=oops\n"
                    "    POST    ${baseUrl}/articles    headers=${hdrs}    json=${payload}    expected_status=400\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "POST", "path": "/articles", "operation_id": "createArticle"},
            }
        ),
    )
    assert res_field.translator_output.status == "not_translated"
    assert "phantom_field" in (res_field.translator_output.unsupported_reason or "")

    # 20a. Invented auth on public endpoint
    res_auth_public = translate_scenario(
        gherkin="@SCEN-REJ-002 @P1\nScenario: Invent auth on public\n  When GET /public/health\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=DataAuthContext(auth_mode="env_jwt", role_mappings={"SCEN-REJ-002": "editor"}),
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-REJ-002",
                "status": "translated",
                "test_name": "SCEN-REJ-002 Invent auth on public",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-REJ-002 Invent auth on public\n    [Tags]    SCEN-REJ-002    P1\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_EDITOR}\n"
                    "    GET    ${baseUrl}/public/health    headers=${hdrs}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/public/health", "operation_id": "getPublicHealth"},
            }
        ),
    )
    assert res_auth_public.translator_output.status == "not_translated"

    # 20b. Protected endpoint with missing DataAuthContext role mapping -> MUST NOT default to JWT_EDITOR
    res_missing_role = translate_scenario(
        gherkin="@SCEN-REJ-003 @P1\nScenario: Missing role mapping\n  When GET /articles\n  Then status is 200\n",
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True),
        data_auth_context=DataAuthContext(auth_mode="env_jwt", role_mappings={}),
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-REJ-003",
                "status": "translated",
                "test_name": "SCEN-REJ-003 Missing role mapping",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                    "SCEN-REJ-003 Missing role mapping\n    [Tags]    SCEN-REJ-003    P1\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_EDITOR}\n"
                    "    GET    ${baseUrl}/articles    headers=${hdrs}    expected_status=200\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/articles", "operation_id": "listArticles"},
            }
        ),
    )
    assert res_missing_role.translator_output.status == "not_translated"
    assert "ERR-GEN-ROLE-MISSING" in (res_missing_role.translator_output.unsupported_reason or "") or "JWT_EDITOR" in (
        res_missing_role.translator_output.unsupported_reason or ""
    )

    # Literal secret inside DataAuthContext env_vars MUST raise ValidationError
    with pytest.raises(ValidationError):
        DataAuthContext(auth_mode="env_jwt", role_env_vars={"editor": "Bearer eyJ123456789"})


def test_ef_gen_01_to_04_and_23_orchestration_batches_traceability_and_run_id() -> None:
    # Build 12 scenarios on /public/health -> should split into 2 batches (10 + 2)
    scenario_blocks = []
    for i in range(1, 13):
        scenario_blocks.append(
            f"@SCEN-PUB-{i:03d} @P1\n"
            f"Scenario: Health check {i}\n"
            f"  When I GET /public/health\n"
            f"  Then status is 200\n"
        )
    plan_feature = "Feature: Public & Articles Suite\n\n" + "\n".join(scenario_blocks)
    model_json = {
        "model_version": "1.0",
        "api_title": "KEREVAL DSFN Reference API",
        "base_url_var": "${baseUrl}",
        "resources": ["public"],
        "operations": [
            {
                "operation_id": "getPublicHealth",
                "method": "GET",
                "path": "/public/health",
                "resource": "public",
                "auth_required": False,
            }
        ],
        "roles": ["editor", "admin-plus"],
    }

    # Orchestrated run WITHOUT test_run_id MUST reject each scenario deterministically (EF-GEN-23)
    bad_run = translate_feature_plan(
        plan_feature=plan_feature,
        model_json=model_json,
        openapi=_FULL_DSFN_OPENAPI,
        data_auth_context=DataAuthContext(orchestrated_run=True, test_run_id=None),
        call_model=lambda **kwargs: pytest.fail("Model should not be called when test_run_id is missing"),
    )
    assert bad_run.plan_valid is True
    assert bad_run.model_valid is True
    assert len(bad_run.batches) == 2
    assert len(bad_run.batches[0].scenarios) == 10
    assert len(bad_run.batches[1].scenarios) == 2
    assert bad_run.traceability.total_scenarios == 12
    assert bad_run.traceability.not_translated_count == 12

    # Valid orchestrated run WITH test_run_id translates all 12 and emits traceability.json 1-to-1
    def _batch_caller(*, model: str, system_instruction: str, contents: str) -> dict[str, Any]:
        # Extract Detected Scenario ID from contents
        for line in contents.splitlines():
            if line.startswith("Detected Scenario ID:"):
                sid = line.split(":", 1)[1].strip()
                return {
                    "scenario_id": sid,
                    "status": "translated",
                    "test_name": f"{sid} Health",
                    "robot_code": (
                        "*** Settings ***\nLibrary    RequestsLibrary\n*** Test Cases ***\n"
                        f"{sid} Health\n    [Tags]    {sid}    P1\n"
                        "    ${resp}=    GET    ${baseUrl}/public/health    expected_status=200\n"
                    ),
                    "assumptions": [],
                    "unsupported_reason": None,
                    "api_operation": {"method": "GET", "path": "/public/health", "operation_id": "getPublicHealth"},
                }
        raise AssertionError("Scenario ID missing from contents")

    good_run = translate_feature_plan(
        plan_feature=plan_feature,
        model_json=model_json,
        openapi=_FULL_DSFN_OPENAPI,
        data_auth_context=DataAuthContext(orchestrated_run=True, test_run_id="run-orch-42"),
        call_model=_batch_caller,
    )
    assert good_run.traceability.total_scenarios == 12
    assert good_run.traceability.translated_count == 12
    assert good_run.traceability.batches_count == 2
    serialized = json.loads(serialize_traceability_json(good_run.traceability))
    assert serialized["test_run_id"] == "run-orch-42"
    assert len(serialized["entries"]) == 12
    assert all(
        f"{KEREVAL_TEST_RUN_ID_HEADER}=run-orch-42" in r.translator_output.robot_code
        for r in good_run.results
    )


def test_ef_gen_23_data_driven_scenario_outline_when_enabled() -> None:
    outline = """
@SCEN-ART-010 @P2
Scenario Outline: Filter articles by status
  When I GET /articles?status=<status>
  Then the HTTP status is <code>

  Examples:
    | status    | code |
    | draft     | 200  |
    | published | 200  |
"""
    ctx = DataAuthContext(auth_mode="env_jwt", role_mappings={"SCEN-ART-010": "editor"})
    res = translate_scenario(
        gherkin=outline,
        openapi=_FULL_DSFN_OPENAPI,
        constraints=TranslatorConstraints(allow_auth=True, allow_data_driven=True),
        data_auth_context=ctx,
        call_model=_ok_caller(
            {
                "scenario_id": "SCEN-ART-010",
                "status": "translated",
                "test_name": "SCEN-ART-010 Filter articles by status",
                "robot_code": (
                    "*** Settings ***\nLibrary    RequestsLibrary\nTest Template    Filter Articles Template\n\n"
                    "*** Test Cases ***\n"
                    "SCEN-ART-010 Draft\n    [Tags]    SCEN-ART-010    P2\n    draft    200\n"
                    "SCEN-ART-010 Published\n    [Tags]    SCEN-ART-010    P2\n    published    200\n\n"
                    "*** Keywords ***\n"
                    "Filter Articles Template\n    [Arguments]    ${status}    ${code}\n"
                    "    ${hdrs}=    Create Dictionary    Authorization=Bearer %{JWT_EDITOR}\n"
                    "    ${params}=    Create Dictionary    status=${status}\n"
                    "    GET    ${baseUrl}/articles    headers=${hdrs}    params=${params}    expected_status=${code}\n"
                ),
                "assumptions": [],
                "unsupported_reason": None,
                "api_operation": {"method": "GET", "path": "/articles", "operation_id": "listArticles"},
            }
        ),
    )
    assert res.translator_output.status == "translated"
    assert res.compliance_report.summary.failed_count == 0
