import React, {useMemo, useState} from 'react';
import {
  AlertCircle,
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  Download,
  Info,
  MinusCircle,
  Sparkles,
  XCircle,
} from 'lucide-react';
import type {UiDictionary} from '../i18n/translations';
import type {
  AnomalyReport,
  ComplianceCheckResult,
  ComplianceReport,
  ParsedOpenApiSpec,
  TechnicalInfo,
  TranslatorOutput,
} from '../types/translator';
import {AnomaliesSection} from './AnomaliesSection';
import {RobotHighlighter} from './RobotHighlighter';

export type ResultsTab = 'robot' | 'json' | 'diagnostics' | 'technical';

interface ResultsPanelProps {
  t: UiDictionary;
  isTranslating: boolean;
  translatorOutput: TranslatorOutput | null;
  technicalInfo: TechnicalInfo | null;
  complianceReport: ComplianceReport | null;
  anomalyReport: AnomalyReport | null;
  parsedOpenApi: ParsedOpenApiSpec;
  apiError: string | null;
  activeTab: ResultsTab;
  onTabChange: (tab: ResultsTab) => void;
}

export function ResultsPanel({
  t,
  isTranslating,
  translatorOutput,
  technicalInfo,
  complianceReport,
  anomalyReport,
  parsedOpenApi,
  apiError,
  activeTab,
  onTabChange,
}: ResultsPanelProps) {
  const [copiedTarget, setCopiedTarget] = useState<'robot' | 'json' | null>(null);

  const formattedJson = useMemo(() => {
    if (!translatorOutput) return '';
    return JSON.stringify(translatorOutput, null, 2);
  }, [translatorOutput]);

  const handleCopy = async (kind: 'robot' | 'json') => {
    if (!translatorOutput) return;
    const text = kind === 'robot' ? translatorOutput.robot_code : formattedJson;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedTarget(kind);
      setTimeout(() => setCopiedTarget((prev) => (prev === kind ? null : prev)), 1800);
    } catch {
      // Clipboard blocked silently
    }
  };

  const handleDownload = (kind: 'robot' | 'json') => {
    if (!translatorOutput) return;
    const baseName = (translatorOutput.scenario_id || 'kereval_test').replace(/[^a-zA-Z0-9_-]/g, '_');
    const content = kind === 'robot' ? translatorOutput.robot_code : formattedJson;
    if (!content) return;
    const mimeType = kind === 'robot' ? 'text/plain;charset=utf-8' : 'application/json;charset=utf-8';
    const ext = kind === 'robot' ? 'robot' : 'json';

    const blob = new Blob([content], {type: mimeType});
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${baseName}.${ext}`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const renderStatusLine = () => {
    if (isTranslating) {
      return <span className="text-xs text-blue-400">{t.generatingButton}</span>;
    }
    if (apiError && !translatorOutput) {
      return (
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-red-400">
          <XCircle className="w-3.5 h-3.5" aria-hidden="true" />
          <span>{t.stateErrorTitle}</span>
        </span>
      );
    }
    if (!translatorOutput) return null;

    if (translatorOutput.status === 'translated') {
      return (
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-400">
          <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
          <span>{t.stateTranslated}</span>
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-amber-400">
        <AlertTriangle className="w-3.5 h-3.5" aria-hidden="true" />
        <span>{t.stateNotTranslated}</span>
      </span>
    );
  };

  const renderOutcomeMeta = (check: ComplianceCheckResult) => {
    if (check.execution_status === 'not_executed') {
      return {
        icon: <MinusCircle className="w-3.5 h-3.5 text-slate-500 shrink-0" aria-hidden="true" />,
        outcomeText: t.outcomeNotRun,
        outcomeClass: 'text-slate-400',
      };
    }
    if (check.outcome === 'passed') {
      return {
        icon: <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" aria-hidden="true" />,
        outcomeText: t.outcomePassed,
        outcomeClass: 'text-emerald-400',
      };
    }
    if (check.outcome === 'failed') {
      return {
        icon: <XCircle className="w-3.5 h-3.5 text-red-400 shrink-0" aria-hidden="true" />,
        outcomeText: t.outcomeFailed,
        outcomeClass: 'text-red-400',
      };
    }
    return {
      icon: <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" aria-hidden="true" />,
      outcomeText: t.outcomeIndeterminate,
      outcomeClass: 'text-amber-400',
    };
  };

  const renderSeverityLabel = (severity: ComplianceCheckResult['severity']) => {
    if (severity === 'error') return {label: t.severityError, cls: 'text-red-400'};
    if (severity === 'warning') return {label: t.severityWarning, cls: 'text-amber-400'};
    return {label: t.severityInfo, cls: 'text-sky-400'};
  };

  const hasComplianceIssues = Boolean(
    complianceReport &&
      (complianceReport.summary.failed_count > 0 ||
        complianceReport.checks.some((c) => c.outcome === 'indeterminate')),
  );

  return (
    <section className="flex flex-col bg-[#111827] border border-slate-800 rounded-lg overflow-hidden min-w-0 min-h-[540px]">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 border-b border-slate-800 bg-[#151e2e]">
        <div className="flex items-center gap-2.5 min-w-0">
          <h2 className="text-sm font-medium text-slate-100 whitespace-nowrap shrink-0">
            {t.resultsTitle}
          </h2>
          {renderStatusLine() && (
            <>
              <span className="text-slate-600 select-none" aria-hidden="true">
                ·
              </span>
              {renderStatusLine()}
            </>
          )}
          {translatorOutput && (
            <>
              <span className="text-slate-600 select-none hidden sm:inline" aria-hidden="true">
                ·
              </span>
              <span className="text-xs font-mono text-slate-300 truncate hidden sm:inline">
                {translatorOutput.scenario_id}
              </span>
            </>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            disabled={
              !translatorOutput ||
              (activeTab !== 'json' && !translatorOutput.robot_code.trim())
            }
            onClick={() => handleCopy(activeTab === 'json' ? 'json' : 'robot')}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium text-slate-300 hover:text-white bg-[#1e293b] hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed rounded transition-colors whitespace-nowrap shrink-0"
          >
            {copiedTarget ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                <span>{t.copiedLabel}</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{t.copyLabel}</span>
              </>
            )}
          </button>

          <button
            type="button"
            disabled={!translatorOutput || !translatorOutput.robot_code.trim()}
            onClick={() => handleDownload('robot')}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium text-slate-300 hover:text-white bg-[#1e293b] hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed rounded transition-colors whitespace-nowrap shrink-0"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{t.downloadRobot}</span>
          </button>

          <button
            type="button"
            disabled={!translatorOutput}
            onClick={() => handleDownload('json')}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium text-slate-300 hover:text-white bg-[#1e293b] hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed rounded transition-colors whitespace-nowrap shrink-0"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{t.downloadJson}</span>
          </button>
        </div>
      </div>

      {/* 4 Tabs */}
      <div className="px-4 py-2 border-b border-slate-800 bg-[#0f1626] overflow-x-auto">
        <div className="inline-flex items-center gap-1 p-1 bg-[#0b1120] border border-slate-800 rounded-md">
          {(
            [
              {id: 'robot', label: t.tabRobot},
              {id: 'json', label: t.tabJson},
              {id: 'diagnostics', label: t.tabDiagnostics},
              {id: 'technical', label: t.tabTechnical},
            ] as Array<{id: ResultsTab; label: string}>
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => onTabChange(tab.id)}
              className={`px-3 py-1.5 text-xs font-medium rounded transition-colors duration-150 whitespace-nowrap shrink-0 ${
                activeTab === tab.id
                  ? 'bg-[#1e293b] text-slate-100'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Validation Acceptance / Anomaly Summary Notice */}
      {!isTranslating && translatorOutput && anomalyReport && (
        anomalyReport.validation_status === 'rejected' ? (
          <div className="px-4 py-2.5 border-b border-red-900/70 bg-red-950/35 flex flex-wrap items-center justify-between gap-2 text-xs text-red-200">
            <div className="flex items-center gap-2">
              <XCircle className="w-3.5 h-3.5 text-red-400 shrink-0" aria-hidden="true" />
              <span className="font-medium">{t.validationRejectedLabel}</span>
            </div>
            <button
              type="button"
              onClick={() => {
                onTabChange('diagnostics');
                requestAnimationFrame(() => {
                  document.getElementById('anomalies-section')?.scrollIntoView({
                    behavior: 'smooth',
                    block: 'start',
                  });
                });
              }}
              className="text-[11px] font-medium text-red-300 hover:text-white underline underline-offset-2 whitespace-nowrap shrink-0"
            >
              {t.anomaliesSectionTitle} ({anomalyReport.counts.total})
            </button>
          </div>
        ) : hasComplianceIssues ? (
          <div className="px-4 py-2.5 border-b border-amber-900/60 bg-amber-950/30 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-200">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" aria-hidden="true" />
              <span>{t.compliancePartialBanner}</span>
            </div>
            <button
              type="button"
              onClick={() => {
                onTabChange('diagnostics');
                requestAnimationFrame(() => {
                  document.getElementById('anomalies-section')?.scrollIntoView({
                    behavior: 'smooth',
                    block: 'start',
                  });
                });
              }}
              className="text-[11px] font-medium text-amber-300 hover:text-white underline underline-offset-2 whitespace-nowrap shrink-0"
            >
              {t.anomaliesSectionTitle} ({anomalyReport.counts.total})
            </button>
          </div>
        ) : null
      )}

      {/* Body */}
      <div className="flex-1 flex flex-col min-h-0 bg-[#0d1424] overflow-auto">
        {isTranslating ? (
          <div className="p-5 space-y-3" aria-busy="true" aria-label={t.stateLoadingTitle}>
            <div className="text-xs text-slate-400 mb-3">{t.stateLoadingTitle}</div>
            <div className="h-4 w-44 bg-slate-800 rounded animate-pulse" />
            <div className="h-4 w-64 bg-slate-800/80 rounded animate-pulse" />
            <div className="pt-3 space-y-2.5">
              <div className="h-4 w-52 bg-slate-800 rounded animate-pulse" />
              <div className="h-4 w-full bg-slate-800/70 rounded animate-pulse" />
              <div className="h-4 w-11/12 bg-slate-800/70 rounded animate-pulse" />
              <div className="h-4 w-4/5 bg-slate-800/70 rounded animate-pulse" />
            </div>
          </div>
        ) : activeTab === 'technical' ? (
          <div className="p-5 space-y-4 text-xs">
            <div className="border border-slate-800 rounded-md bg-[#111827] divide-y divide-slate-800/80">
              <div className="px-4 py-3 flex items-center justify-between gap-4">
                <span className="text-slate-400">{t.techModelLabel}</span>
                <span className="font-mono text-slate-100">
                  {technicalInfo?.model_used || '—'}
                </span>
              </div>
              <div className="px-4 py-3 flex items-center justify-between gap-4">
                <span className="text-slate-400">{t.techStatusLabel}</span>
                <span className="font-mono text-slate-100">
                  {technicalInfo?.generation_status || 'idle'}
                </span>
              </div>
              <div className="px-4 py-3 flex items-start justify-between gap-4">
                <span className="text-slate-400 shrink-0">{t.techLibsLabel}</span>
                <span className="font-mono text-slate-200 text-right">
                  {complianceReport && complianceReport.imported_libraries.length > 0
                    ? complianceReport.imported_libraries.join(', ')
                    : t.noLibrariesLabel}
                </span>
              </div>
              <div className="px-4 py-3 flex items-start justify-between gap-4">
                <span className="text-slate-400 shrink-0">{t.techConstraintsLabel}</span>
                <span className="font-mono text-slate-200 text-right">
                  {technicalInfo
                    ? `${technicalInfo.constraints_applied.baseUrlVar} · strict=${String(
                        technicalInfo.constraints_applied.strictMode,
                      )} · schema_check.py=${String(
                        technicalInfo.constraints_applied.allowSchemaCheck,
                      )}`
                    : '—'}
                </span>
              </div>
            </div>

            <div className="border border-slate-800 rounded-md bg-[#111827] p-4 space-y-1.5">
              <div className="font-medium text-slate-300">{t.techCommErrorLabel}</div>
              {technicalInfo?.communication_error || apiError ? (
                <p className="text-red-300 leading-relaxed">
                  {technicalInfo?.communication_error || apiError}
                </p>
              ) : (
                <p className="text-slate-500">{t.noCommError}</p>
              )}
            </div>
          </div>
        ) : !translatorOutput ? (
          <div className="flex-1 flex flex-col items-center justify-center px-6 py-12 text-center">
            {apiError ? (
              <>
                <AlertCircle className="w-6 h-6 text-red-400 mb-3" aria-hidden="true" />
                <h3 className="text-sm font-medium text-red-200">{t.stateErrorTitle}</h3>
                <p className="mt-1.5 max-w-md text-xs text-red-300/90 leading-relaxed">{apiError}</p>
              </>
            ) : (
              <>
                <Sparkles className="w-6 h-6 text-slate-500 mb-3" aria-hidden="true" />
                <h3 className="text-sm font-medium text-slate-200">{t.stateIdleTitle}</h3>
                <p className="mt-1.5 max-w-md text-xs text-slate-400 leading-relaxed">
                  {t.stateIdleDesc}
                </p>
              </>
            )}
          </div>
        ) : activeTab === 'robot' ? (
          translatorOutput.robot_code.trim() ? (
            <div className="flex flex-col flex-1 min-h-0">
              <RobotHighlighter code={translatorOutput.robot_code} />

              {/* Imported libraries & used keywords summary */}
              <div className="mt-auto border-t border-slate-800 bg-[#111827] px-4 py-3 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                <div>
                  <div className="text-slate-400 font-medium mb-1">{t.importedLibrariesLabel}</div>
                  <div className="font-mono text-slate-200">
                    {complianceReport && complianceReport.imported_libraries.length > 0
                      ? complianceReport.imported_libraries.join(' · ')
                      : t.noLibrariesLabel}
                  </div>
                </div>
                <div>
                  <div className="text-slate-400 font-medium mb-1">{t.usedKeywordsLabel}</div>
                  <div className="font-mono text-slate-300">
                    {complianceReport && complianceReport.used_keywords.length > 0
                      ? complianceReport.used_keywords.join(' · ')
                      : t.noKeywordsLabel}
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center px-6 py-12 text-center">
              <AlertTriangle className="w-6 h-6 text-amber-400 mb-3" aria-hidden="true" />
              <h3 className="text-sm font-medium text-slate-200">{t.noRobotCodeTitle}</h3>
              <p className="mt-1.5 max-w-md text-xs text-slate-400 leading-relaxed">
                {translatorOutput.unsupported_reason || t.noRobotCodeDesc}
              </p>
            </div>
          )
        ) : activeTab === 'json' ? (
          <div className="font-mono text-[13px] leading-6 overflow-auto">
            <table className="w-full border-collapse">
              <tbody>
                {formattedJson.split('\n').map((line, idx) => (
                  <tr key={idx} className="hover:bg-slate-800/30 transition-colors duration-100">
                    <td className="w-11 shrink-0 select-none text-right pr-3 pl-2 text-xs text-slate-600 tabular-nums border-r border-slate-800/80 bg-[#0b101d] align-top">
                      {idx + 1}
                    </td>
                    <td className="pl-4 pr-4 whitespace-pre text-slate-200 align-top">{line}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          /* Tab 3: Assumptions & Diagnostics + Deterministic KEREVAL Checks */
          <div className="p-5 space-y-6 text-xs">
            {/* Unsupported reason if not_translated */}
            {translatorOutput.status === 'not_translated' && (
              <div className="border border-amber-900/70 bg-amber-950/30 rounded-md p-4 space-y-1">
                <div className="font-medium text-amber-300">{t.unsupportedReasonTitle}</div>
                <p className="text-amber-100/90 leading-relaxed">
                  {translatorOutput.unsupported_reason || t.noOperationIdentified}
                </p>
              </div>
            )}

            {/* OpenAPI operations identified */}
            <div className="space-y-2">
              <h3 className="font-semibold text-slate-200">{t.identifiedOperationTitle}</h3>
              <div className="border border-slate-800 rounded-md bg-[#111827] px-4 py-3 space-y-1.5">
                {translatorOutput.api_operation ? (
                  <div className="font-mono text-slate-100">
                    {translatorOutput.api_operation.method} {translatorOutput.api_operation.path}{' '}
                    <span className="text-slate-500">·</span>{' '}
                    <span className="text-sky-400">{translatorOutput.api_operation.operation_id}</span>
                  </div>
                ) : (
                  <div className="text-slate-400">{t.noOperationIdentified}</div>
                )}

                {parsedOpenApi.valid && parsedOpenApi.operations.length > 0 && (
                  <div className="text-[11px] text-slate-400 font-mono pt-1 border-t border-slate-800/70">
                    OpenAPI ({parsedOpenApi.format.toUpperCase()} {parsedOpenApi.version}):{' '}
                    {parsedOpenApi.operations
                      .map((op) => `${op.method} ${op.path} (${op.operationId})`)
                      .join(' · ')}
                  </div>
                )}
              </div>
            </div>

            {/* Model assumptions */}
            <div className="space-y-2">
              <h3 className="font-semibold text-slate-200">
                {t.assumptionsTitle} ({translatorOutput.assumptions.length})
              </h3>
              {translatorOutput.assumptions.length === 0 ? (
                <div className="border border-slate-800 rounded-md bg-[#111827] px-4 py-3 text-slate-400">
                  {t.noAssumptions}
                </div>
              ) : (
                <ul className="border border-slate-800 rounded-md bg-[#111827] divide-y divide-slate-800/70">
                  {translatorOutput.assumptions.map((item, idx) => (
                    <li key={idx} className="px-4 py-2.5 text-slate-300 leading-relaxed flex gap-3">
                      <span className="font-mono tabular-nums text-slate-500 shrink-0">
                        {String(idx + 1).padStart(2, '0')}
                      </span>
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {/* 7 Deterministic KEREVAL Checks */}
            {complianceReport && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-semibold text-slate-200">{t.complianceTitle}</h3>
                  <div className="flex items-center gap-2 text-[11px] text-slate-400 tabular-nums">
                    <span>
                      {t.summaryExecuted}: {complianceReport.summary.executed_count}
                    </span>
                    <span aria-hidden="true">·</span>
                    <span>
                      {t.summaryNotExecuted}: {complianceReport.summary.not_executed_count}
                    </span>
                    <span aria-hidden="true">·</span>
                    <span>
                      {t.summaryPartial}: {complianceReport.summary.partial_coverage_count}
                    </span>
                    <span aria-hidden="true">·</span>
                    <span className={complianceReport.summary.failed_count > 0 ? 'text-red-400' : ''}>
                      {t.summaryFailed}: {complianceReport.summary.failed_count}
                    </span>
                  </div>
                </div>

                <p className="text-[11px] text-slate-400 leading-relaxed flex items-start gap-2">
                  <Info className="w-3.5 h-3.5 text-sky-400 mt-0.5 shrink-0" aria-hidden="true" />
                  <span>{t.complianceDisclaimer}</span>
                </p>

                <ul className="border border-slate-800 rounded-md bg-[#111827] divide-y divide-slate-800/80">
                  {complianceReport.checks.map((check) => {
                    const meta = t.checkNames[check.id];
                    const outcomeMeta = renderOutcomeMeta(check);
                    const sevMeta = renderSeverityLabel(check.severity);
                    const execText =
                      check.execution_status === 'executed'
                        ? t.execStatusExecuted
                        : t.execStatusNotExecuted;
                    const coverageText =
                      check.coverage === 'full' ? t.coverageFull : t.coveragePartial;

                    return (
                      <li key={check.id} className="px-4 py-3 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2 min-w-0">
                            {outcomeMeta.icon}
                            <span className="font-medium text-slate-100">{meta.title}</span>
                          </div>
                          <div className="flex items-center gap-2 text-[11px] shrink-0">
                            <span className={`font-medium ${outcomeMeta.outcomeClass}`}>
                              {outcomeMeta.outcomeText}
                            </span>
                            <span className="text-slate-600" aria-hidden="true">
                              ·
                            </span>
                            <span className="text-slate-400">{execText}</span>
                            <span className="text-slate-600" aria-hidden="true">
                              ·
                            </span>
                            <span
                              className={
                                check.coverage === 'partial' ? 'text-amber-300' : 'text-slate-400'
                              }
                            >
                              {coverageText}
                            </span>
                            <span className="text-slate-600" aria-hidden="true">
                              ·
                            </span>
                            <span className={sevMeta.cls}>{sevMeta.label}</span>
                          </div>
                        </div>

                        <p className="text-slate-300 leading-relaxed pl-5">{check.details}</p>

                        {meta.limitation && (
                          <p className="text-[11px] text-slate-500 leading-relaxed pl-5">
                            {meta.limitation}
                          </p>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}

            {/* Dedicated Section: Anomalies détectées */}
            {anomalyReport && <AnomaliesSection t={t} report={anomalyReport} />}
          </div>
        )}
      </div>
    </section>
  );
}
