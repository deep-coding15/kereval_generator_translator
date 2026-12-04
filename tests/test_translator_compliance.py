from __future__ import annotations

from agents.generator.translator.anomalies import build_kereval_anomaly_report
from agents.generator.translator.compliance import (
    run_kereval_compliance_checks,
    validate_teardown_for_resource_creation,
)
from agents.generator.translator.contracts import (
    ApiOperation,
    ParsedOpenApiOperation,
    ParsedOpenApiParameter,
    ParsedOpenApiSpec,
    TranslatorConstraints,
    TranslatorOutput,
)
from agents.generator.translator.post_validation import (
    detect_partial_translation_markers,
    validate_schema_check_usage,
)


def _sample_spec(*, with_security: bool = False) -> ParsedOpenApiSpec:
    return ParsedOpenApiSpec(
        valid=True,
        format="yaml",
        version="3.0.3",
        title="Items API",
        operations=[
            ParsedOpenApiOperation(
                method="GET",
                path="/items/{itemId}",
                operation_id="getItem",
                has_explicit_operation_id=True,
                statuses=["200", "404"],
                parameters=[
                    ParsedOpenApiParameter(name="itemId", location="path", required=True, schema_type="string"),
                    ParsedOpenApiParameter(name="X-Correlation-Id", location="header", required=False, schema_type="string"),
                ],
                response_schemas={"200": True, "404": False},
                security_schemes=["bearerAuth (http:bearer)"] if with_security else [],
            ),
            ParsedOpenApiOperation(
                method="POST",
                path="/items",
                operation_id="createItem",
                has_explicit_operation_id=True,
                statuses=["201", "400"],
                request_body_required=True,
                request_body_content_types=["application/json"],
                request_body_required_fields=["name"],
                response_schemas={"201": True, "400": False},
            ),
            ParsedOpenApiOperation(
                method="DELETE",
                path="/items/{itemId}",
                operation_id="deleteItem",
                has_explicit_operation_id=True,
                statuses=["204"],
                parameters=[
                    ParsedOpenApiParameter(name="itemId", location="path", required=True, schema_type="string"),
                ],
                response_schemas={"204": False},
            ),
        ],
    )


def test_all_seven_compliance_checks_pass_on_clean_robot_code() -> None:
    gherkin = """
@SCEN-ITEM-001 @P1
Scenario: Retrieve item with declared correlation header
  Given item 42 exists
  When I send GET /items/42 with X-Correlation-Id
  Then the HTTP status is 200
"""
    robot_code = """*** Settings ***
Library    RequestsLibrary

*** Test Cases ***
SCEN-ITEM-001 Retrieve item with declared correlation header
    [Tags]    SCEN-ITEM-001    P1
    ${hdrs}=    Create Dictionary    X-Correlation-Id=req-123
    Create Session    api    ${baseUrl}
    ${resp}=    GET On Session    api    /items/42    headers=${hdrs}    expected_status=200
"""
    output = TranslatorOutput(
        scenario_id="SCEN-ITEM-001",
        status="translated",
        test_name="SCEN-ITEM-001 Retrieve item with declared correlation header",
        robot_code=robot_code,
        assumptions=[],
        unsupported_reason=None,
        api_operation=ApiOperation(method="GET", path="/items/{itemId}", operation_id="getItem"),
    )
    constraints = TranslatorConstraints()
    report = run_kereval_compliance_checks(
        gherkin=gherkin,
        parsed_openapi=_sample_spec(),
        translator_output=output,
        constraints=constraints,
    )
    assert report.summary.executed_count == 7
    assert report.summary.failed_count == 0
    assert all(c.outcome == "passed" for c in report.checks)

    anomalies = build_kereval_anomaly_report(
        gherkin=gherkin,
        openapi="openapi: 3.0.3",
        parsed_openapi=_sample_spec(),
        translator_output=output,
        compliance_report=report,
        constraints=constraints,
    )
    assert anomalies.validation_accepted is True
    assert anomalies.validation_status == "accepted"
    assert anomalies.counts.critical == 0


def test_unauthorized_resource_variables_and_blocked_keywords_fail_check_1() -> None:
    gherkin = "@SCEN-ITEM-002 @P2\nScenario: Get item\n  When GET /items/42\n  Then status is 200\n"
    robot_code = """*** Settings ***
Library    RequestsLibrary
Resource    helpers.resource
Variables    secrets.py

*** Test Cases ***
SCEN-ITEM-002 Get item
    [Tags]    SCEN-ITEM-002    P2
    ${tmp}=    Evaluate    1 + 1
    ${resp}=    GET    ${baseUrl}/items/42    expected_status=200
"""
    output = TranslatorOutput(
        scenario_id="SCEN-ITEM-002",
        status="translated",
        test_name="SCEN-ITEM-002 Get item",
        robot_code=robot_code,
        assumptions=[],
        unsupported_reason=None,
        api_operation=ApiOperation(method="GET", path="/items/{itemId}", operation_id="getItem"),
    )
    report = run_kereval_compliance_checks(
        gherkin=gherkin,
        parsed_openapi=_sample_spec(),
        translator_output=output,
        constraints=TranslatorConstraints(),
    )
    lib_check = next(c for c in report.checks if c.id == "unauthorized_libraries")
    assert lib_check.outcome == "failed"
    assert "Resource helpers.resource" in lib_check.matched_items
    assert "Variables secrets.py" in lib_check.matched_items

    # Even without Resource/Variables, blocked keywords nested in Run Keyword If must fail
    nested_kw_code = """*** Settings ***
Library    RequestsLibrary

*** Test Cases ***
SCEN-ITEM-002 Get item
    [Tags]    SCEN-ITEM-002    P2
    Run Keyword If    ${True}    Call Method    ${obj}    hack
    ${resp}=    GET    ${baseUrl}/items/42    expected_status=200
"""
    nested_report = run_kereval_compliance_checks(
        gherkin=gherkin,
        parsed_openapi=_sample_spec(),
        translator_output=output.model_copy(update={"robot_code": nested_kw_code}),
        constraints=TranslatorConstraints(),
    )
    nested_lib_check = next(c for c in nested_report.checks if c.id == "unauthorized_libraries")
    assert nested_lib_check.outcome == "failed"
    assert "Call Method" in nested_lib_check.matched_items


def test_hardcoded_urls_detects_ipv4_ipv6_localhost_and_bare_domains() -> None:
    gherkin = "@SCEN-ITEM-003 @P1\nScenario: Get item\n  When GET /items/42\n  Then status is 200\n"
    for bad_host in (
        "https://api.example.com/items/42",
        "http://192.168.1.10:8080/items/42",
        "http://[2001:db8::1]/items/42",
        "localhost:8000/items/42",
        "api.example.org/items/42",
    ):
        robot_code = f"""*** Settings ***
Library    RequestsLibrary

*** Test Cases ***
SCEN-ITEM-003 Get item
    [Tags]    SCEN-ITEM-003    P1
    ${{resp}}=    GET    {bad_host}    expected_status=200
"""
        output = TranslatorOutput(
            scenario_id="SCEN-ITEM-003",
            status="translated",
            test_name="SCEN-ITEM-003 Get item",
            robot_code=robot_code,
            assumptions=[],
            unsupported_reason=None,
            api_operation=ApiOperation(method="GET", path="/items/{itemId}", operation_id="getItem"),
        )
        report = run_kereval_compliance_checks(
            gherkin=gherkin,
            parsed_openapi=_sample_spec(),
            translator_output=output,
            constraints=TranslatorConstraints(),
        )
        url_check = next(c for c in report.checks if c.id == "hardcoded_urls")
        assert url_check.outcome == "failed", f"Expected hardcoded_urls failure for {bad_host}"


def test_undeclared_headers_and_phase1_auth_headers_are_rejected() -> None:
    gherkin = "@SCEN-ITEM-004 @P1\nScenario: Get item\n  When GET /items/42\n  Then status is 200\n"
    for bad_header in ("X-Invented-Header=abc", "Authorization=Bearer %{JWT_USER}"):
        robot_code = f"""*** Settings ***
Library    RequestsLibrary

*** Test Cases ***
SCEN-ITEM-004 Get item
    [Tags]    SCEN-ITEM-004    P1
    ${{hdrs}}=    Create Dictionary    {bad_header}
    ${{resp}}=    GET    ${{baseUrl}}/items/42    headers=${{hdrs}}    expected_status=200
"""
        output = TranslatorOutput(
            scenario_id="SCEN-ITEM-004",
            status="translated",
            test_name="SCEN-ITEM-004 Get item",
            robot_code=robot_code,
            assumptions=[],
            unsupported_reason=None,
            api_operation=ApiOperation(method="GET", path="/items/{itemId}", operation_id="getItem"),
        )
        report = run_kereval_compliance_checks(
            gherkin=gherkin,
            parsed_openapi=_sample_spec(with_security=True),
            translator_output=output,
            constraints=TranslatorConstraints(allow_auth=False),
        )
        api_check = next(c for c in report.checks if c.id == "openapi_method_path_match")
        assert api_check.outcome == "failed", f"Expected header rejection for {bad_header}"


def test_teardown_requires_real_delete_http_call_and_skips_negative_post() -> None:
    spec = _sample_spec()
    post_op = spec.operations[1]
    positive_gherkin = "@SCEN-ITEM-005 @P1\nScenario: Create item\n  When I POST /items\n  Then HTTP status is 201\n"

    # 1. No teardown -> ERR-GEN-003
    no_td = """*** Settings ***
Library    RequestsLibrary
*** Test Cases ***
SCEN-ITEM-005 Create item
    [Tags]    SCEN-ITEM-005    P1
    POST    ${baseUrl}/items    expected_status=201
"""
    req, ok, msg = validate_teardown_for_resource_creation(
        gherkin=positive_gherkin,
        robot_code=no_td,
        matched_operation=post_op,
    )
    assert req is True and ok is False and msg is not None and "ERR-GEN-003" in msg

    # 2. Fake [Teardown] Log only (no DELETE HTTP call) -> MUST FAIL ERR-GEN-003
    fake_td = """*** Settings ***
Library    RequestsLibrary
*** Test Cases ***
SCEN-ITEM-005 Create item
    [Tags]    SCEN-ITEM-005    P1
    POST    ${baseUrl}/items    expected_status=201
    [Teardown]    Log    Fake cleanup
"""
    req, ok, msg = validate_teardown_for_resource_creation(
        gherkin=positive_gherkin,
        robot_code=fake_td,
        matched_operation=post_op,
    )
    assert req is True and ok is False and msg is not None and "DELETE" in msg

    # 3. [Teardown] calling user keyword that performs real DELETE -> PASSES
    kw_td = """*** Settings ***
Library    RequestsLibrary
*** Test Cases ***
SCEN-ITEM-005 Create item
    [Tags]    SCEN-ITEM-005    P1
    POST    ${baseUrl}/items    expected_status=201
    [Teardown]    Cleanup Created Item    42
*** Keywords ***
Cleanup Created Item
    [Arguments]    ${item_id}
    DELETE    ${baseUrl}/items/${item_id}    expected_status=204
"""
    req, ok, msg = validate_teardown_for_resource_creation(
        gherkin=positive_gherkin,
        robot_code=kw_td,
        matched_operation=post_op,
    )
    assert req is True and ok is True and msg is None

    # 4. Negative POST expecting 400 -> teardown NOT required
    negative_gherkin = "@SCEN-ITEM-006 @P2\nScenario: Invalid payload\n  When I POST /items\n  Then HTTP status is 400\n"
    req_neg, ok_neg, _ = validate_teardown_for_resource_creation(
        gherkin=negative_gherkin,
        robot_code=no_td,
        matched_operation=post_op,
    )
    assert req_neg is False and ok_neg is True


def test_schema_check_validation_and_partial_markers_and_plaintext_secrets() -> None:
    get_op = _sample_spec().operations[0]  # 200 has schema=True, 404 has schema=False

    robot_no_schema = """*** Settings ***
Library    RequestsLibrary
*** Test Cases ***
SCEN-ITEM-007
    GET    ${baseUrl}/items/1    expected_status=200
"""
    ok, msg = validate_schema_check_usage(
        robot_code=robot_no_schema,
        matched_spec_op=get_op,
        allow_schema_check=True,
    )
    assert ok is False and msg is not None and "EF-GEN-08" in msg

    robot_invented_schema_404 = """*** Settings ***
Library    RequestsLibrary
Library    schema_check.py
*** Test Cases ***
SCEN-ITEM-008
    ${resp}=    GET    ${baseUrl}/items/999    expected_status=404
    Validate Response Schema    ${resp.json()}
"""
    ok_404, msg_404 = validate_schema_check_usage(
        robot_code=robot_invented_schema_404,
        matched_spec_op=get_op,
        allow_schema_check=True,
    )
    assert ok_404 is False and msg_404 is not None and "EF-GEN-09" in msg_404

    partial_defects = detect_partial_translation_markers(
        "*** Test Cases ***\nSCEN-ITEM-009\n    # TODO finish\n    Pass Execution    stub\n"
    )
    assert len(partial_defects) >= 2
    assert all(d.rule_id == "EF-GEN-19" for d in partial_defects)

    # Get From Dictionary is NOT misclassified as HTTP GET
    dict_robot = """*** Settings ***
Library    RequestsLibrary
Library    Collections
*** Test Cases ***
SCEN-ITEM-010 Get item
    [Tags]    SCEN-ITEM-010    P1
    ${resp}=    GET    ${baseUrl}/items/42    expected_status=200
    ${val}=    Get From Dictionary    ${resp.json()}    name
"""
    output = TranslatorOutput(
        scenario_id="SCEN-ITEM-010",
        status="translated",
        test_name="SCEN-ITEM-010 Get item",
        robot_code=dict_robot,
        assumptions=["Using Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3OCJ9.sig"],
        unsupported_reason=None,
        api_operation=ApiOperation(method="GET", path="/items/{itemId}", operation_id="getItem"),
    )
    report = run_kereval_compliance_checks(
        gherkin="@SCEN-ITEM-010 @P1\nScenario: Get item\n  When GET /items/42\n  Then status is 200\n",
        parsed_openapi=_sample_spec(),
        translator_output=output,
        constraints=TranslatorConstraints(),
    )
    api_check = next(c for c in report.checks if c.id == "openapi_method_path_match")
    assert api_check.outcome == "passed"
    sec_check = next(c for c in report.checks if c.id == "plaintext_secrets")
    assert sec_check.outcome == "failed"
