from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from agents.generator.translator.contracts import (
    KEREVAL_ALLOWED_LIBRARIES,
    KEREVAL_BLOCKED_KEYWORDS,
    KEREVAL_SCHEMA_MODULE,
    KEREVAL_TEST_RUN_ID_HEADER,
    ComplianceCheckResult,
    ComplianceFinding,
    ComplianceReport,
    ComplianceSummary,
    ParsedOpenApiOperation,
    ParsedOpenApiSpec,
    ResolvedAuthDirective,
    TranslatorConstraints,
    TranslatorOutput,
)

_HTTP_KEYWORD_RE = re.compile(
    r"^\s*(?:\[Teardown\]\s+|[$@&%]\{[^}]+\}\s*=?\s+)?"
    r"(GET On Session|POST On Session|PUT On Session|PATCH On Session|DELETE On Session|"
    r"HEAD On Session|OPTIONS On Session|Create Client Cert Session|Create Session|"
    r"GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)(?=\s{2,}|\t+|$)(.*)$",
    re.IGNORECASE,
)

_ROBOT_CONTROL_TOKENS: frozenset[str] = frozenset(
    {
        "FOR",
        "IN",
        "IN RANGE",
        "IN ENUMERATE",
        "IN ZIP",
        "END",
        "IF",
        "ELSE",
        "ELSE IF",
        "TRY",
        "EXCEPT",
        "FINALLY",
        "WHILE",
        "RETURN",
        "BREAK",
        "CONTINUE",
    }
)

_BLOCKED_KEYWORD_SET: frozenset[str] = frozenset(k.lower() for k in KEREVAL_BLOCKED_KEYWORDS)
_STANDARD_CONTENT_HEADERS: frozenset[str] = frozenset({"content-type", "accept"})
_AUTH_HEADERS: frozenset[str] = frozenset(
    {"authorization", "proxy-authorization", "cookie", "x-api-key"}
)
_TEST_RUN_ID_HEADER_LOWER: str = KEREVAL_TEST_RUN_ID_HEADER.lower()


@dataclass
class NumberedLine:
    line_number: int
    text: str


@dataclass
class ParsedRobotStructure:
    has_settings_section: bool = False
    has_test_cases_section: bool = False
    has_test_template: bool = False
    settings_lines: list[NumberedLine] = field(default_factory=list)
    settings_teardown_lines: list[NumberedLine] = field(default_factory=list)
    variables_lines: list[NumberedLine] = field(default_factory=list)
    test_case_header_lines: list[NumberedLine] = field(default_factory=list)
    test_case_tag_lines: list[NumberedLine] = field(default_factory=list)
    test_case_teardown_lines: list[NumberedLine] = field(default_factory=list)
    test_case_step_lines: list[NumberedLine] = field(default_factory=list)
    keywords_lines: list[NumberedLine] = field(default_factory=list)
    user_keyword_bodies: dict[str, list[NumberedLine]] = field(default_factory=dict)
    body_lines: list[NumberedLine] = field(default_factory=list)
    all_structured_lines: list[NumberedLine] = field(default_factory=list)

    @property
    def has_executable_test_structure(self) -> bool:
        return (
            self.has_test_cases_section
            and len(self.test_case_header_lines) > 0
            and (len(self.test_case_step_lines) > 0 or (self.has_test_template and len(self.keywords_lines) > 0))
        )


@dataclass
class ExtractedRobotHttpCall:
    method: str
    session_alias: str | None
    raw_url_arg: str
    resolved_url_arg: str
    path: str | None
    raw_line: str
    line_number: int
    args: list[str] = field(default_factory=list)


def _strip_inline_robot_comment(line: str) -> str:
    trimmed = line.strip()
    if trimmed.startswith("#"):
        return ""
    match = re.match(r"^(.*?)(?:\s{2,}|\t+)#.*$", line)
    return match.group(1) if match else line


def parse_robot_structure(robot_code: str) -> ParsedRobotStructure:
    """Parse Robot Framework sections, headers, tags, teardowns, steps, and user keywords."""
    structure = ParsedRobotStructure()
    current_section = ""
    current_keyword_name: str | None = None

    for idx, raw_line in enumerate(robot_code.splitlines()):
        line_number = idx + 1
        trimmed = raw_line.strip()
        if not trimmed or trimmed.startswith("#"):
            continue

        if re.match(r"^\*\*\*\s+.+\s+\*\*\*$", trimmed):
            current_section = trimmed.replace("*", "").strip().lower()
            current_keyword_name = None
            if current_section == "settings":
                structure.has_settings_section = True
            elif current_section in {"test cases", "tasks"}:
                structure.has_test_cases_section = True
            continue

        cleaned = _strip_inline_robot_comment(raw_line)
        if not cleaned.strip():
            continue

        entry = NumberedLine(line_number=line_number, text=cleaned)

        if current_section == "settings":
            structure.settings_lines.append(entry)
            structure.all_structured_lines.append(entry)
            if re.match(r"^(?:Test|Suite)\s+Teardown\b", cleaned.strip(), re.IGNORECASE):
                structure.settings_teardown_lines.append(entry)
            if re.match(r"^Test\s+Template\b", cleaned.strip(), re.IGNORECASE):
                structure.has_test_template = True
        elif current_section == "variables":
            structure.variables_lines.append(entry)
            structure.all_structured_lines.append(entry)
        elif current_section in {"test cases", "tasks"}:
            structure.body_lines.append(entry)
            structure.all_structured_lines.append(entry)
            is_indented = raw_line.startswith((" ", "\t"))
            if not is_indented:
                structure.test_case_header_lines.append(entry)
            else:
                inner = cleaned.strip()
                if re.match(r"^\[Tags\]", inner, re.IGNORECASE):
                    structure.test_case_tag_lines.append(entry)
                elif re.match(r"^\[Teardown\]", inner, re.IGNORECASE):
                    structure.test_case_teardown_lines.append(entry)
                elif not re.match(r"^\[.+\]", inner):
                    structure.test_case_step_lines.append(entry)
        elif current_section == "keywords":
            structure.keywords_lines.append(entry)
            structure.body_lines.append(entry)
            structure.all_structured_lines.append(entry)
            is_indented = raw_line.startswith((" ", "\t"))
            if not is_indented:
                current_keyword_name = cleaned.strip().lower()
                structure.user_keyword_bodies.setdefault(current_keyword_name, [])
            elif current_keyword_name is not None:
                structure.user_keyword_bodies[current_keyword_name].append(entry)

    return structure


def _normalize_library_name(raw_import: str) -> str:
    unquoted = raw_import.strip().strip("'\"")
    parts = re.split(r"[\\/]", unquoted)
    return parts[-1] or unquoted


def _extract_imported_entries(
    structure: ParsedRobotStructure,
) -> tuple[list[tuple[str, int, str]], list[tuple[str, int, str]]]:
    """Return (library_entries, forbidden_resource_or_variables_entries)."""
    libraries: list[tuple[str, int, str]] = []
    other_imports: list[tuple[str, int, str]] = []

    for entry in structure.settings_lines:
        tokens = re.split(r"\s{2,}|\t+", entry.text.strip())
        if len(tokens) < 2:
            continue
        directive = tokens[0].lower()
        if directive == "library":
            libraries.append((_normalize_library_name(tokens[1]), entry.line_number, entry.text.strip()))
        elif directive in {"resource", "variables"}:
            other_imports.append((f"{tokens[0]} {tokens[1]}", entry.line_number, entry.text.strip()))

    return libraries, other_imports


def _extract_used_keyword_entries(structure: ParsedRobotStructure) -> list[tuple[str, int, str]]:
    entries: list[tuple[str, int, str]] = []
    lines = [
        *structure.test_case_step_lines,
        *structure.keywords_lines,
        *structure.test_case_teardown_lines,
        *structure.settings_teardown_lines,
    ]

    for entry in lines:
        trimmed = entry.text.strip()
        if not trimmed or trimmed.startswith("#"):
            continue
        tokens = [t.strip() for t in re.split(r"\s{2,}|\t+", trimmed) if t.strip()]
        if not tokens:
            continue

        candidate = tokens[0]
        idx = 0
        if re.match(r"^(?:\[Teardown\]|Test Teardown|Suite Teardown)$", candidate, re.IGNORECASE):
            idx = 1
            candidate = tokens[1] if len(tokens) > 1 else ""
        elif re.match(r"^[$@&%]\{[^}]+\}\s*=?$", candidate):
            idx = 1
            candidate = tokens[1] if len(tokens) > 1 else ""

        if re.match(r"^Run Keyword (?:And Ignore Error|If|Unless)$", candidate, re.IGNORECASE):
            for offset in range(idx + 1, len(tokens)):
                tok = tokens[offset]
                if tok.upper() in {"ELSE", "ELSE IF"} or "=" in tok:
                    continue
                if tok and not tok.startswith("[") and tok.upper() not in _ROBOT_CONTROL_TOKENS:
                    entries.append((tok, entry.line_number, trimmed))
                    break

        if not candidate or candidate.startswith("[") or candidate.upper() in _ROBOT_CONTROL_TOKENS:
            continue
        entries.append((candidate, entry.line_number, trimmed))

    return entries


def _extract_gherkin_scenario_ids(gherkin: str) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    seen: set[str] = set()
    for idx, line in enumerate(gherkin.splitlines()):
        for match in re.finditer(r"(?:^|\s)@?(SCEN-[A-Za-z0-9_-]+)", line):
            scen_id = match.group(1)
            if scen_id and scen_id not in seen:
                seen.add(scen_id)
                found.append((scen_id, idx + 1))
    return found


def _extract_gherkin_priority_tags(gherkin: str) -> list[str]:
    priorities: list[str] = []
    for raw_line in gherkin.splitlines():
        trimmed = raw_line.strip()
        if not trimmed.startswith("@"):
            continue
        for match in re.finditer(r"@(P[1-3])\b", trimmed, re.IGNORECASE):
            tag = match.group(1).upper()
            if tag not in priorities:
                priorities.append(tag)
    return priorities


def extract_expected_gherkin_statuses(gherkin: str) -> list[str]:
    statuses: list[str] = []
    for line in gherkin.splitlines():
        trimmed = line.strip()
        if not re.match(r"^(?:Then|And|But|Alors|Et|Mais)\b", trimmed, re.IGNORECASE):
            continue
        if not re.search(r"(?:status|statut|code\s+http|http\s+code|http\s+status)", trimmed, re.IGNORECASE):
            continue
        for match in re.finditer(r"\b([2-5]\d{2})\b", trimmed):
            code = match.group(1)
            if code not in statuses:
                statuses.append(code)
    return statuses


def extract_asserted_status_tokens(executable_code: str) -> list[str]:
    asserted: list[str] = []

    def _add(val: str) -> None:
        cleaned = val.strip().strip("'\"")
        if cleaned and cleaned not in asserted:
            asserted.append(cleaned)

    for match in re.finditer(r"expected_status\s*=\s*([^\s]+)", executable_code, re.IGNORECASE):
        if match.group(1).lower() != "any":
            _add(match.group(1))

    for match in re.finditer(r"\bStatus Should Be(?:\s{2,}|\t+)([^\s]+)", executable_code, re.IGNORECASE):
        _add(match.group(1))

    for match in re.finditer(
        r"\bShould Be (?:Equal(?: As (?:Integers|Strings))?)(?:\s{2,}|\t+)\$\{[^}]*\.status_code\}(?:\s{2,}|\t+)([^\s]+)",
        executable_code,
        re.IGNORECASE,
    ):
        _add(match.group(1))

    for match in re.finditer(r"\$\{[^}]*\.status_code\}\s*==\s*([2-5]\d{2})\b", executable_code, re.IGNORECASE):
        _add(match.group(1))

    return asserted


def _extract_url_variable_definitions(structure: ParsedRobotStructure) -> dict[str, str]:
    var_map: dict[str, str] = {}

    for entry in structure.variables_lines:
        tokens = re.split(r"\s{2,}|\t+", entry.text.strip())
        if len(tokens) >= 2 and re.match(r"^\$\{[^}]+\}$", tokens[0]):
            var_map[tokens[0]] = tokens[1]

    for entry in [*structure.test_case_step_lines, *structure.keywords_lines]:
        tokens = re.split(r"\s{2,}|\t+", entry.text.strip())
        if not tokens:
            continue
        assign_match = re.match(r"^(\$\{[^}]+\})\s*=?$", tokens[0])
        if not assign_match or len(tokens) < 3:
            continue
        var_name = assign_match.group(1)
        kw = tokens[1].strip().lower()
        if kw == "set variable":
            var_map[var_name] = tokens[2]
        elif kw == "catenate":
            sep_none = any(re.match(r"^SEPARATOR=$", tok, re.IGNORECASE) for tok in tokens)
            parts = [tok for tok in tokens[2:] if not re.match(r"^SEPARATOR=", tok, re.IGNORECASE)]
            if parts:
                var_map[var_name] = ("" if sep_none else " ").join(parts)

    return var_map


def _resolve_simple_robot_variables(raw_arg: str, var_map: dict[str, str], base_url_var: str) -> str:
    current = raw_arg
    for _ in range(3):
        changed = False
        for var_name, var_val in var_map.items():
            if var_name == base_url_var:
                continue
            if var_name in current:
                current = current.replace(var_name, var_val)
                changed = True
        if not changed:
            break
    return current


def _unwrap_url_argument(raw_arg: str) -> str:
    trimmed = raw_arg.strip()
    named = re.match(r"^url\s*=\s*(.+)$", trimmed, re.IGNORECASE)
    val = named.group(1) if named else trimmed
    return val.strip().strip("'\"")


def _extract_named_or_positional_url_arg(args: list[str], is_on_session: bool) -> str:
    for arg in args:
        if re.match(r"^url\s*=", arg.strip(), re.IGNORECASE):
            return _unwrap_url_argument(arg)
    positional = [
        arg
        for arg in args
        if not re.match(
            r"^(?:headers|params|data|json|files|cookies|auth|timeout|expected_status|verify|allow_redirects)\s*=",
            arg.strip(),
            re.IGNORECASE,
        )
    ]
    if is_on_session:
        return _unwrap_url_argument(positional[1] if len(positional) > 1 else "")
    return _unwrap_url_argument(positional[0] if positional else "")


def _normalize_http_path_for_comparison(raw_url_arg: str, base_url_var: str) -> str | None:
    cleaned = _unwrap_url_argument(raw_url_arg)
    if not cleaned:
        return None
    if base_url_var and base_url_var in cleaned:
        cleaned = cleaned.replace(base_url_var, "")
    cleaned = re.sub(r"^https?://[^/]+", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.split("?")[0]
    if not cleaned:
        return "/"
    if not cleaned.startswith("/"):
        slash_idx = cleaned.find("/")
        if slash_idx == -1:
            return None
        cleaned = cleaned[slash_idx:]
    return cleaned or "/"


def _does_path_match_openapi(candidate_path: str, openapi_path: str) -> bool:
    if candidate_path == openapi_path:
        return True
    cand_segs = [s for s in candidate_path.split("/") if s]
    spec_segs = [s for s in openapi_path.split("/") if s]
    if len(cand_segs) != len(spec_segs):
        return False
    for spec_seg, cand_seg in zip(spec_segs, cand_segs):
        if spec_seg.startswith("{") and spec_seg.endswith("}"):
            continue
        if re.match(r"^\$\{[^}]+\}$", cand_seg):
            continue
        if spec_seg != cand_seg:
            return False
    return True


def extract_robot_http_calls(
    structure: ParsedRobotStructure,
    base_url_var: str,
) -> list[ExtractedRobotHttpCall]:
    var_map = _extract_url_variable_definitions(structure)
    calls: list[ExtractedRobotHttpCall] = []

    lines = [
        *structure.test_case_step_lines,
        *structure.keywords_lines,
        *structure.test_case_teardown_lines,
        *structure.settings_teardown_lines,
    ]

    for entry in lines:
        if not entry.text.startswith((" ", "\t")):
            continue
        match = _HTTP_KEYWORD_RE.match(entry.text)
        if not match:
            continue

        kw = match.group(1).upper()
        rest = match.group(2) or ""
        args = [tok for tok in re.split(r"\s{2,}|\t+", rest.strip()) if tok]

        if kw.startswith("CREATE "):
            alias = re.sub(r"^alias\s*=", "", args[0], flags=re.IGNORECASE).strip() if args else None
            raw_url = _extract_named_or_positional_url_arg(args, True)
            resolved_url = _resolve_simple_robot_variables(raw_url, var_map, base_url_var)
            calls.append(
                ExtractedRobotHttpCall(
                    method="SESSION",
                    session_alias=alias or None,
                    raw_url_arg=raw_url,
                    resolved_url_arg=resolved_url,
                    path=None,
                    raw_line=entry.text.strip(),
                    line_number=entry.line_number,
                    args=args,
                )
            )
            continue

        is_on_session = "ON SESSION" in kw
        method = kw.replace(" ON SESSION", "").strip()
        session_alias = (
            re.sub(r"^alias\s*=", "", args[0], flags=re.IGNORECASE).strip()
            if is_on_session and args
            else None
        )
        raw_url = _extract_named_or_positional_url_arg(args, is_on_session)
        resolved_url = _resolve_simple_robot_variables(raw_url, var_map, base_url_var)
        extracted_path = _normalize_http_path_for_comparison(resolved_url, base_url_var)

        calls.append(
            ExtractedRobotHttpCall(
                method=method,
                session_alias=session_alias or None,
                raw_url_arg=raw_url,
                resolved_url_arg=resolved_url,
                path=extracted_path,
                raw_line=entry.text.strip(),
                line_number=entry.line_number,
                args=args,
            )
        )

    return calls


def _is_valid_ip_literal(candidate: str) -> bool:
    cleaned = candidate.strip()
    if cleaned.startswith("["):
        end_bracket = cleaned.find("]")
        if end_bracket == -1:
            return False
        host = cleaned[1:end_bracket]
    else:
        if cleaned.count(":") == 1:
            host = cleaned.split(":", 1)[0]
        else:
            host = cleaned
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _is_bare_domain_url(url_arg: str, base_url_var: str) -> bool:
    if not url_arg or base_url_var in url_arg:
        return False
    if re.match(r"^\$\{[^}]+\}", url_arg) or url_arg.startswith("/"):
        return False
    return bool(
        re.match(r"^(?:localhost|[a-z0-9-]+(?:\.[a-z0-9-]+)+)(?::\d+)?(?:\/|$)", url_arg, re.IGNORECASE)
    )


def _extract_dict_definitions(structure: ParsedRobotStructure) -> dict[str, list[tuple[str, int, str, str]]]:
    """Map Robot variable names (e.g. ${hdrs}, ${payload}) to [(key, line, snippet, raw_val_repr)]."""
    dicts_by_var: dict[str, list[tuple[str, int, str, str]]] = {}
    scan_lines = [
        *structure.variables_lines,
        *structure.test_case_step_lines,
        *structure.keywords_lines,
        *structure.test_case_teardown_lines,
    ]
    for entry in scan_lines:
        trimmed = entry.text.strip()
        tokens = [t.strip() for t in re.split(r"\s{2,}|\t+", trimmed) if t.strip()]
        if not tokens:
            continue
        assign_match = re.match(r"^(\$\{[^}]+\})\s*=?$", tokens[0])
        if assign_match and len(tokens) >= 2 and tokens[1].lower() in {"create dictionary", "set to dictionary"}:
            var_name = assign_match.group(1)
            pairs = tokens[2:] if tokens[1].lower() == "create dictionary" else tokens[3:]
            collected = dicts_by_var.get(var_name, []) if tokens[1].lower() == "set to dictionary" else []
            idx = 0
            while idx < len(pairs):
                tok = pairs[idx]
                if "=" in tok:
                    key, val = tok.split("=", 1)
                    clean_k = key.strip().strip("'\"")
                    if clean_k:
                        collected.append((clean_k, entry.line_number, trimmed, val.strip()))
                    idx += 1
                else:
                    clean_k = tok.strip().strip("'\"")
                    if clean_k and idx + 1 < len(pairs):
                        collected.append((clean_k, entry.line_number, trimmed, pairs[idx + 1].strip()))
                    idx += 2
            dicts_by_var[var_name] = collected
    return dicts_by_var


def _extract_robot_headers(structure: ParsedRobotStructure) -> list[tuple[str, int, str]]:
    """Extract HTTP header names passed via Create Dictionary / headers=... in Robot code."""
    headers: list[tuple[str, int, str]] = []
    dicts_by_var = _extract_dict_definitions(structure)

    scan_lines = [
        *structure.variables_lines,
        *structure.test_case_step_lines,
        *structure.keywords_lines,
        *structure.test_case_teardown_lines,
    ]

    for entry in scan_lines:
        trimmed = entry.text.strip()
        inline_match = re.search(r"\bheaders\s*=\s*(\{[^}]+\})", trimmed, re.IGNORECASE)
        if inline_match:
            for key_match in re.finditer(r"['\"]([A-Za-z0-9_-]+)['\"]\s*:", inline_match.group(1)):
                headers.append((key_match.group(1), entry.line_number, trimmed))

        var_match = re.search(r"\bheaders\s*=\s*(\$\{[^}]+\})", trimmed, re.IGNORECASE)
        if var_match:
            ref_var = var_match.group(1)
            if ref_var in dicts_by_var:
                for key, ln, sn, _ in dicts_by_var[ref_var]:
                    headers.append((key, ln, sn))

    for var_name, items in dicts_by_var.items():
        if re.search(r"hdr|header", var_name, re.IGNORECASE):
            for key, ln, sn, _ in items:
                item = (key, ln, sn)
                if item not in headers:
                    headers.append(item)

    return headers


def _extract_robot_json_payload_keys(structure: ParsedRobotStructure) -> list[tuple[str, int, str]]:
    """Extract top-level JSON requestBody keys passed via json=${var} or json={...}."""
    keys: list[tuple[str, int, str]] = []
    dicts_by_var = _extract_dict_definitions(structure)
    scan_lines = [*structure.test_case_step_lines, *structure.keywords_lines]

    for entry in scan_lines:
        trimmed = entry.text.strip()
        inline_match = re.search(r"\bjson\s*=\s*(\{[^}]+\})", trimmed, re.IGNORECASE)
        if inline_match:
            for key_match in re.finditer(r"['\"]([A-Za-z0-9_-]+)['\"]\s*:", inline_match.group(1)):
                keys.append((key_match.group(1), entry.line_number, trimmed))
        var_match = re.search(r"\bjson\s*=\s*(\$\{[^}]+\})", trimmed, re.IGNORECASE)
        if var_match:
            ref_var = var_match.group(1)
            if ref_var in dicts_by_var:
                for key, ln, sn, _ in dicts_by_var[ref_var]:
                    keys.append((key, ln, sn))
    return keys


def _extract_robot_cookies_and_query_params(
    structure: ParsedRobotStructure,
) -> tuple[list[tuple[str, int, str]], list[tuple[str, int, str]]]:
    cookies: list[tuple[str, int, str]] = []
    query_params: list[tuple[str, int, str]] = []
    dicts_by_var = _extract_dict_definitions(structure)
    scan_lines = [*structure.test_case_step_lines, *structure.keywords_lines]

    for entry in scan_lines:
        trimmed = entry.text.strip()
        cookie_var = re.search(r"\bcookies\s*=\s*(\$\{[^}]+\})", trimmed, re.IGNORECASE)
        if cookie_var and cookie_var.group(1) in dicts_by_var:
            for key, ln, sn, _ in dicts_by_var[cookie_var.group(1)]:
                cookies.append((key, ln, sn))
        cookie_inline = re.search(r"\bcookies\s*=\s*(\{[^}]+\})", trimmed, re.IGNORECASE)
        if cookie_inline:
            for km in re.finditer(r"['\"]([A-Za-z0-9_-]+)['\"]\s*:", cookie_inline.group(1)):
                cookies.append((km.group(1), entry.line_number, trimmed))

        params_var = re.search(r"\bparams\s*=\s*(\$\{[^}]+\})", trimmed, re.IGNORECASE)
        if params_var and params_var.group(1) in dicts_by_var:
            for key, ln, sn, _ in dicts_by_var[params_var.group(1)]:
                query_params.append((key, ln, sn))
        params_inline = re.search(r"\bparams\s*=\s*(\{[^}]+\})", trimmed, re.IGNORECASE)
        if params_inline:
            for km in re.finditer(r"['\"]([A-Za-z0-9_-]+)['\"]\s*:", params_inline.group(1)):
                query_params.append((km.group(1), entry.line_number, trimmed))

    # Also capture query keys in URL query strings (?foo=bar&baz=1)
    for entry in scan_lines:
        for qm in re.finditer(r"[?&]([A-Za-z0-9_.-]+)=", entry.text):
            query_params.append((qm.group(1), entry.line_number, entry.text.strip()))

    return cookies, query_params


def inject_test_run_id_header(
    robot_code: str,
    *,
    test_run_id: str | None = None,
    test_run_id_var: str = "${KEREVAL_TEST_RUN_ID}",
) -> str:
    """Deterministically ensure X-Kereval-Test-Run-ID is attached to every HTTP request/session (EF-GEN-23).

    Does not alter Authorization or business headers and never invokes Gemini.
    """
    if not robot_code.strip():
        return robot_code

    header_val = test_run_id.strip() if test_run_id and test_run_id.strip() else test_run_id_var
    lines = robot_code.splitlines()

    # Step 1: Append X-Kereval-Test-Run-ID to existing header dictionaries created via Create Dictionary
    structure = parse_robot_structure(robot_code)
    dicts = _extract_dict_definitions(structure)
    updated_lines = list(lines)
    header_vars_with_run_id: set[str] = set()
    for var_name, items in dicts.items():
        if re.search(r"hdr|header", var_name, re.IGNORECASE):
            already_has = any(k.lower() == _TEST_RUN_ID_HEADER_LOWER for k, _, _, _ in items)
            if already_has:
                header_vars_with_run_id.add(var_name)
                continue
            for idx, line in enumerate(updated_lines):
                if re.match(rf"^\s*{re.escape(var_name)}\s*=?\s+Create Dictionary\b", line, re.IGNORECASE):
                    updated_lines[idx] = f"{line}    {KEREVAL_TEST_RUN_ID_HEADER}={header_val}"
                    header_vars_with_run_id.add(var_name)

    # Identify session aliases whose Create Session already attaches a headers dict with X-Kereval-Test-Run-ID
    session_aliases_with_run_id: set[str] = set()
    for line in updated_lines:
        m = _HTTP_KEYWORD_RE.match(line)
        if m and m.group(1).upper().startswith("CREATE "):
            rest = m.group(2) or ""
            args = [tok for tok in re.split(r"\s{2,}|\t+", rest.strip()) if tok]
            alias = re.sub(r"^alias\s*=", "", args[0], flags=re.IGNORECASE).strip() if args else ""
            hm = re.search(r"\bheaders\s*=\s*(\$\{[^}]+\})", line, re.IGNORECASE)
            if alias and (
                (hm and hm.group(1) in header_vars_with_run_id)
                or re.search(rf"\b{re.escape(KEREVAL_TEST_RUN_ID_HEADER)}\b", line, re.IGNORECASE)
            ):
                session_aliases_with_run_id.add(alias)

    # Step 2: Ensure any Create Session or HTTP call lacking headers= (and not on a covered session) receives it
    out_lines: list[str] = []
    in_exec_section = False
    defined_run_hdr_in_tc = False

    for line in updated_lines:
        trimmed = line.strip()
        if re.match(r"^\*\*\*\s+.+\s+\*\*\*$", trimmed):
            in_exec_section = trimmed.replace("*", "").strip().lower() in {"test cases", "tasks", "keywords"}
            out_lines.append(line)
            continue
        if in_exec_section and not line.startswith((" ", "\t")):
            defined_run_hdr_in_tc = False

        if in_exec_section and line.startswith((" ", "\t")):
            m = _HTTP_KEYWORD_RE.match(line)
            if m:
                kw = m.group(1).upper()
                has_headers_arg = bool(re.search(r"\bheaders\s*=", line, re.IGNORECASE))
                covered_by_session = False
                if "ON SESSION" in kw:
                    rest = m.group(2) or ""
                    args = [tok for tok in re.split(r"\s{2,}|\t+", rest.strip()) if tok]
                    alias = re.sub(r"^alias\s*=", "", args[0], flags=re.IGNORECASE).strip() if args else ""
                    covered_by_session = alias in session_aliases_with_run_id

                if not has_headers_arg and not covered_by_session:
                    if trimmed.startswith("[Teardown]"):
                        # Keep single-line [Teardown] valid without prepending a step after it
                        if defined_run_hdr_in_tc:
                            out_lines.append(f"{line}    headers=${{_kereval_run_hdrs}}")
                        else:
                            out_lines.append(
                                f"{line}    headers={{'{KEREVAL_TEST_RUN_ID_HEADER}': '{header_val}'}}"
                            )
                        continue
                    indent_match = re.match(r"^(\s+)", line)
                    indent = indent_match.group(1) if indent_match else "    "
                    if not defined_run_hdr_in_tc:
                        out_lines.append(
                            f"{indent}${{_kereval_run_hdrs}}=    Create Dictionary    {KEREVAL_TEST_RUN_ID_HEADER}={header_val}"
                        )
                        defined_run_hdr_in_tc = True
                    out_lines.append(f"{line}    headers=${{_kereval_run_hdrs}}")
                    if kw.startswith("CREATE "):
                        rest = m.group(2) or ""
                        args = [tok for tok in re.split(r"\s{2,}|\t+", rest.strip()) if tok]
                        alias = re.sub(r"^alias\s*=", "", args[0], flags=re.IGNORECASE).strip() if args else ""
                        if alias:
                            session_aliases_with_run_id.add(alias)
                    continue
        out_lines.append(line)

    return "\n".join(out_lines) + ("\n" if robot_code.endswith("\n") else "")


def validate_teardown_for_resource_creation(
    *,
    gherkin: str,
    robot_code: str,
    matched_operation: ParsedOpenApiOperation | None,
) -> tuple[bool, bool, str | None]:
    """Verify [Teardown] / Test Teardown executes a real HTTP DELETE for resource creation (EF-GEN-07 / R1).

    Returns (required, valid, error_message).
    """
    gherkin_creates_in_given = any(
        re.match(r"^\s*(?:Given|Soit|Étant donné|Etant donne)\b", line, re.IGNORECASE)
        and re.search(
            r"\b(?:creat(?:e|ed|es|ing)?|prépar(?:er|é|e)?|crée(?:r|z|s)?|créé(?:e|s)?|ajout(?:er|é|e)?|enregistr(?:er|é|e)?)\b",
            line,
            re.IGNORECASE,
        )
        for line in gherkin.splitlines()
    )

    expected_gherkin_statuses = extract_expected_gherkin_statuses(gherkin)
    negative_only_scenario = bool(expected_gherkin_statuses) and all(
        not re.match(r"^20[01]$", s) for s in expected_gherkin_statuses
    )

    is_post_creation = (
        matched_operation is not None
        and matched_operation.method == "POST"
        and any(re.match(r"^20[01]$", s) for s in matched_operation.statuses)
        and not negative_only_scenario
    )

    required = bool(is_post_creation or gherkin_creates_in_given)
    if not required:
        return False, True, None

    structure = parse_robot_structure(robot_code)
    teardown_lines = [*structure.test_case_teardown_lines, *structure.settings_teardown_lines]
    if not teardown_lines:
        return (
            True,
            False,
            "ERR-GEN-003: Resource-creating scenario requires a [Teardown] or Test Teardown cleanup block (EF-GEN-07 / R1 / EF-GEN-18).",
        )

    lines_to_inspect: list[NumberedLine] = list(teardown_lines)
    for td_line in teardown_lines:
        tokens = [t.strip() for t in re.split(r"\s{2,}|\t+", td_line.text.strip()) if t.strip()]
        for tok in tokens[1:]:
            invoked_kw = tok.lower()
            if invoked_kw in structure.user_keyword_bodies:
                lines_to_inspect.extend(structure.user_keyword_bodies[invoked_kw])

    has_real_delete_http_call = any(
        re.search(
            r"(?:^|\s{2,}|\t+|\[Teardown\]\s+)(?:[$@&%]\{[^}]+\}\s*=?\s+)?DELETE(?:\s+On\s+Session)?(?=\s{2,}|\t+|$)",
            line.text,
            re.IGNORECASE,
        )
        for line in lines_to_inspect
    )
    if not has_real_delete_http_call:
        return (
            True,
            False,
            "ERR-GEN-003: Teardown block must invoke a real HTTP DELETE or DELETE On Session call (EF-GEN-07 / R1 / EF-GEN-18).",
        )

    return True, True, None


def run_kereval_compliance_checks(
    *,
    gherkin: str,
    parsed_openapi: ParsedOpenApiSpec,
    translator_output: TranslatorOutput,
    constraints: TranslatorConstraints,
    auth_directive: ResolvedAuthDirective | None = None,
) -> ComplianceReport:
    """Execute the 7 deterministic KEREVAL compliance checks on generated Robot code."""
    robot_code = translator_output.robot_code or ""
    has_robot_code = bool(robot_code.strip())
    structure = parse_robot_structure(robot_code) if has_robot_code else ParsedRobotStructure()

    imported_entries, forbidden_setting_imports = (
        _extract_imported_entries(structure) if has_robot_code else ([], [])
    )
    imported_libraries = list(dict.fromkeys(name for name, _, _ in imported_entries))
    used_keyword_entries = _extract_used_keyword_entries(structure) if has_robot_code else []
    used_keywords = list(dict.fromkeys(name for name, _, _ in used_keyword_entries))
    http_calls = extract_robot_http_calls(structure, constraints.base_url_var) if has_robot_code else []

    allowed_libs = set(KEREVAL_ALLOWED_LIBRARIES)
    if constraints.allow_schema_check:
        allowed_libs.add(KEREVAL_SCHEMA_MODULE)

    checks: list[ComplianceCheckResult] = []

    # 1. Unauthorized libraries, Resource/Variables imports & blocked keywords (EF-GEN-10 / EF-GEN-16 / R7)
    if not has_robot_code or (not structure.has_settings_section and not structure.has_executable_test_structure):
        checks.append(
            ComplianceCheckResult(
                id="unauthorized_libraries",
                execution_status="not_executed",
                outcome="not_run",
                coverage="full",
                severity="info",
                details=(
                    "No Robot Framework code available to inspect Settings imports."
                    if not has_robot_code
                    else "Robot Framework Settings/Test Cases structure not found; library inspection skipped."
                ),
            )
        )
    else:
        unauthorized_libs = [(n, ln, sn) for n, ln, sn in imported_entries if n not in allowed_libs]
        missing_requests = bool(http_calls) and "RequestsLibrary" not in imported_libraries
        blocked_kws = [(n, ln, sn) for n, ln, sn in used_keyword_entries if n.lower() in _BLOCKED_KEYWORD_SET]

        if unauthorized_libs or forbidden_setting_imports:
            combined = [*unauthorized_libs, *forbidden_setting_imports]
            checks.append(
                ComplianceCheckResult(
                    id="unauthorized_libraries",
                    execution_status="executed",
                    outcome="failed",
                    coverage="full",
                    severity="error",
                    details=f"Unauthorized library or resource import(s) detected: {', '.join(n for n, _, _ in combined)}.",
                    matched_items=[n for n, _, _ in combined],
                    findings=[ComplianceFinding(line=ln, snippet=sn, item=n) for n, ln, sn in combined],
                )
            )
        elif missing_requests:
            checks.append(
                ComplianceCheckResult(
                    id="unauthorized_libraries",
                    execution_status="executed",
                    outcome="failed",
                    coverage="full",
                    severity="error",
                    details='RequestsLibrary HTTP keywords are used without importing "Library    RequestsLibrary" in *** Settings ***.',
                    matched_items=["RequestsLibrary (missing import)"],
                    findings=[
                        ComplianceFinding(
                            line=http_calls[0].line_number,
                            snippet=http_calls[0].raw_line,
                            item="RequestsLibrary",
                        )
                    ],
                )
            )
        elif blocked_kws:
            checks.append(
                ComplianceCheckResult(
                    id="unauthorized_libraries",
                    execution_status="executed",
                    outcome="failed",
                    coverage="full",
                    severity="error",
                    details=f"Blocked or unsafe Robot Framework keyword(s) detected: {', '.join(n for n, _, _ in blocked_kws)} (EF-GEN-16).",
                    matched_items=[n for n, _, _ in blocked_kws],
                    findings=[ComplianceFinding(line=ln, snippet=sn, item=n) for n, ln, sn in blocked_kws],
                )
            )
        else:
            checks.append(
                ComplianceCheckResult(
                    id="unauthorized_libraries",
                    execution_status="executed",
                    outcome="passed",
                    coverage="full",
                    severity="info",
                    details=f"All imported libraries and keywords comply with the KEREVAL whitelist ({', '.join(imported_libraries) or 'BuiltIn implicit'}).",
                )
            )

    # 2. Presence of ${baseUrl} in HTTP calls (EF-GEN-20 / R4)
    session_calls = [c for c in http_calls if c.method == "SESSION"]
    request_calls = [c for c in http_calls if c.method != "SESSION"]

    if not has_robot_code or not structure.has_executable_test_structure:
        checks.append(
            ComplianceCheckResult(
                id="base_url_presence",
                execution_status="not_executed",
                outcome="not_run",
                coverage="partial",
                severity="info",
                details=(
                    "No Robot Framework code generated to verify base URL usage."
                    if not has_robot_code
                    else "No executable *** Test Cases *** block found to verify base URL usage."
                ),
            )
        )
    elif not request_calls and not session_calls:
        ref_line = (
            structure.test_case_step_lines[0].line_number
            if structure.test_case_step_lines
            else structure.test_case_header_lines[0].line_number
        )
        checks.append(
            ComplianceCheckResult(
                id="base_url_presence",
                execution_status="executed",
                outcome="failed",
                coverage="partial",
                severity="warning",
                details=f"No HTTP request keyword found to verify usage of {constraints.base_url_var}.",
                findings=[ComplianceFinding(line=ref_line, snippet=None, item=constraints.base_url_var)],
            )
        )
    else:
        valid_aliases: set[str] = set()
        base_violations: list[ComplianceFinding] = []
        for sess in session_calls:
            if constraints.base_url_var in sess.resolved_url_arg and sess.session_alias:
                valid_aliases.add(sess.session_alias)
            elif constraints.base_url_var not in sess.resolved_url_arg:
                base_violations.append(
                    ComplianceFinding(line=sess.line_number, snippet=sess.raw_line, item=constraints.base_url_var)
                )
        for req in request_calls:
            direct_base = constraints.base_url_var in req.resolved_url_arg
            via_session = bool(req.session_alias and req.session_alias in valid_aliases)
            if not direct_base and not via_session:
                base_violations.append(
                    ComplianceFinding(line=req.line_number, snippet=req.raw_line, item=constraints.base_url_var)
                )
        passed = not base_violations
        checks.append(
            ComplianceCheckResult(
                id="base_url_presence",
                execution_status="executed",
                outcome="passed" if passed else "failed",
                coverage="partial",
                severity="info" if passed else "error",
                details=(
                    f"Variable {constraints.base_url_var} verified across all HTTP request / session calls."
                    if passed
                    else f"HTTP request or session call missing {constraints.base_url_var}."
                ),
                findings=base_violations,
            )
        )

    # 3. Hardcoded URLs, IPv4, IPv6, localhost, and bare domain hosts (EF-GEN-20 / R4)
    if not has_robot_code or not structure.all_structured_lines:
        checks.append(
            ComplianceCheckResult(
                id="hardcoded_urls",
                execution_status="not_executed",
                outcome="not_run",
                coverage="partial",
                severity="info",
                details=(
                    "No Robot Framework code generated to scan for hardcoded URLs."
                    if not has_robot_code
                    else "No Robot Framework sections found to scan for hardcoded URLs."
                ),
            )
        )
    else:
        hardcoded_findings: list[ComplianceFinding] = []
        url_pattern = re.compile(
            r"(https?://[^\s'\"]+|\blocalhost(?::\d+)?(?:/[^\s'\"]*)?|\[[0-9a-fA-F:]+\](?::\d+)?|"
            r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b|"
            r"(?<![A-Za-z0-9_:])(?:[0-9a-fA-F]{0,4}:){2,}[0-9a-fA-F]{0,4}(?::\d+)?(?![A-Za-z0-9_:]))",
            re.IGNORECASE,
        )

        for entry in structure.all_structured_lines:
            if re.match(r"^\s*\[Documentation\]", entry.text, re.IGNORECASE):
                continue
            for match in url_pattern.finditer(entry.text):
                token = match.group(0)
                if re.match(r"^\d+\.\d+\.\d+\.\d+", token) or (
                    ":" in token and not token.lower().startswith(("http://", "https://", "localhost"))
                ):
                    if not _is_valid_ip_literal(token):
                        continue
                hardcoded_findings.append(
                    ComplianceFinding(line=entry.line_number, snippet=entry.text.strip(), item=token)
                )

        for call in http_calls:
            if _is_bare_domain_url(call.resolved_url_arg, constraints.base_url_var):
                if not any(f.line == call.line_number and f.item == call.resolved_url_arg for f in hardcoded_findings):
                    hardcoded_findings.append(
                        ComplianceFinding(line=call.line_number, snippet=call.raw_line, item=call.resolved_url_arg)
                    )

        passed = not hardcoded_findings
        checks.append(
            ComplianceCheckResult(
                id="hardcoded_urls",
                execution_status="executed",
                outcome="passed" if passed else "failed",
                coverage="partial",
                severity="info" if passed else "error",
                details=(
                    "No hardcoded URLs, IPv4/IPv6 addresses, localhost references, or bare domains found across Robot sections."
                    if passed
                    else f"Hardcoded URL/host(s) detected: {', '.join(f.item for f in hardcoded_findings)}."
                ),
                matched_items=[f.item for f in hardcoded_findings],
                findings=hardcoded_findings,
            )
        )

    # 4. HTTP status assertion presence & alignment with Gherkin (EF-GEN-08 / R9)
    executable_code = "\n".join(l.text for l in [*structure.test_case_step_lines, *structure.keywords_lines])
    asserted_status_tokens = extract_asserted_status_tokens(executable_code) if has_robot_code else []

    if not has_robot_code or not structure.has_executable_test_structure:
        checks.append(
            ComplianceCheckResult(
                id="http_status_assertion",
                execution_status="not_executed",
                outcome="not_run",
                coverage="partial",
                severity="info",
                details=(
                    "No Robot Framework code generated to inspect HTTP status assertions."
                    if not has_robot_code
                    else "No executable *** Test Cases *** block found to inspect HTTP status assertions."
                ),
            )
        )
    else:
        has_req_successful = bool(re.search(r"\bRequest Should Be Successful\b", executable_code, re.IGNORECASE))
        has_status_assertion = bool(asserted_status_tokens) or has_req_successful
        expected_from_gherkin = extract_expected_gherkin_statuses(gherkin)
        ref_line = (
            request_calls[0].line_number
            if request_calls
            else (
                structure.test_case_step_lines[0].line_number
                if structure.test_case_step_lines
                else structure.test_case_header_lines[0].line_number
            )
        )
        ref_snippet = (
            request_calls[0].raw_line
            if request_calls
            else (
                structure.test_case_step_lines[0].text.strip()
                if structure.test_case_step_lines
                else structure.test_case_header_lines[0].text.strip()
            )
        )

        if not has_status_assertion:
            checks.append(
                ComplianceCheckResult(
                    id="http_status_assertion",
                    execution_status="executed",
                    outcome="failed",
                    coverage="partial",
                    severity="error",
                    details="No explicit HTTP status code assertion detected in executable Robot steps.",
                    findings=[ComplianceFinding(line=ref_line, snippet=ref_snippet, item="status_assertion")],
                )
            )
        elif expected_from_gherkin and not all(code in asserted_status_tokens for code in expected_from_gherkin):
            missing = [code for code in expected_from_gherkin if code not in asserted_status_tokens]
            checks.append(
                ComplianceCheckResult(
                    id="http_status_assertion",
                    execution_status="executed",
                    outcome="failed",
                    coverage="partial",
                    severity="error",
                    details=f"Expected HTTP status {', '.join(missing)} from Gherkin scenario was not asserted in Robot steps.",
                    findings=[ComplianceFinding(line=ref_line, snippet=ref_snippet, item=f"HTTP {', '.join(missing)}")],
                )
            )
        else:
            checks.append(
                ComplianceCheckResult(
                    id="http_status_assertion",
                    execution_status="executed",
                    outcome="passed",
                    coverage="partial",
                    severity="info",
                    details="HTTP status assertion detected and aligned with scenario expectations.",
                )
            )

    # 5. Scenario ID preservation, priority tags, and 1-to-1 test case structure (EF-GEN-02 / EF-GEN-06 / P4 / R8)
    gherkin_ids = _extract_gherkin_scenario_ids(gherkin)
    gherkin_priorities = _extract_gherkin_priority_tags(gherkin)

    if not gherkin_ids:
        checks.append(
            ComplianceCheckResult(
                id="scenario_id_preserved",
                execution_status="not_executed",
                outcome="not_run",
                coverage="full",
                severity="info",
                details="No explicit SCEN-* identifier found in Gherkin input to verify.",
            )
        )
    elif not has_robot_code or not structure.has_executable_test_structure:
        in_json = any(translator_output.scenario_id == scen_id for scen_id, _ in gherkin_ids)
        checks.append(
            ComplianceCheckResult(
                id="scenario_id_preserved",
                execution_status="not_executed",
                outcome="not_run",
                coverage="full",
                severity="info",
                details=(
                    f"Scenario ID ({', '.join(s for s, _ in gherkin_ids)}) kept in JSON metadata; Robot code check skipped because no executable test case was generated."
                    if in_json
                    else "Robot test case is absent; scenario ID preservation in .robot could not be executed."
                ),
            )
        )
    else:
        header_surface = "\n".join(l.text for l in structure.test_case_header_lines)
        tag_surface = "\n".join(l.text for l in structure.test_case_tag_lines)
        settings_tag_surface = "\n".join(
            l.text for l in structure.settings_lines if re.match(r"^(?:Force|Test)\s+Tags\b", l.text.strip(), re.IGNORECASE)
        )
        metadata_surface = f"{header_surface}\n{tag_surface}\n{settings_tag_surface}"
        combined_tags = f"{tag_surface}\n{settings_tag_surface}"

        missing_ids = [
            (sid, ln)
            for sid, ln in gherkin_ids
            if sid not in metadata_surface or translator_output.scenario_id != sid
        ]
        missing_priorities = [
            prio for prio in gherkin_priorities if not re.search(rf"\b{prio}\b", combined_tags, re.IGNORECASE)
        ]
        has_single_test_case = len(structure.test_case_header_lines) == 1 or (
            constraints.allow_data_driven and structure.has_test_template
        )

        if missing_ids:
            checks.append(
                ComplianceCheckResult(
                    id="scenario_id_preserved",
                    execution_status="executed",
                    outcome="failed",
                    coverage="full",
                    severity="error",
                    details=f"Scenario ID mismatch or missing in Robot test case / [Tags] / scenario_id: {', '.join(s for s, _ in missing_ids)}.",
                    matched_items=[s for s, _ in missing_ids],
                    findings=[
                        ComplianceFinding(
                            line=structure.test_case_header_lines[0].line_number,
                            snippet=f"Expected {sid} in [Tags], test case name, and scenario_id",
                            item=sid,
                        )
                        for sid, _ in missing_ids
                    ],
                )
            )
        elif missing_priorities:
            tag_line = (
                structure.test_case_tag_lines[0]
                if structure.test_case_tag_lines
                else structure.test_case_header_lines[0]
            )
            checks.append(
                ComplianceCheckResult(
                    id="scenario_id_preserved",
                    execution_status="executed",
                    outcome="failed",
                    coverage="full",
                    severity="error",
                    details=f"Gherkin priority tag(s) {', '.join(missing_priorities)} missing from Robot [Tags] (R8).",
                    matched_items=missing_priorities,
                    findings=[
                        ComplianceFinding(
                            line=tag_line.line_number,
                            snippet=tag_line.text.strip(),
                            item=", ".join(missing_priorities),
                        )
                    ],
                )
            )
        elif not has_single_test_case:
            checks.append(
                ComplianceCheckResult(
                    id="scenario_id_preserved",
                    execution_status="executed",
                    outcome="failed",
                    coverage="full",
                    severity="error",
                    details=f"Expected exactly 1 Robot test case for 1 Gherkin scenario (EF-GEN-06), found {len(structure.test_case_header_lines)}.",
                    matched_items=[l.text.strip() for l in structure.test_case_header_lines],
                    findings=[
                        ComplianceFinding(
                            line=structure.test_case_header_lines[1].line_number,
                            snippet=structure.test_case_header_lines[1].text.strip(),
                            item="multiple_test_cases",
                        )
                    ],
                )
            )
        else:
            prio_suffix = f" and priority tags ({', '.join(gherkin_priorities)})" if gherkin_priorities else ""
            checks.append(
                ComplianceCheckResult(
                    id="scenario_id_preserved",
                    execution_status="executed",
                    outcome="passed",
                    coverage="full",
                    severity="info",
                    details=f"Scenario ID ({', '.join(s for s, _ in gherkin_ids)}){prio_suffix} preserved in 1-to-1 Robot test case.",
                )
            )

    # 6. Consistency with OpenAPI: method, path, status, headers, auth Mode A/B, body fields & X-Kereval-Test-Run-ID
    if not parsed_openapi.valid or not has_robot_code or not structure.has_executable_test_structure:
        checks.append(
            ComplianceCheckResult(
                id="openapi_method_path_match",
                execution_status="not_executed",
                outcome="not_run",
                coverage="partial",
                severity="info",
                details=(
                    "OpenAPI specification could not be parsed; endpoint consistency check skipped."
                    if not parsed_openapi.valid
                    else "No executable Robot Framework test case available to verify against OpenAPI."
                ),
            )
        )
    elif not request_calls:
        ref_line = (
            structure.test_case_step_lines[0].line_number
            if structure.test_case_step_lines
            else structure.test_case_header_lines[0].line_number
        )
        checks.append(
            ComplianceCheckResult(
                id="openapi_method_path_match",
                execution_status="executed",
                outcome="indeterminate",
                coverage="partial",
                severity="warning",
                details="Could not statically extract an HTTP request call from generated Robot steps.",
                findings=[ComplianceFinding(line=ref_line, snippet=None, item="HTTP call")],
            )
        )
    else:
        unresolved = [c for c in request_calls if not c.path]
        matched_ops_by_call: list[tuple[ExtractedRobotHttpCall, ParsedOpenApiOperation]] = []
        mismatched: list[ExtractedRobotHttpCall] = []

        for call in request_calls:
            if not call.path:
                continue
            found_op = next(
                (
                    op
                    for op in parsed_openapi.operations
                    if op.method == call.method.upper() and _does_path_match_openapi(call.path, op.path)
                ),
                None,
            )
            if found_op is not None:
                matched_ops_by_call.append((call, found_op))
            else:
                mismatched.append(call)

        numeric_statuses = [s for s in asserted_status_tokens if re.match(r"^[2-5]\d{2}$", s)]
        undeclared_statuses = (
            [
                code
                for code in numeric_statuses
                if not any(
                    not op.statuses or "default" in op.statuses or code in op.statuses
                    for _, op in matched_ops_by_call
                )
            ]
            if not mismatched and matched_ops_by_call
            else []
        )

        # Gather all declared header/cookie/query names across matched OpenAPI ops & securitySchemes
        robot_headers = _extract_robot_headers(structure)
        robot_cookies, _robot_query_params = _extract_robot_cookies_and_query_params(structure)

        declared_headers_lower = {
            p.name.lower()
            for _, op in matched_ops_by_call
            for p in op.parameters
            if p.location == "header"
        }
        any_security = any(bool(op.security_requirements) for _, op in matched_ops_by_call)
        allowed_auth_headers_lower = (
            {h.lower() for h in auth_directive.expected_auth_headers}
            if auth_directive is not None and constraints.allow_auth and not auth_directive.error
            else set()
        )
        known_scheme_headers_lower = {
            s.param_name.lower()
            for s in parsed_openapi.security_schemes_catalog.values()
            if s.scheme_type == "apiKey" and s.param_in == "header" and s.param_name
        }

        undeclared_headers: list[tuple[str, int, str]] = []
        if matched_ops_by_call and robot_headers:
            for header_name, ln, sn in robot_headers:
                h_lower = header_name.lower()
                if h_lower == _TEST_RUN_ID_HEADER_LOWER:
                    continue  # EF-GEN-23 technical header exception
                if h_lower in _STANDARD_CONTENT_HEADERS:
                    continue
                if h_lower in declared_headers_lower:
                    continue
                if h_lower in _AUTH_HEADERS or h_lower in known_scheme_headers_lower:
                    if not constraints.allow_auth:
                        undeclared_headers.append((header_name, ln, sn))
                    elif auth_directive is not None and allowed_auth_headers_lower:
                        if h_lower not in allowed_auth_headers_lower:
                            undeclared_headers.append((header_name, ln, sn))
                    elif not any_security:
                        undeclared_headers.append((header_name, ln, sn))
                    continue
                undeclared_headers.append((header_name, ln, sn))

        # Verify required non-auth headers declared in OpenAPI for matched ops
        present_headers_lower = {h.lower() for h, _, _ in robot_headers}
        missing_required_headers: list[str] = []
        for _, op in matched_ops_by_call:
            for param in op.parameters:
                if param.location == "header" and param.required and param.name.lower() not in present_headers_lower:
                    if param.name not in missing_required_headers:
                        missing_required_headers.append(param.name)

        # Verify requestBody JSON field invention on matched POST/PUT/PATCH ops (EF-GEN-09 / EF-GEN-14)
        invented_body_fields: list[tuple[str, int, str]] = []
        target_ops_with_body = [
            op
            for _, op in matched_ops_by_call
            if op.method in {"POST", "PUT", "PATCH"} and op.request_body_all_fields
        ]
        if target_ops_with_body:
            allowed_body_keys = {f for op in target_ops_with_body for f in op.request_body_all_fields}
            # Include login contract fields if Mode B login is present
            if auth_directive and auth_directive.login_contract:
                allowed_body_keys.update(auth_directive.login_contract.all_fields)
            for field_key, ln, sn in _extract_robot_json_payload_keys(structure):
                if field_key not in allowed_body_keys:
                    invented_body_fields.append((field_key, ln, sn))

        # Verify Auth Mode A / Mode B & Role Env Vars + X-Kereval-Test-Run-ID (EF-GEN-13, EF-GEN-15, EF-GEN-17, EF-GEN-23)
        auth_violations: list[str] = []
        if auth_directive is not None:
            if auth_directive.test_run_id_required:
                dicts_by_var = _extract_dict_definitions(structure)
                vars_with_run_id = {
                    vname
                    for vname, pairs in dicts_by_var.items()
                    if any(k.lower() == _TEST_RUN_ID_HEADER_LOWER for k, _, _, _ in pairs)
                }
                sessions_with_run_id = {
                    s.session_alias
                    for s in session_calls
                    if s.session_alias
                    and (
                        any(
                            re.search(rf"\bheaders\s*=\s*{re.escape(v)}\b", s.raw_line, re.IGNORECASE)
                            for v in vars_with_run_id
                        )
                        or re.search(rf"\b{re.escape(KEREVAL_TEST_RUN_ID_HEADER)}\b", s.raw_line, re.IGNORECASE)
                    )
                }
                missing_run_calls = [
                    req
                    for req in request_calls
                    if not (
                        (req.session_alias and req.session_alias in sessions_with_run_id)
                        or any(
                            re.search(rf"\bheaders\s*=\s*{re.escape(v)}\b", req.raw_line, re.IGNORECASE)
                            for v in vars_with_run_id
                        )
                        or re.search(rf"\b{re.escape(KEREVAL_TEST_RUN_ID_HEADER)}\b", req.raw_line, re.IGNORECASE)
                    )
                ]
                if missing_run_calls:
                    auth_violations.append(
                        f"EF-GEN-23: Missing mandatory {KEREVAL_TEST_RUN_ID_HEADER} header on HTTP request(s) at line(s) "
                        f"{', '.join(str(c.line_number) for c in missing_run_calls)}."
                    )

            if auth_directive.error:
                auth_violations.append(auth_directive.error)
            elif auth_directive.requires_auth:
                for hdr in auth_directive.expected_auth_headers:
                    if hdr.lower() not in present_headers_lower:
                        auth_violations.append(
                            f'EF-GEN-13: Missing required auth header "{hdr}" for role "{auth_directive.resolved_role}".'
                        )
                present_query_lower = {q.lower() for q, _, _ in _robot_query_params}
                for qp in auth_directive.expected_auth_query_params:
                    if qp.lower() not in present_query_lower:
                        auth_violations.append(
                            f'EF-GEN-13: Missing required auth query parameter "{qp}" for role "{auth_directive.resolved_role}".'
                        )
                present_cookies_lower = {c.lower() for c, _, _ in robot_cookies}
                for ck in auth_directive.expected_auth_cookies:
                    if ck.lower() not in present_cookies_lower and "cookie" not in present_headers_lower:
                        auth_violations.append(
                            f'EF-GEN-13: Missing required auth cookie "{ck}" for role "{auth_directive.resolved_role}".'
                        )
                for env_var in auth_directive.required_env_vars:
                    if f"%{{{env_var}}}" not in robot_code:
                        auth_violations.append(
                            f'EF-GEN-15: Robot code must reference environment variable "%{{{env_var}}}".'
                        )
                # Enforce role isolation (EF-GEN-17): editor must not reference admin-plus var and vice-versa
                if auth_directive.resolved_role == "editor" and "%{JWT_ADMIN_PLUS}" in robot_code:
                    auth_violations.append("EF-GEN-17: Editor scenario must not reference %{JWT_ADMIN_PLUS}.")
                elif auth_directive.resolved_role == "admin-plus" and "%{JWT_EDITOR}" in robot_code:
                    auth_violations.append("EF-GEN-17: Admin-plus scenario must not reference %{JWT_EDITOR}.")

                if auth_directive.auth_mode == "login_endpoint" and auth_directive.login_contract is not None:
                    lc = auth_directive.login_contract
                    has_login_call = any(
                        c.method == lc.method and c.path and _does_path_match_openapi(c.path, lc.path)
                        for c in request_calls
                    )
                    if not has_login_call:
                        auth_violations.append(
                            f'EF-GEN-13 (Mode B): Missing login call "{lc.method} {lc.path}".'
                        )
                    elif lc.token_field_path and lc.token_field_path.split(".")[-1] not in robot_code:
                        auth_violations.append(
                            f'EF-GEN-13 (Mode B): Token extraction must use documented OpenAPI field "{lc.token_field_path}".'
                        )

        if mismatched:
            checks.append(
                ComplianceCheckResult(
                    id="openapi_method_path_match",
                    execution_status="executed",
                    outcome="failed",
                    coverage="partial",
                    severity="error",
                    details=f"HTTP operation(s) not found in OpenAPI spec: {', '.join(f'{m.method} {m.path}' for m in mismatched)}.",
                    findings=[
                        ComplianceFinding(line=m.line_number, snippet=m.raw_line, item=f"{m.method} {m.path}")
                        for m in mismatched
                    ],
                )
            )
        elif undeclared_statuses:
            ref = matched_ops_by_call[0][0]
            checks.append(
                ComplianceCheckResult(
                    id="openapi_method_path_match",
                    execution_status="executed",
                    outcome="failed",
                    coverage="partial",
                    severity="error",
                    details=f"Asserted HTTP status {', '.join(undeclared_statuses)} is not declared in OpenAPI responses for the matched operation (EF-GEN-09 / EF-GEN-14).",
                    findings=[
                        ComplianceFinding(
                            line=ref.line_number,
                            snippet=ref.raw_line,
                            item=f"HTTP {', '.join(undeclared_statuses)}",
                        )
                    ],
                )
            )
        elif undeclared_headers:
            h_name, h_line, h_snip = undeclared_headers[0]
            checks.append(
                ComplianceCheckResult(
                    id="openapi_method_path_match",
                    execution_status="executed",
                    outcome="failed",
                    coverage="partial",
                    severity="error",
                    details=(
                        f"Header(s) {', '.join(h for h, _, _ in undeclared_headers)} used in Robot steps "
                        f"{'are prohibited in no-auth mode or ' if not constraints.allow_auth else ''}"
                        "not declared in OpenAPI parameters/securitySchemes (R5)."
                    ),
                    findings=[ComplianceFinding(line=h_line, snippet=h_snip, item=h_name)],
                )
            )
        elif missing_required_headers:
            ref = matched_ops_by_call[0][0]
            checks.append(
                ComplianceCheckResult(
                    id="openapi_method_path_match",
                    execution_status="executed",
                    outcome="failed",
                    coverage="partial",
                    severity="error",
                    details=f"Required OpenAPI header parameter(s) missing in Robot HTTP request: {', '.join(missing_required_headers)}.",
                    findings=[
                        ComplianceFinding(line=ref.line_number, snippet=ref.raw_line, item=missing_required_headers[0])
                    ],
                )
            )
        elif invented_body_fields:
            fk, fl, fs = invented_body_fields[0]
            checks.append(
                ComplianceCheckResult(
                    id="openapi_method_path_match",
                    execution_status="executed",
                    outcome="failed",
                    coverage="partial",
                    severity="error",
                    details=f"Undeclared requestBody field(s) invented outside OpenAPI schema: {', '.join(k for k, _, _ in invented_body_fields)} (EF-GEN-09 / EF-GEN-14).",
                    findings=[ComplianceFinding(line=fl, snippet=fs, item=fk)],
                )
            )
        elif auth_violations:
            ref = request_calls[0]
            checks.append(
                ComplianceCheckResult(
                    id="openapi_method_path_match",
                    execution_status="executed",
                    outcome="failed",
                    coverage="partial",
                    severity="error",
                    details=" ".join(auth_violations),
                    findings=[
                        ComplianceFinding(line=ref.line_number, snippet=ref.raw_line, item=auth_violations[0])
                    ],
                )
            )
        elif unresolved:
            checks.append(
                ComplianceCheckResult(
                    id="openapi_method_path_match",
                    execution_status="executed",
                    outcome="indeterminate",
                    coverage="partial",
                    severity="warning",
                    details="HTTP path uses dynamic variables and could only be partially verified.",
                    findings=[ComplianceFinding(line=u.line_number, snippet=u.raw_line, item=u.method) for u in unresolved],
                )
            )
        else:
            checks.append(
                ComplianceCheckResult(
                    id="openapi_method_path_match",
                    execution_status="executed",
                    outcome="passed",
                    coverage="partial",
                    severity="info",
                    details=f"Matched {', '.join(f'{c.method} {c.path}' for c in request_calls)} against parsed OpenAPI paths, statuses, headers, body schema, and auth directives.",
                )
            )

    # 7. Plaintext secrets heuristic across all Robot sections & assumptions (EF-GEN-15 / R2 / ENF-SEC-01)
    if not has_robot_code or not structure.all_structured_lines:
        checks.append(
            ComplianceCheckResult(
                id="plaintext_secrets",
                execution_status="not_executed",
                outcome="not_run",
                coverage="partial",
                severity="info",
                details=(
                    "No Robot Framework code generated to scan for literal secrets."
                    if not has_robot_code
                    else "No Robot Framework sections found to scan for literal secrets."
                ),
            )
        )
    else:
        secret_findings: list[ComplianceFinding] = []
        secret_patterns: list[tuple[str, re.Pattern[str]]] = [
            ("Bearer token", re.compile(r"\bBearer\s+(?!\$\{|%\{)[A-Za-z0-9._-]{8,}", re.IGNORECASE)),
            ("Basic auth credential", re.compile(r"\bBasic\s+(?!\$\{|%\{)[A-Za-z0-9+/=]{8,}", re.IGNORECASE)),
            ("JWT literal", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}")),
            (
                "Hardcoded secret assignment",
                re.compile(
                    r"\b(?:password|passwd|secret|api[_-]?key|x-api-key|access[_-]?token|auth[_-]?token)\s*[:=]\s*['\"]?(?!\$\{|%\{)[A-Za-z0-9._-]{6,}",
                    re.IGNORECASE,
                ),
            ),
            (
                "Hardcoded secret in JSON/dictionary",
                re.compile(
                    r"[\"']?(?:password|passwd|secret|api[_-]?key|x-api-key|access[_-]?token|auth[_-]?token)[\"']?(?:\s*:\s*[\"']|\s{2,}|\t+)(?!\$\{|%\{)[^\s\"']{6,}",
                    re.IGNORECASE,
                ),
            ),
            (
                "Hardcoded secret variable",
                re.compile(
                    r"^\s*\$\{[^}]*(?:PASSWORD|PASSWD|SECRET|API_KEY|ACCESS_TOKEN|AUTH_TOKEN|TOKEN)[^}]*\}(?:\s{2,}|\t+)(?!\$\{|%\{|Set Variable|Get Environment Variable)[A-Za-z0-9._-]{8,}",
                    re.IGNORECASE,
                ),
            ),
        ]

        for entry in structure.all_structured_lines:
            for label, regex in secret_patterns:
                if regex.search(entry.text):
                    secret_findings.append(
                        ComplianceFinding(line=entry.line_number, snippet=entry.text.strip(), item=label)
                    )

        for assumption in translator_output.assumptions:
            for label, regex in secret_patterns:
                if regex.search(assumption):
                    secret_findings.append(
                        ComplianceFinding(line=None, snippet=assumption, item=f"{label} (in assumptions)")
                    )

        unique_items = list(dict.fromkeys(f.item for f in secret_findings))
        passed = not secret_findings
        checks.append(
            ComplianceCheckResult(
                id="plaintext_secrets",
                execution_status="executed",
                outcome="passed" if passed else "failed",
                coverage="partial",
                severity="info" if passed else "error",
                details=(
                    "No obvious plaintext credentials matched lexical patterns (partial heuristic check only)."
                    if passed
                    else f"Potential plaintext secret pattern(s) detected: {', '.join(unique_items)}."
                ),
                matched_items=unique_items,
                findings=secret_findings,
            )
        )

    summary = ComplianceSummary(
        executed_count=sum(1 for c in checks if c.execution_status == "executed"),
        not_executed_count=sum(1 for c in checks if c.execution_status == "not_executed"),
        partial_coverage_count=sum(1 for c in checks if c.coverage == "partial"),
        failed_count=sum(1 for c in checks if c.outcome == "failed"),
    )

    return ComplianceReport(
        executed_at=datetime.now(timezone.utc).isoformat(),
        imported_libraries=imported_libraries,
        used_keywords=used_keywords,
        checks=checks,
        summary=summary,
    )
