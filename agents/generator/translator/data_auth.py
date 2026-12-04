from __future__ import annotations

from agents.generator.translator.contracts import (
    AnalyzedGherkin,
    DataAuthContext,
    OpenApiLoginContract,
    OpenApiSecuritySchemeDef,
    ParsedOpenApiOperation,
    ParsedOpenApiSpec,
    ResolvedAuthDirective,
    TranslatorConstraints,
)


def should_inject_test_run_id(
    constraints: TranslatorConstraints,
    data_auth_context: DataAuthContext | None,
) -> tuple[bool, str | None, str]:
    """Determine whether X-Kereval-Test-Run-ID is active and validate orchestrated requirements."""
    if data_auth_context is None:
        return constraints.enforce_test_run_id, None, "${KEREVAL_TEST_RUN_ID}"

    if data_auth_context.inject_test_run_id is not None:
        active = bool(data_auth_context.inject_test_run_id or constraints.enforce_test_run_id)
    else:
        active = bool(
            constraints.enforce_test_run_id
            or data_auth_context.orchestrated_run
            or data_auth_context.test_run_id
        )

    return active, data_auth_context.test_run_id, data_auth_context.test_run_id_var


def _resolve_login_contract_for_mode_b(
    *,
    parsed_openapi: ParsedOpenApiSpec,
    data_auth_context: DataAuthContext,
    resolved_role: str,
) -> tuple[OpenApiLoginContract | None, str | None, dict[str, str], str | None]:
    """Resolve a documented Mode B login contract without inventing endpoints, fields, or tokens."""
    contracts = parsed_openapi.login_contracts
    chosen: OpenApiLoginContract | None = None

    if data_auth_context.login_operation_id:
        target_id = data_auth_context.login_operation_id.strip()
        chosen = next((c for c in contracts if c.operation_id == target_id), None)
        if chosen is None:
            # Also check if caller referenced a valid POST operation not auto-matched by path heuristic
            matching_op = next(
                (op for op in parsed_openapi.operations if op.operation_id == target_id),
                None,
            )
            if matching_op is not None:
                success_status = next(
                    (s for s in ("200", "201") if s in matching_op.statuses),
                    matching_op.statuses[0] if matching_op.statuses else "200",
                )
                resp_fields = matching_op.response_schema_fields.get(success_status, [])
                token_candidates = [
                    f for f in resp_fields if "token" in f.lower() or f.lower() == "jwt"
                ]
                chosen = OpenApiLoginContract(
                    operation_id=matching_op.operation_id,
                    method=matching_op.method,
                    path=matching_op.path,
                    content_type=(
                        matching_op.request_body_content_types[0]
                        if matching_op.request_body_content_types
                        else "application/json"
                    ),
                    required_fields=matching_op.request_body_required_fields,
                    all_fields=matching_op.request_body_all_fields,
                    token_field_path=token_candidates[0] if len(token_candidates) == 1 else None,
                    candidate_token_fields=token_candidates,
                    expected_status=success_status,
                )
        if chosen is None:
            return (
                None,
                None,
                {},
                f'ERR-GEN-LOGIN: Configured login_operation_id "{target_id}" does not exist in OpenAPI.',
            )
    elif len(contracts) == 1:
        chosen = contracts[0]
    elif len(contracts) == 0:
        return (
            None,
            None,
            {},
            "ERR-GEN-LOGIN: Mode B (login_endpoint) requested, but OpenAPI documents no login operation.",
        )
    else:
        return (
            None,
            None,
            {},
            "ERR-GEN-LOGIN: Multiple login operations found in OpenAPI; specify login_operation_id explicitly in DataAuthContext.",
        )

    token_field = chosen.token_field_path
    if data_auth_context.login_token_field:
        explicit_tf = data_auth_context.login_token_field.strip()
        documented_op = next(
            (op for op in parsed_openapi.operations if op.operation_id == chosen.operation_id),
            None,
        )
        documented_resp_fields = (
            documented_op.response_schema_fields.get(chosen.expected_status, [])
            if documented_op
            else []
        )
        allowed_token_paths = set(chosen.candidate_token_fields) | set(documented_resp_fields)
        root_key = explicit_tf.split(".", 1)[0]
        if explicit_tf not in allowed_token_paths and root_key not in allowed_token_paths:
            return (
                None,
                None,
                {},
                f'ERR-GEN-LOGIN: Token field "{explicit_tf}" is not documented in response schema '
                f'of login operation "{chosen.operation_id}".',
            )
        token_field = explicit_tf

    if not token_field:
        return (
            None,
            None,
            {},
            f'ERR-GEN-LOGIN: Login operation "{chosen.operation_id}" does not unambiguously declare a '
            "response token field in OpenAPI schema (refusing to invent token path).",
        )

    role_creds = data_auth_context.login_credential_env_vars.get(resolved_role, {})
    missing_fields = [f for f in chosen.required_fields if f not in role_creds]
    if missing_fields or not role_creds:
        return (
            None,
            None,
            {},
            f'ERR-GEN-LOGIN: Missing login_credential_env_vars in DataAuthContext for role "{resolved_role}" '
            f"(required OpenAPI fields: {', '.join(chosen.required_fields) or 'credentials'}).",
        )

    updated_contract = chosen.model_copy(update={"token_field_path": token_field})
    return updated_contract, token_field, role_creds, None


def _select_scheme_group(
    *,
    requirements: list[list[str]],
    catalog: dict[str, OpenApiSecuritySchemeDef],
    auth_mode: str,
) -> list[OpenApiSecuritySchemeDef] | None:
    """Select the best matching OpenAPI security requirement group without inventing schemes."""
    valid_groups: list[list[OpenApiSecuritySchemeDef]] = []
    for group in requirements:
        if all(name in catalog for name in group):
            valid_groups.append([catalog[name] for name in group])

    if not valid_groups:
        return None

    if auth_mode == "login_endpoint":
        for group in valid_groups:
            if any(
                s.scheme_type == "http" and (s.http_scheme or "").lower() == "bearer"
                for s in group
            ):
                return group

    return valid_groups[0]


def resolve_scenario_auth_directive(
    *,
    analyzed_gherkin: AnalyzedGherkin | None,
    matched_operation: ParsedOpenApiOperation | None,
    parsed_openapi: ParsedOpenApiSpec,
    constraints: TranslatorConstraints,
    data_auth_context: DataAuthContext | None = None,
) -> ResolvedAuthDirective:
    """Resolve authoritative roles, env vars, Mode A/B auth, and X-Kereval-Test-Run-ID."""
    run_id_active, run_id_value, run_id_var = should_inject_test_run_id(constraints, data_auth_context)

    if data_auth_context is not None and data_auth_context.orchestrated_run and not run_id_value:
        return ResolvedAuthDirective(
            test_run_id_required=True,
            test_run_id_value=None,
            test_run_id_var=run_id_var,
            error_code="ERR-GEN-RUN-ID",
            error="EF-GEN-23: Orchestrated test run requires a non-empty test_run_id in DataAuthContext.",
        )

    if run_id_active and data_auth_context is None and constraints.enforce_test_run_id:
        return ResolvedAuthDirective(
            test_run_id_required=True,
            test_run_id_value=None,
            test_run_id_var=run_id_var,
            error_code="ERR-GEN-RUN-ID",
            error="EF-GEN-23: enforce_test_run_id is enabled, but no DataAuthContext with test_run_id was provided.",
        )

    # Pre-check Gherkin role consistency against authoritative mapping before operation is matched
    if analyzed_gherkin is not None and data_auth_context is not None:
        distinct_gherkin_roles = sorted(set(analyzed_gherkin.role_tags))
        if len(distinct_gherkin_roles) > 1:
            return ResolvedAuthDirective(
                test_run_id_required=run_id_active,
                test_run_id_value=run_id_value,
                test_run_id_var=run_id_var,
                error_code="ERR-GEN-ROLE-CONFLICT",
                error=(
                    f"Ambiguous role tags {distinct_gherkin_roles} in Gherkin scenario "
                    f'"{analyzed_gherkin.scenario_id}" (EF-GEN-13 / EF-GEN-17).'
                ),
            )
        scen_mapped_role = data_auth_context.role_mappings.get(analyzed_gherkin.scenario_id)
        if scen_mapped_role and distinct_gherkin_roles and distinct_gherkin_roles[0] != scen_mapped_role:
            return ResolvedAuthDirective(
                test_run_id_required=run_id_active,
                test_run_id_value=run_id_value,
                test_run_id_var=run_id_var,
                error_code="ERR-GEN-ROLE-CONFLICT",
                error=(
                    f'Role conflict for "{analyzed_gherkin.scenario_id}": Gherkin tag "@{distinct_gherkin_roles[0]}" '
                    f'contradicts authoritative DataAuthContext mapping "{scen_mapped_role}".'
                ),
            )

    if matched_operation is None:
        auth_mode = data_auth_context.auth_mode if data_auth_context else "none"
        return ResolvedAuthDirective(
            requires_auth=False,
            auth_mode=auth_mode,
            test_run_id_required=run_id_active,
            test_run_id_value=run_id_value,
            test_run_id_var=run_id_var,
        )

    requires_auth = bool(matched_operation.security_requirements)
    if not requires_auth:
        return ResolvedAuthDirective(
            requires_auth=False,
            auth_mode="none",
            resolved_role=None,
            test_run_id_required=run_id_active,
            test_run_id_value=run_id_value,
            test_run_id_var=run_id_var,
        )

    # Operation IS protected in OpenAPI
    if data_auth_context is None or data_auth_context.auth_mode == "none":
        if not constraints.allow_auth:
            return ResolvedAuthDirective(
                requires_auth=True,
                auth_mode="none",
                test_run_id_required=run_id_active,
                test_run_id_value=run_id_value,
                test_run_id_var=run_id_var,
                error_code="ERR-GEN-AUTH-DISABLED",
                error=(
                    f'Operation "{matched_operation.method} {matched_operation.path}" requires OpenAPI '
                    "authentication, but allow_auth is False and no active DataAuthContext was supplied (EF-GEN-13)."
                ),
            )
        return ResolvedAuthDirective(
            requires_auth=True,
            auth_mode="none",
            test_run_id_required=run_id_active,
            test_run_id_value=run_id_value,
            test_run_id_var=run_id_var,
            error_code="ERR-GEN-AUTH-CTX",
            error=(
                f'Operation "{matched_operation.method} {matched_operation.path}" requires authentication, '
                "but DataAuthContext.auth_mode is 'none' or missing (EF-GEN-13)."
            ),
        )

    if not constraints.allow_auth:
        return ResolvedAuthDirective(
            requires_auth=True,
            auth_mode=data_auth_context.auth_mode,
            test_run_id_required=run_id_active,
            test_run_id_value=run_id_value,
            test_run_id_var=run_id_var,
            error_code="ERR-GEN-AUTH-DISABLED",
            error=(
                f'Operation "{matched_operation.method} {matched_operation.path}" requires OpenAPI '
                "authentication, but allow_auth=False prohibits generating auth headers (EF-GEN-13)."
            ),
        )

    # Authoritative role resolution strictly from DataAuthContext.role_mappings
    candidate_roles: list[str] = []
    if analyzed_gherkin is not None and analyzed_gherkin.scenario_id in data_auth_context.role_mappings:
        candidate_roles.append(data_auth_context.role_mappings[analyzed_gherkin.scenario_id])
    if matched_operation.operation_id in data_auth_context.role_mappings:
        candidate_roles.append(data_auth_context.role_mappings[matched_operation.operation_id])
    op_sig = f"{matched_operation.method} {matched_operation.path}"
    if op_sig in data_auth_context.role_mappings:
        candidate_roles.append(data_auth_context.role_mappings[op_sig])

    distinct_roles = sorted(set(candidate_roles))
    if not distinct_roles:
        scen_label = analyzed_gherkin.scenario_id if analyzed_gherkin else op_sig
        return ResolvedAuthDirective(
            requires_auth=True,
            auth_mode=data_auth_context.auth_mode,
            test_run_id_required=run_id_active,
            test_run_id_value=run_id_value,
            test_run_id_var=run_id_var,
            error_code="ERR-GEN-ROLE-MISSING",
            error=(
                f'Missing authoritative role mapping in DataAuthContext for protected "{scen_label}" / '
                f'"{matched_operation.operation_id}". Roles are never inferred from prose or defaulted to JWT_EDITOR (EF-GEN-13 / EF-GEN-17).'
            ),
        )
    if len(distinct_roles) > 1:
        return ResolvedAuthDirective(
            requires_auth=True,
            auth_mode=data_auth_context.auth_mode,
            test_run_id_required=run_id_active,
            test_run_id_value=run_id_value,
            test_run_id_var=run_id_var,
            error_code="ERR-GEN-ROLE-CONFLICT",
            error=(
                f"Ambiguous role mappings {distinct_roles} in DataAuthContext between scenario and operation "
                f'"{matched_operation.operation_id}" (EF-GEN-13 / EF-GEN-17).'
            ),
        )

    resolved_role = distinct_roles[0]

    # Reject inconsistencies with Gherkin role tags or OpenAPI x-kereval-role
    if analyzed_gherkin is not None and analyzed_gherkin.role_tags:
        if any(rt != resolved_role for rt in analyzed_gherkin.role_tags):
            return ResolvedAuthDirective(
                requires_auth=True,
                auth_mode=data_auth_context.auth_mode,
                test_run_id_required=run_id_active,
                test_run_id_value=run_id_value,
                test_run_id_var=run_id_var,
                error_code="ERR-GEN-ROLE-CONFLICT",
                error=(
                    f"Gherkin role tag {analyzed_gherkin.role_tags} conflicts with authoritative "
                    f'DataAuthContext role "{resolved_role}".'
                ),
            )

    if matched_operation.declared_role and matched_operation.declared_role != resolved_role:
        return ResolvedAuthDirective(
            requires_auth=True,
            auth_mode=data_auth_context.auth_mode,
            test_run_id_required=run_id_active,
            test_run_id_value=run_id_value,
            test_run_id_var=run_id_var,
            error_code="ERR-GEN-ROLE-CONFLICT",
            error=(
                f'OpenAPI x-kereval-role "{matched_operation.declared_role}" conflicts with authoritative '
                f'DataAuthContext role "{resolved_role}".'
            ),
        )

    selected_group = _select_scheme_group(
        requirements=matched_operation.security_requirements,
        catalog=parsed_openapi.security_schemes_catalog,
        auth_mode=data_auth_context.auth_mode,
    )
    if selected_group is None:
        return ResolvedAuthDirective(
            requires_auth=True,
            auth_mode=data_auth_context.auth_mode,
            resolved_role=resolved_role,
            test_run_id_required=run_id_active,
            test_run_id_value=run_id_value,
            test_run_id_var=run_id_var,
            error_code="ERR-GEN-AUTH-SCHEME",
            error=(
                f'Operation "{matched_operation.operation_id}" references undefined securityScheme(s) in OpenAPI.'
            ),
        )

    required_env_vars: list[str] = []
    expected_auth_headers: list[str] = []
    expected_auth_query_params: list[str] = []
    expected_auth_cookies: list[str] = []
    login_contract: OpenApiLoginContract | None = None
    login_env_vars: dict[str, str] = {}

    if data_auth_context.auth_mode == "login_endpoint":
        login_contract, _token_field, login_env_vars, login_err = _resolve_login_contract_for_mode_b(
            parsed_openapi=parsed_openapi,
            data_auth_context=data_auth_context,
            resolved_role=resolved_role,
        )
        if login_err:
            return ResolvedAuthDirective(
                requires_auth=True,
                auth_mode="login_endpoint",
                resolved_role=resolved_role,
                test_run_id_required=run_id_active,
                test_run_id_value=run_id_value,
                test_run_id_var=run_id_var,
                error_code="ERR-GEN-LOGIN",
                error=login_err,
            )
        required_env_vars.extend(login_env_vars.values())
        expected_auth_headers.append("Authorization")
    else:
        role_upper = resolved_role.upper().replace("-", "_")
        for scheme in selected_group:
            if scheme.scheme_type == "http" and (scheme.http_scheme or "").lower() in {"bearer", "basic"}:
                env_var = data_auth_context.role_env_vars.get(resolved_role)
                if not env_var:
                    return ResolvedAuthDirective(
                        requires_auth=True,
                        auth_mode="env_jwt",
                        resolved_role=resolved_role,
                        test_run_id_required=run_id_active,
                        test_run_id_value=run_id_value,
                        test_run_id_var=run_id_var,
                        error_code="ERR-GEN-AUTH-ENV",
                        error=f'No environment variable configured in DataAuthContext.role_env_vars for role "{resolved_role}".',
                    )
                if env_var not in required_env_vars:
                    required_env_vars.append(env_var)
                if "Authorization" not in expected_auth_headers:
                    expected_auth_headers.append("Authorization")
            elif scheme.scheme_type == "apiKey" and scheme.param_name:
                scoped_key = f"{scheme.name}:{resolved_role}"
                env_var = (
                    data_auth_context.scheme_env_vars.get(scoped_key)
                    or data_auth_context.scheme_env_vars.get(scheme.name)
                    or f"API_KEY_{role_upper}"
                )
                if env_var not in required_env_vars:
                    required_env_vars.append(env_var)
                if scheme.param_in == "header":
                    expected_auth_headers.append(scheme.param_name)
                elif scheme.param_in == "query":
                    expected_auth_query_params.append(scheme.param_name)
                elif scheme.param_in == "cookie":
                    expected_auth_cookies.append(scheme.param_name)
            else:
                env_var = data_auth_context.role_env_vars.get(resolved_role)
                if not env_var:
                    return ResolvedAuthDirective(
                        requires_auth=True,
                        auth_mode="env_jwt",
                        resolved_role=resolved_role,
                        test_run_id_required=run_id_active,
                        test_run_id_value=run_id_value,
                        test_run_id_var=run_id_var,
                        error_code="ERR-GEN-AUTH-SCHEME",
                        error=f'Unsupported or unconfigured securityScheme "{scheme.name}" ({scheme.scheme_type}).',
                    )
                if env_var not in required_env_vars:
                    required_env_vars.append(env_var)
                if "Authorization" not in expected_auth_headers:
                    expected_auth_headers.append("Authorization")

    return ResolvedAuthDirective(
        requires_auth=True,
        auth_mode=data_auth_context.auth_mode,
        resolved_role=resolved_role,
        selected_scheme_names=[s.name for s in selected_group],
        required_env_vars=required_env_vars,
        expected_auth_headers=expected_auth_headers,
        expected_auth_query_params=expected_auth_query_params,
        expected_auth_cookies=expected_auth_cookies,
        login_contract=login_contract,
        login_env_vars=login_env_vars,
        test_run_id_required=run_id_active,
        test_run_id_value=run_id_value,
        test_run_id_var=run_id_var,
    )
