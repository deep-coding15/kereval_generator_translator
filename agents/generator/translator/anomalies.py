from __future__ import annotations

import re

from agents.generator.translator.contracts import (
    AnomalyCounts,
    AnomalyReport,
    AnomalySourceFile,
    ComplianceCheckId,
    ComplianceReport,
    DetectedAnomaly,
    ParsedOpenApiSpec,
    TranslatorConstraints,
    TranslatorOutput,
    ValidationAcceptanceStatus,
)

_CHECK_RULE_MAP: dict[ComplianceCheckId, str] = {
    "unauthorized_libraries": "KEREVAL-RULE-01",
    "base_url_presence": "KEREVAL-RULE-02",
    "hardcoded_urls": "KEREVAL-RULE-03",
    "http_status_assertion": "KEREVAL-RULE-04",
    "scenario_id_preserved": "KEREVAL-RULE-05",
    "openapi_method_path_match": "KEREVAL-RULE-06",
    "plaintext_secrets": "KEREVAL-RULE-07",
}


def _find_gherkin_scenario_line(gherkin: str) -> int:
    for idx, line in enumerate(gherkin.splitlines()):
        if re.match(r"^\s*(?:Scenario(?: Outline| Template)?|Plan du scénario|Scénario)\s*:", line, re.IGNORECASE):
            return idx + 1
    return 1


def _get_line_snippet(text: str, line_num: int | None) -> str | None:
    if line_num is None or line_num <= 0:
        return None
    lines = text.splitlines()
    return lines[line_num - 1].strip() if line_num <= len(lines) else None


def _infer_openapi_filename(raw_openapi: str, parsed_openapi: ParsedOpenApiSpec) -> AnomalySourceFile:
    if parsed_openapi.format == "json" or raw_openapi.strip().startswith("{"):
        return "openapi.json"
    return "openapi.yaml"


def build_kereval_anomaly_report(
    *,
    gherkin: str,
    openapi: str,
    parsed_openapi: ParsedOpenApiSpec,
    translator_output: TranslatorOutput,
    compliance_report: ComplianceReport,
    constraints: TranslatorConstraints,
) -> AnomalyReport:
    """Build deterministic AnomalyReport from real OpenAPI, Translator, and compliance results."""
    anomalies: list[DetectedAnomaly] = []
    openapi_file = _infer_openapi_filename(openapi, parsed_openapi)

    if not parsed_openapi.valid:
        anomalies.append(
            DetectedAnomaly(
                id="ANOM-SPEC-001",
                severity="critical",
                nature="blocking_error",
                blocking=True,
                title="Spécification OpenAPI invalide",
                description=parsed_openapi.error
                or "La spécification OpenAPI ne respecte pas le format YAML/JSON 3.x attendu.",
                origin="openapi_parser",
                rule_id="KEREVAL-OPENAPI-01",
                file=openapi_file,
                line=parsed_openapi.error_line,
                code_snippet=None,
                recommendation='Corrigez la syntaxe YAML/JSON ainsi que les champs racines "openapi: 3.x" et "paths".',
                check_executed=True,
            )
        )

    if translator_output.status == "not_translated":
        scen_line = _find_gherkin_scenario_line(gherkin)
        anomalies.append(
            DetectedAnomaly(
                id="ANOM-TR-001",
                severity="major",
                nature="warning",
                blocking=False,
                title="Scénario non traduit (not_translated)",
                description=translator_output.unsupported_reason
                or "Le Traducteur a refusé la génération faute d'informations suffisantes dans les entrées.",
                origin="translator_status",
                rule_id="KEREVAL-TRANSLATOR-01",
                file="scenario.feature",
                line=scen_line,
                code_snippet=_get_line_snippet(gherkin, scen_line),
                recommendation="Complétez le scénario Gherkin ou la spécification OpenAPI (identifiant SCEN, route, méthode, statut ou schéma).",
                check_executed=True,
            )
        )

    for check in compliance_report.checks:
        rule_id = _CHECK_RULE_MAP[check.id]
        if check.execution_status == "not_executed":
            target_file: AnomalySourceFile = (
                openapi_file if check.id == "openapi_method_path_match" and not parsed_openapi.valid else "generated.robot"
            )
            anomalies.append(
                DetectedAnomaly(
                    id=f"ANOM-UNEX-{rule_id[-2:]}",
                    severity="info_warning",
                    nature="warning",
                    blocking=False,
                    title=f"Contrôle non exécuté ({rule_id})",
                    description=check.details,
                    origin="deterministic_compliance",
                    rule_id=rule_id,
                    file=target_file,
                    line=None,
                    code_snippet=None,
                    recommendation="Ce contrôle n'a pas été exécuté faute de code Robot ou de spécification exploitable ; ne pas le considérer comme validé.",
                    check_executed=False,
                )
            )
            continue

        first_finding = check.findings[0] if check.findings else None

        if check.outcome == "failed":
            if check.id == "unauthorized_libraries":
                anomalies.append(
                    DetectedAnomaly(
                        id="ANOM-LIB-001",
                        severity="critical",
                        nature="blocking_error",
                        blocking=True,
                        title="Bibliothèque ou mot-clé Robot Framework non autorisé",
                        description=check.details,
                        origin="deterministic_compliance",
                        rule_id=rule_id,
                        file="generated.robot",
                        line=first_finding.line if first_finding else None,
                        code_snippet=first_finding.snippet if first_finding else None,
                        recommendation="Limitez les imports aux bibliothèques autorisées et supprimez tout mot-clé interdit.",
                        check_executed=True,
                    )
                )
            elif check.id == "plaintext_secrets":
                anomalies.append(
                    DetectedAnomaly(
                        id="ANOM-SEC-001",
                        severity="critical",
                        nature="blocking_error",
                        blocking=True,
                        title="Secret potentiel en clair détecté",
                        description=check.details,
                        origin="deterministic_compliance",
                        rule_id=rule_id,
                        file="generated.robot",
                        line=first_finding.line if first_finding else None,
                        code_snippet=first_finding.snippet if first_finding else None,
                        recommendation="Supprimez tout secret littéral et utilisez les variables d'environnement ou données Data & Auth.",
                        check_executed=True,
                    )
                )
            elif check.id == "openapi_method_path_match":
                anomalies.append(
                    DetectedAnomaly(
                        id="ANOM-API-001",
                        severity="critical",
                        nature="blocking_error",
                        blocking=True,
                        title="Incohérence entre appel HTTP et spécification OpenAPI",
                        description=check.details,
                        origin="deterministic_compliance",
                        rule_id=rule_id,
                        file="generated.robot",
                        line=first_finding.line if first_finding else None,
                        code_snippet=first_finding.snippet if first_finding else None,
                        recommendation="Alignez méthode, route, statut et headers sur le contrat OpenAPI déclaré.",
                        check_executed=True,
                    )
                )
            elif check.id == "hardcoded_urls":
                anomalies.append(
                    DetectedAnomaly(
                        id="ANOM-URL-001",
                        severity="major",
                        nature="warning",
                        blocking=False,
                        title="URL ou hôte codé en dur détecté",
                        description=check.details,
                        origin="deterministic_compliance",
                        rule_id=rule_id,
                        file="generated.robot",
                        line=first_finding.line if first_finding else None,
                        code_snippet=first_finding.snippet if first_finding else None,
                        recommendation=f"Remplacez l'URL/IP fixe par {constraints.base_url_var} suivi du chemin relatif.",
                        check_executed=True,
                    )
                )
            elif check.id == "base_url_presence":
                anomalies.append(
                    DetectedAnomaly(
                        id="ANOM-BASE-001",
                        severity="major",
                        nature="warning",
                        blocking=False,
                        title=f"Variable {constraints.base_url_var} absente des appels HTTP",
                        description=check.details,
                        origin="deterministic_compliance",
                        rule_id=rule_id,
                        file="generated.robot",
                        line=first_finding.line if first_finding else None,
                        code_snippet=first_finding.snippet if first_finding else None,
                        recommendation=f"Référencez explicitement {constraints.base_url_var} dans chaque appel HTTP ou Create Session.",
                        check_executed=True,
                    )
                )
            elif check.id == "http_status_assertion":
                anomalies.append(
                    DetectedAnomaly(
                        id="ANOM-STAT-001",
                        severity="major",
                        nature="warning",
                        blocking=False,
                        title="Assertion sur le statut HTTP absente ou non conforme",
                        description=check.details,
                        origin="deterministic_compliance",
                        rule_id=rule_id,
                        file="generated.robot",
                        line=first_finding.line if first_finding else None,
                        code_snippet=first_finding.snippet if first_finding else None,
                        recommendation='Ajoutez expected_status=... sur l\'appel HTTP ou "Status Should Be".',
                        check_executed=True,
                    )
                )
            elif check.id == "scenario_id_preserved":
                anomalies.append(
                    DetectedAnomaly(
                        id="ANOM-ID-001",
                        severity="minor",
                        nature="warning",
                        blocking=False,
                        title="Identifiant, priorité ou cardinalité 1-1 non respectés",
                        description=check.details,
                        origin="deterministic_compliance",
                        rule_id=rule_id,
                        file="generated.robot",
                        line=first_finding.line if first_finding else None,
                        code_snippet=first_finding.snippet if first_finding else None,
                        recommendation="Conservez exactement SCEN-* et les tags @P1-@P3 dans un unique cas de test Robot.",
                        check_executed=True,
                    )
                )
        elif check.outcome == "indeterminate":
            anomalies.append(
                DetectedAnomaly(
                    id="ANOM-IND-06",
                    severity="minor",
                    nature="warning",
                    blocking=False,
                    title="Correspondance OpenAPI indéterminée (chemin dynamique)",
                    description=check.details,
                    origin="deterministic_compliance",
                    rule_id=rule_id,
                    file="generated.robot",
                    line=first_finding.line if first_finding else None,
                    code_snippet=first_finding.snippet if first_finding else None,
                    recommendation="Vérifiez que le chemin dynamique construit correspond bien à une route OpenAPI.",
                    check_executed=True,
                )
            )

    for idx, assumption in enumerate(translator_output.assumptions, start=1):
        anomalies.append(
            DetectedAnomaly(
                id=f"ANOM-ASSUMP-{idx:03d}",
                severity="info_warning",
                nature="info",
                blocking=False,
                title="Hypothèse de traduction à vérifier",
                description=assumption,
                origin="translator_assumption",
                rule_id="KEREVAL-ASSUMP",
                file="translator_output.json",
                line=None,
                code_snippet=None,
                recommendation="Confirmez que cette hypothèse correspond bien à l'environnement d'exécution KEREVAL attendu.",
                check_executed=True,
            )
        )

    counts = AnomalyCounts(
        critical=sum(1 for a in anomalies if a.severity == "critical"),
        major=sum(1 for a in anomalies if a.severity == "major"),
        minor=sum(1 for a in anomalies if a.severity == "minor"),
        info_warning=sum(1 for a in anomalies if a.severity == "info_warning"),
        total=len(anomalies),
    )

    if counts.critical > 0:
        validation_status: ValidationAcceptanceStatus = "rejected"
        validation_accepted = False
    elif translator_output.status == "not_translated" or compliance_report.summary.executed_count == 0:
        validation_status = "not_evaluated"
        validation_accepted = False
    else:
        validation_status = "accepted"
        validation_accepted = True

    return AnomalyReport(
        validation_status=validation_status,
        validation_accepted=validation_accepted,
        counts=counts,
        anomalies=anomalies,
    )
