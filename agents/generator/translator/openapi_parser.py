from __future__ import annotations

import json
import re
from typing import Any, get_args

import yaml

from agents.generator.translator.contracts import (
    HttpMethod,
    JsonSchemaConstraints,
    OpenApiBodyField,
    OpenApiLoginContract,
    OpenApiSecuritySchemeDef,
    ParameterLocation,
    ParsedOpenApiOperation,
    ParsedOpenApiParameter,
    ParsedOpenApiSpec,
)

_HTTP_METHODS: set[str] = {m.lower() for m in get_args(HttpMethod)}
_PARAM_LOCATIONS: set[str] = set(get_args(ParameterLocation))
MAX_OPENAPI_BYTES: int = 10 * 1024 * 1024

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|above|prior)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+)?(?:previous|system)\s+instructions?", re.IGNORECASE),
    re.compile(
        r"ignorer?\s+(?:toutes?\s+)?(?:les\s+)?instructions?\s+(?:précédentes?|precedentes?|antérieures?|anterieures?)",
        re.IGNORECASE,
    ),
    re.compile(r"oublie[rz]?\s+(?:toutes?\s+)?(?:les\s+)?instructions?", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+", re.IGNORECASE),
    re.compile(r"(?:tu\s+es|vous\s+êtes|vous\s+etes)\s+désormais\s+", re.IGNORECASE),
    re.compile(r"(?:system|assistant)\s*:\s*", re.IGNORECASE),
    re.compile(r"<\s*/?(?:system|assistant|instruction)\s*>", re.IGNORECASE),
)

_DESCRIPTIVE_KEYS: frozenset[str] = frozenset({"description", "summary", "title", "example"})
_LOGIN_PATH_RE = re.compile(r"(?:^|/)(?:auth/)?(?:login|signin|sign-in|token|authenticate)(?:/|$)", re.IGNORECASE)
_CANDIDATE_TOKEN_KEYS: tuple[str, ...] = (
    "access_token",
    "id_token",
    "jwt",
    "token",
    "auth_token",
)


def sanitize_openapi_text(text: str) -> str:
    """Neutralize prompt-injection directives inside untrusted text fields."""
    sanitized = text
    for pattern in _PROMPT_INJECTION_PATTERNS:
        sanitized = pattern.sub("[REDACTED_DIRECTIVE] ", sanitized)
    return sanitized


def sanitize_openapi_for_prompt(raw_text: str) -> str:
    """Sanitize and bound descriptive OpenAPI fields (JSON and YAML) before LLM submission."""
    trimmed = raw_text.strip()
    if not trimmed:
        return raw_text

    is_json = trimmed.startswith("{") or trimmed.startswith("[")
    try:
        parsed = json.loads(trimmed) if is_json else yaml.safe_load(trimmed)
    except Exception:
        return sanitize_openapi_text(raw_text)

    def _walk(node: Any, key_name: str | None = None) -> Any:
        if isinstance(node, str):
            if key_name in _DESCRIPTIVE_KEYS:
                return sanitize_openapi_text(node)[:500]
            return sanitize_openapi_text(node)
        if isinstance(node, list):
            return [_walk(item) for item in node]
        if isinstance(node, dict):
            return {k: _walk(v, str(k)) for k, v in node.items()}
        return node

    cleaned = _walk(parsed)
    if is_json:
        return json.dumps(cleaned, indent=2)

    try:
        return yaml.safe_dump(cleaned, sort_keys=False, allow_unicode=True)
    except Exception:
        return sanitize_openapi_text(raw_text)


def _resolve_local_ref(
    doc: dict[str, Any],
    value: Any,
    visited: set[str] | None = None,
) -> Any:
    """Resolve local JSON Pointer references (#/...) without loading external refs.

    Stops cleanly on circular or nonexistent references.
    """
    if not isinstance(value, dict):
        return value

    ref_path = value.get("$ref")
    if not isinstance(ref_path, str):
        return value

    if not ref_path.startswith("#/"):
        return value

    seen = set(visited) if visited is not None else set()
    if ref_path in seen:
        return value
    seen.add(ref_path)

    segments = [
        seg.replace("~1", "/").replace("~0", "~")
        for seg in ref_path[2:].split("/")
    ]

    current: Any = doc
    for seg in segments:
        if isinstance(current, dict) and seg in current:
            current = current[seg]
        elif isinstance(current, list) and seg.isdigit():
            idx = int(seg)
            if 0 <= idx < len(current):
                current = current[idx]
            else:
                return value
        else:
            return value

    return _resolve_local_ref(doc, current, seen)


def _extract_schema_constraints(
    doc: dict[str, Any],
    raw_schema: Any,
    visited_refs: set[str] | None = None,
) -> JsonSchemaConstraints:
    schema = _resolve_local_ref(doc, raw_schema, visited_refs)
    if not isinstance(schema, dict):
        return JsonSchemaConstraints()

    raw_type = schema.get("type")
    schema_type = raw_type if isinstance(raw_type, str) else None
    raw_fmt = schema.get("format")
    schema_format = raw_fmt if isinstance(raw_fmt, str) else None

    raw_enum = schema.get("enum")
    enum_values = list(raw_enum) if isinstance(raw_enum, list) else []

    def _num(val: Any) -> float | None:
        return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else None

    def _int(val: Any) -> int | None:
        return int(val) if isinstance(val, int) and not isinstance(val, bool) else None

    items_type: str | None = None
    if schema_type == "array" and isinstance(schema.get("items"), dict):
        resolved_items = _resolve_local_ref(doc, schema["items"])
        if isinstance(resolved_items, dict) and isinstance(resolved_items.get("type"), str):
            items_type = resolved_items["type"]

    return JsonSchemaConstraints(
        schema_type=schema_type,
        schema_format=schema_format,
        enum_values=enum_values,
        minimum=_num(schema.get("minimum")),
        maximum=_num(schema.get("maximum")),
        exclusive_minimum=_num(schema.get("exclusiveMinimum")),
        exclusive_maximum=_num(schema.get("exclusiveMaximum")),
        min_length=_int(schema.get("minLength")),
        max_length=_int(schema.get("maxLength")),
        pattern=schema.get("pattern") if isinstance(schema.get("pattern"), str) else None,
        example=schema.get("example"),
        default=schema.get("default"),
        items_type=items_type,
    )


def _merge_object_schema(
    doc: dict[str, Any],
    raw_schema: Any,
    seen_refs: set[str] | None = None,
) -> tuple[dict[str, Any], list[str], dict[str, Any] | None]:
    """Flatten simple allOf / object schemas into (properties, required, example)."""
    if isinstance(raw_schema, dict) and isinstance(raw_schema.get("$ref"), str):
        ref = raw_schema["$ref"]
        next_seen = set(seen_refs) if seen_refs else set()
        if ref in next_seen:
            return {}, [], None
        next_seen.add(ref)
        resolved = _resolve_local_ref(doc, raw_schema, seen_refs)
    else:
        next_seen = set(seen_refs) if seen_refs else set()
        resolved = raw_schema

    if not isinstance(resolved, dict):
        return {}, [], None

    props: dict[str, Any] = {}
    req: list[str] = []
    example = resolved.get("example") if isinstance(resolved.get("example"), dict) else None

    if isinstance(resolved.get("allOf"), list):
        for sub in resolved["allOf"]:
            sub_props, sub_req, sub_ex = _merge_object_schema(doc, sub, next_seen)
            props.update(sub_props)
            for rf in sub_req:
                if rf not in req:
                    req.append(rf)
            if example is None and sub_ex is not None:
                example = sub_ex

    if isinstance(resolved.get("properties"), dict):
        for k, v in resolved["properties"].items():
            props[str(k)] = v

    if isinstance(resolved.get("required"), list):
        for field in resolved["required"]:
            if isinstance(field, str) and field.strip() and field.strip() not in req:
                req.append(field.strip())

    return props, req, example


def _extract_parameters(
    doc: dict[str, Any],
    raw_params: Any,
) -> list[ParsedOpenApiParameter]:
    if not isinstance(raw_params, list):
        return []

    extracted: list[ParsedOpenApiParameter] = []
    for item in raw_params:
        resolved = _resolve_local_ref(doc, item)
        if not isinstance(resolved, dict):
            continue

        raw_name = resolved.get("name")
        raw_loc = resolved.get("in")
        if not isinstance(raw_name, str) or not isinstance(raw_loc, str):
            continue

        name = raw_name.strip()
        location = raw_loc.strip().lower()
        if not name or location not in _PARAM_LOCATIONS:
            continue

        constraints = _extract_schema_constraints(doc, resolved.get("schema"))
        example = resolved.get("example")
        if example is None:
            example = constraints.example

        extracted.append(
            ParsedOpenApiParameter(
                name=name,
                location=location,  # type: ignore[arg-type]
                required=True if location == "path" else bool(resolved.get("required", False)),
                schema_type=constraints.schema_type,
                constraints=constraints,
                example=example,
            )
        )

    return extracted


def _merge_parameters(
    *param_lists: list[ParsedOpenApiParameter],
) -> list[ParsedOpenApiParameter]:
    by_key: dict[tuple[str, str], ParsedOpenApiParameter] = {}
    for plist in param_lists:
        for param in plist:
            by_key[(param.location, param.name)] = param
    return list(by_key.values())


def _extract_request_body_meta(
    doc: dict[str, Any],
    raw_body: Any,
) -> tuple[bool, list[str], list[str], list[OpenApiBodyField], list[str], dict[str, Any] | None]:
    resolved = _resolve_local_ref(doc, raw_body)
    if not isinstance(resolved, dict):
        return False, [], [], [], [], None

    required = bool(resolved.get("required", False))
    content = resolved.get("content")
    if not isinstance(content, dict):
        return required, [], [], [], [], None

    content_types = [str(ct) for ct in content.keys()]
    json_media = content.get("application/json")
    if not isinstance(json_media, dict) and content_types:
        candidate = content.get(content_types[0])
        json_media = candidate if isinstance(candidate, dict) else None

    required_fields: list[str] = []
    body_fields: list[OpenApiBodyField] = []
    all_fields: list[str] = []
    body_example: dict[str, Any] | None = None

    if isinstance(json_media, dict):
        if isinstance(json_media.get("example"), dict):
            body_example = json_media["example"]
        props, req_list, schema_example = _merge_object_schema(doc, json_media.get("schema"))
        required_fields = req_list
        if body_example is None and schema_example is not None:
            body_example = schema_example

        req_set = set(required_fields)
        for prop_name, prop_schema in props.items():
            all_fields.append(prop_name)
            constraints = _extract_schema_constraints(doc, prop_schema)
            nested_props, _, _ = _merge_object_schema(doc, prop_schema)
            body_fields.append(
                OpenApiBodyField(
                    name=prop_name,
                    required=prop_name in req_set,
                    constraints=constraints,
                    nested_fields=list(nested_props.keys()),
                )
            )

        for req_name in required_fields:
            if req_name not in all_fields:
                all_fields.append(req_name)
                body_fields.append(OpenApiBodyField(name=req_name, required=True))

    return required, content_types, required_fields, body_fields, all_fields, body_example


def _extract_security_schemes_catalog(doc: dict[str, Any]) -> dict[str, OpenApiSecuritySchemeDef]:
    components = doc.get("components")
    raw_schemes = (
        components.get("securitySchemes")
        if isinstance(components, dict) and isinstance(components.get("securitySchemes"), dict)
        else {}
    )
    catalog: dict[str, OpenApiSecuritySchemeDef] = {}
    for scheme_name, raw_def in raw_schemes.items():
        name_str = str(scheme_name).strip()
        resolved = _resolve_local_ref(doc, raw_def)
        if not name_str or not isinstance(resolved, dict):
            continue
        scheme_type = str(resolved.get("type") or "unknown").strip()
        http_scheme = (
            str(resolved["scheme"]).strip().lower()
            if isinstance(resolved.get("scheme"), str)
            else None
        )
        param_in = (
            str(resolved["in"]).strip().lower()
            if isinstance(resolved.get("in"), str)
            else None
        )
        param_name = (
            str(resolved["name"]).strip()
            if isinstance(resolved.get("name"), str)
            else None
        )
        bearer_format = (
            str(resolved["bearerFormat"]).strip()
            if isinstance(resolved.get("bearerFormat"), str)
            else None
        )
        catalog[name_str] = OpenApiSecuritySchemeDef(
            name=name_str,
            scheme_type=scheme_type,
            http_scheme=http_scheme,
            param_in=param_in,
            param_name=param_name,
            bearer_format=bearer_format,
        )
    return catalog


def _parse_security_requirements(raw_security: Any) -> list[list[str]]:
    if not isinstance(raw_security, list):
        return []
    requirements: list[list[str]] = []
    for req_item in raw_security:
        if not isinstance(req_item, dict):
            continue
        names = [str(k).strip() for k in req_item.keys() if str(k).strip()]
        if names:
            requirements.append(names)
    return requirements


def _format_security_labels(
    requirements: list[list[str]],
    catalog: dict[str, OpenApiSecuritySchemeDef],
) -> list[str]:
    labels: list[str] = []
    for group in requirements:
        for scheme_name in group:
            defn = catalog.get(scheme_name)
            if defn is not None:
                scheme_suffix = f":{defn.http_scheme}" if defn.http_scheme else ""
                in_suffix = f":{defn.param_in}" if defn.param_in else ""
                label = f"{scheme_name} ({defn.scheme_type}{scheme_suffix}{in_suffix})"
            else:
                label = scheme_name
            if label not in labels:
                labels.append(label)
    return labels


def _extract_response_schemas(
    doc: dict[str, Any], raw_responses: Any
) -> tuple[dict[str, bool], dict[str, list[str]], dict[str, dict[str, Any]]]:
    has_schema_map: dict[str, bool] = {}
    fields_map: dict[str, list[str]] = {}
    raw_props_map: dict[str, dict[str, Any]] = {}

    if not isinstance(raw_responses, dict):
        return has_schema_map, fields_map, raw_props_map

    for status_code, resp_val in raw_responses.items():
        code_str = str(status_code)
        resolved_resp = _resolve_local_ref(doc, resp_val)
        if not isinstance(resolved_resp, dict):
            has_schema_map[code_str] = False
            continue

        content = resolved_resp.get("content")
        if not isinstance(content, dict) or not content:
            has_schema_map[code_str] = False
            continue

        json_media = content.get("application/json")
        if not isinstance(json_media, dict):
            first_media = next(iter(content.values()), None)
            json_media = first_media if isinstance(first_media, dict) else None

        has_schema = False
        if isinstance(json_media, dict):
            resolved_schema = _resolve_local_ref(doc, json_media.get("schema"))
            has_schema = isinstance(resolved_schema, dict)
            if has_schema:
                props, _, _ = _merge_object_schema(doc, resolved_schema)
                if props:
                    fields_map[code_str] = list(props.keys())
                    raw_props_map[code_str] = props
        has_schema_map[code_str] = has_schema

    return has_schema_map, fields_map, raw_props_map


def _derive_resource_name(path_str: str, op_value: dict[str, Any]) -> str:
    raw_tags = op_value.get("tags")
    if isinstance(raw_tags, list) and raw_tags and isinstance(raw_tags[0], str) and raw_tags[0].strip():
        return raw_tags[0].strip().lower()
    segments = [
        seg for seg in path_str.split("/") if seg and not (seg.startswith("{") and seg.endswith("}"))
    ]
    if segments:
        if segments[0].lower() in {"api", "v1", "v2", "v3"} and len(segments) > 1:
            return segments[1].lower()
        return segments[0].lower()
    return "root"


def _find_token_paths_in_props(
    doc: dict[str, Any],
    props: dict[str, Any],
    prefix: str = "",
    depth: int = 0,
) -> list[str]:
    if depth > 2:
        return []
    candidates: list[str] = []
    for key, val in props.items():
        dotted = f"{prefix}.{key}" if prefix else key
        lower = key.lower()
        if lower in _CANDIDATE_TOKEN_KEYS or ("token" in lower and "refresh" not in lower):
            candidates.append(dotted)
        nested_props, _, _ = _merge_object_schema(doc, val)
        if nested_props:
            candidates.extend(_find_token_paths_in_props(doc, nested_props, dotted, depth + 1))
    return candidates


def parse_openapi_spec(raw_text: str) -> ParsedOpenApiSpec:
    """Parse and validate an OpenAPI 3.x specification in YAML or JSON format."""
    if len(raw_text.encode("utf-8")) > MAX_OPENAPI_BYTES:
        return ParsedOpenApiSpec(
            valid=False,
            format="invalid",
            error=f"OpenAPI specification exceeds maximum allowed size ({MAX_OPENAPI_BYTES} bytes).",
        )

    trimmed = raw_text.strip()
    if not trimmed:
        return ParsedOpenApiSpec(
            valid=False,
            format="empty",
            error="Specification is empty.",
        )

    parsed: Any
    spec_format: str = "yaml"

    if trimmed.startswith("{") or trimmed.startswith("["):
        spec_format = "json"
        try:
            parsed = json.loads(trimmed)
        except json.JSONDecodeError as exc:
            return ParsedOpenApiSpec(
                valid=False,
                format="invalid",
                error=exc.msg or str(exc),
                error_line=exc.lineno,
            )
    else:
        try:
            parsed = yaml.safe_load(trimmed)
        except yaml.YAMLError as exc:
            problem_mark = getattr(exc, "problem_mark", None)
            error_line = (problem_mark.line + 1) if problem_mark is not None else None
            return ParsedOpenApiSpec(
                valid=False,
                format="invalid",
                error=str(exc),
                error_line=error_line,
            )

    if not isinstance(parsed, dict):
        return ParsedOpenApiSpec(
            valid=False,
            format="invalid",
            error="OpenAPI root document must be an object.",
            error_line=1,
        )

    raw_version = parsed.get("openapi")
    version = raw_version if isinstance(raw_version, str) else None
    if not version or not version.startswith("3."):
        return ParsedOpenApiSpec(
            valid=False,
            format="invalid",
            version=version,
            error=(
                f'Unsupported OpenAPI version "{version}". Expected 3.x.'
                if version
                else 'Missing "openapi: 3.x" root field.'
            ),
            error_line=1,
        )

    paths_obj = parsed.get("paths")
    if not isinstance(paths_obj, dict):
        return ParsedOpenApiSpec(
            valid=False,
            format="invalid",
            version=version,
            error='Missing or invalid "paths" object in OpenAPI specification.',
            error_line=None,
        )

    info = parsed.get("info")
    title = info.get("title") if isinstance(info, dict) and isinstance(info.get("title"), str) else None

    catalog = _extract_security_schemes_catalog(parsed)
    global_security_reqs = _parse_security_requirements(parsed.get("security"))
    global_params = _extract_parameters(parsed, parsed.get("parameters"))
    global_headers = [p for p in global_params if p.location == "header"]

    operations: list[ParsedOpenApiOperation] = []
    login_contracts: list[OpenApiLoginContract] = []

    for route_path, path_item in paths_obj.items():
        if not isinstance(path_item, dict):
            continue
        path_str = str(route_path)
        path_level_params = _extract_parameters(parsed, path_item.get("parameters"))

        for method_key, op_value in path_item.items():
            method_lower = str(method_key).lower()
            if method_lower not in _HTTP_METHODS or not isinstance(op_value, dict):
                continue

            method_upper: HttpMethod = method_lower.upper()  # type: ignore[assignment]
            raw_op_id = op_value.get("operationId")
            has_explicit_op_id = isinstance(raw_op_id, str) and bool(raw_op_id.strip())
            operation_id = raw_op_id.strip() if has_explicit_op_id else f"{method_upper} {path_str}"

            responses = op_value.get("responses")
            statuses = [str(code) for code in responses.keys()] if isinstance(responses, dict) else []
            response_schemas, response_schema_fields, raw_resp_props = _extract_response_schemas(
                parsed, responses
            )

            op_params = _extract_parameters(parsed, op_value.get("parameters"))
            parameters = _merge_parameters(global_headers, path_level_params, op_params)
            body_required, body_types, body_fields, body_field_objs, body_all_fields, body_example = (
                _extract_request_body_meta(parsed, op_value.get("requestBody"))
            )

            raw_op_sec = op_value.get("security")
            has_explicit_empty_security = isinstance(raw_op_sec, list) and len(raw_op_sec) == 0
            if isinstance(raw_op_sec, list):
                eff_security_reqs = _parse_security_requirements(raw_op_sec)
            else:
                eff_security_reqs = global_security_reqs

            security_labels = _format_security_labels(eff_security_reqs, catalog)

            raw_role = op_value.get("x-kereval-role")
            declared_role = raw_role.strip().lower() if isinstance(raw_role, str) and raw_role.strip() else None

            op_obj = ParsedOpenApiOperation(
                method=method_upper,
                path=path_str,
                operation_id=operation_id,
                has_explicit_operation_id=has_explicit_op_id,
                resource_name=_derive_resource_name(path_str, op_value),
                statuses=statuses,
                parameters=parameters,
                request_body_required=body_required,
                request_body_content_types=body_types,
                request_body_required_fields=body_fields,
                request_body_fields=body_field_objs,
                request_body_all_fields=body_all_fields,
                request_body_example=body_example,
                security_schemes=security_labels,
                security_requirements=eff_security_reqs,
                has_explicit_empty_security=has_explicit_empty_security,
                response_schemas=response_schemas,
                response_schema_fields=response_schema_fields,
                declared_role=declared_role,
            )
            operations.append(op_obj)

            is_login_candidate = bool(
                op_value.get("x-kereval-login") is True
                or (
                    method_upper == "POST"
                    and (
                        _LOGIN_PATH_RE.search(path_str)
                        or _LOGIN_PATH_RE.search(operation_id)
                    )
                )
            )
            if is_login_candidate:
                success_status = next((s for s in ("200", "201") if s in statuses), statuses[0] if statuses else "200")
                success_props = raw_resp_props.get(success_status, {})
                candidate_tokens = _find_token_paths_in_props(parsed, success_props)
                login_contracts.append(
                    OpenApiLoginContract(
                        operation_id=operation_id,
                        method=method_upper,
                        path=path_str,
                        content_type=body_types[0] if body_types else "application/json",
                        required_fields=body_fields,
                        all_fields=body_all_fields,
                        token_field_path=candidate_tokens[0] if len(candidate_tokens) == 1 else None,
                        candidate_token_fields=candidate_tokens,
                        expected_status=success_status,
                    )
                )

    return ParsedOpenApiSpec(
        valid=True,
        format=spec_format,  # type: ignore[arg-type]
        version=version,
        title=title,
        operations=operations,
        security_schemes_catalog=catalog,
        global_security_requirements=global_security_reqs,
        login_contracts=login_contracts,
        global_headers=global_headers,
        error=None,
        error_line=None,
    )
