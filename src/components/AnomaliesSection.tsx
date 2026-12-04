import React, {useEffect, useMemo, useState} from 'react';
import {
  AlertCircle,
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Info,
  ShieldAlert,
  ShieldCheck,
  X,
  XCircle,
} from 'lucide-react';
import type {UiDictionary} from '../i18n/translations';
import type {
  AnomalyNature,
  AnomalyReport,
  AnomalySeverity,
  DetectedAnomaly,
} from '../types/translator';

interface AnomaliesSectionProps {
  t: UiDictionary;
  report: AnomalyReport;
}

const SEVERITY_ORDER: AnomalySeverity[] = ['critical', 'major', 'minor', 'info_warning'];

export function AnomaliesSection({t, report}: AnomaliesSectionProps) {
  const [severityFilter, setSeverityFilter] = useState<'all' | AnomalySeverity>('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Record<AnomalySeverity, boolean>>({
    critical: report.counts.critical > 0,
    major: report.counts.major > 0,
    minor: report.counts.minor > 0,
    info_warning: report.counts.info_warning > 0,
  });

  useEffect(() => {
    setExpanded({
      critical: report.counts.critical > 0,
      major: report.counts.major > 0,
      minor: report.counts.minor > 0,
      info_warning: report.counts.info_warning > 0,
    });
    setSelectedId((prev) =>
      prev && report.anomalies.some((a) => a.id === prev) ? prev : null,
    );
  }, [report]);

  const toggleCategory = (sev: AnomalySeverity) => {
    setExpanded((prev) => ({...prev, [sev]: !prev[sev]}));
  };

  const categoryMeta: Record<
    AnomalySeverity,
    {
      title: string;
      desc: string;
      textClass: string;
      borderClass: string;
      bgClass: string;
      icon: React.ReactNode;
    }
  > = {
    critical: {
      title: t.anomalyCatCriticalTitle,
      desc: t.anomalyCatCriticalDesc,
      textClass: 'text-red-400',
      borderClass: 'border-red-900/70',
      bgClass: 'bg-red-950/20',
      icon: <XCircle className="w-4 h-4 text-red-400 shrink-0" aria-hidden="true" />,
    },
    major: {
      title: t.anomalyCatMajorTitle,
      desc: t.anomalyCatMajorDesc,
      textClass: 'text-orange-400',
      borderClass: 'border-orange-900/70',
      bgClass: 'bg-orange-950/20',
      icon: <AlertTriangle className="w-4 h-4 text-orange-400 shrink-0" aria-hidden="true" />,
    },
    minor: {
      title: t.anomalyCatMinorTitle,
      desc: t.anomalyCatMinorDesc,
      textClass: 'text-amber-300',
      borderClass: 'border-amber-900/60',
      bgClass: 'bg-amber-950/15',
      icon: <AlertCircle className="w-4 h-4 text-amber-300 shrink-0" aria-hidden="true" />,
    },
    info_warning: {
      title: t.anomalyCatInfoTitle,
      desc: t.anomalyCatInfoDesc,
      textClass: 'text-sky-400',
      borderClass: 'border-slate-800',
      bgClass: 'bg-[#111827]',
      icon: <Info className="w-4 h-4 text-sky-400 shrink-0" aria-hidden="true" />,
    },
  };

  const getNatureLabel = (nature: AnomalyNature): {label: string; cls: string} => {
    if (nature === 'blocking_error') return {label: t.anomalyNatureBlocking, cls: 'text-red-400'};
    if (nature === 'warning') return {label: t.anomalyNatureWarning, cls: 'text-amber-300'};
    return {label: t.anomalyNatureInfo, cls: 'text-slate-400'};
  };

  const visibleSeverities = useMemo(() => {
    return severityFilter === 'all' ? SEVERITY_ORDER : [severityFilter];
  }, [severityFilter]);

  const filteredTotal = useMemo(() => {
    if (severityFilter === 'all') return report.counts.total;
    return report.counts[severityFilter];
  }, [report, severityFilter]);

  const selectedAnomaly: DetectedAnomaly | null = useMemo(() => {
    if (!selectedId) return null;
    return report.anomalies.find((a) => a.id === selectedId) ?? null;
  }, [report.anomalies, selectedId]);

  const acceptanceBanner =
    report.validation_status === 'accepted' ? (
      <div className="flex items-center gap-2 px-3.5 py-2.5 border border-emerald-900/60 bg-emerald-950/20 rounded-md text-emerald-300">
        <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" aria-hidden="true" />
        <span className="font-medium">{t.validationAcceptedLabel}</span>
      </div>
    ) : report.validation_status === 'rejected' ? (
      <div className="flex items-center gap-2 px-3.5 py-2.5 border border-red-900/70 bg-red-950/30 rounded-md text-red-200">
        <ShieldAlert className="w-4 h-4 text-red-400 shrink-0" aria-hidden="true" />
        <span className="font-medium">{t.validationRejectedLabel}</span>
      </div>
    ) : (
      <div className="flex items-center gap-2 px-3.5 py-2.5 border border-amber-900/60 bg-amber-950/25 rounded-md text-amber-200">
        <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" aria-hidden="true" />
        <span className="font-medium">{t.validationNotEvaluatedLabel}</span>
      </div>
    );

  return (
    <section id="anomalies-section" className="space-y-4 pt-2 border-t border-slate-800/80">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-xs font-semibold text-slate-200">
          {t.anomaliesSectionTitle} ({report.counts.total})
        </h3>
        <div className="flex items-center gap-2 text-[11px] text-slate-400 tabular-nums">
          <span className={report.counts.critical > 0 ? 'text-red-400 font-medium' : ''}>
            {t.anomaliesFilterCritical}: {report.counts.critical}
          </span>
          <span aria-hidden="true">·</span>
          <span className={report.counts.major > 0 ? 'text-orange-400 font-medium' : ''}>
            {t.anomaliesFilterMajor}: {report.counts.major}
          </span>
          <span aria-hidden="true">·</span>
          <span className={report.counts.minor > 0 ? 'text-amber-300 font-medium' : ''}>
            {t.anomaliesFilterMinor}: {report.counts.minor}
          </span>
          <span aria-hidden="true">·</span>
          <span>
            {t.anomaliesFilterInfoWarning}: {report.counts.info_warning}
          </span>
        </div>
      </div>

      {acceptanceBanner}

      {/* Severity Filter Controls */}
      <div className="overflow-x-auto">
        <div
          role="group"
          aria-label={t.anomaliesSectionTitle}
          className="inline-flex items-center gap-1 p-1 bg-[#0b1120] border border-slate-800 rounded-md"
        >
          {(
            [
              {id: 'all', label: t.anomaliesFilterAll, count: report.counts.total},
              {id: 'critical', label: t.anomaliesFilterCritical, count: report.counts.critical},
              {id: 'major', label: t.anomaliesFilterMajor, count: report.counts.major},
              {id: 'minor', label: t.anomaliesFilterMinor, count: report.counts.minor},
              {
                id: 'info_warning',
                label: t.anomaliesFilterInfoWarning,
                count: report.counts.info_warning,
              },
            ] as Array<{id: 'all' | AnomalySeverity; label: string; count: number}>
          ).map((btn) => (
            <button
              key={btn.id}
              type="button"
              onClick={() => setSeverityFilter(btn.id)}
              className={`px-2.5 py-1 text-[11px] font-medium rounded transition-colors duration-150 whitespace-nowrap shrink-0 tabular-nums ${
                severityFilter === btn.id
                  ? 'bg-[#1e293b] text-slate-100'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {btn.label} ({btn.count})
            </button>
          ))}
        </div>
      </div>

      {/* Empty States or Category Accordions */}
      {report.counts.total === 0 ? (
        <div className="px-4 py-5 border border-slate-800 rounded-md bg-[#111827] text-slate-300">
          {t.anomaliesEmptyAll}
        </div>
      ) : filteredTotal === 0 ? (
        <div className="px-4 py-5 border border-slate-800 rounded-md bg-[#111827] text-slate-400">
          {t.anomaliesEmptyFiltered}
        </div>
      ) : (
        <div className="space-y-3">
          {visibleSeverities.map((sev) => {
            const meta = categoryMeta[sev];
            const items = report.anomalies.filter((a) => a.severity === sev);
            const isOpen = expanded[sev];

            return (
              <div
                key={sev}
                className={`border ${meta.borderClass} ${meta.bgClass} rounded-md overflow-hidden`}
              >
                <button
                  type="button"
                  onClick={() => toggleCategory(sev)}
                  aria-expanded={isOpen}
                  className="w-full px-4 py-3 flex items-center justify-between gap-3 text-left hover:bg-slate-800/30 transition-colors"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    {isOpen ? (
                      <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" aria-hidden="true" />
                    ) : (
                      <ChevronRight className="w-4 h-4 text-slate-400 shrink-0" aria-hidden="true" />
                    )}
                    {meta.icon}
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className={`font-semibold ${meta.textClass}`}>{meta.title}</span>
                        <span className="text-slate-600" aria-hidden="true">
                          ·
                        </span>
                        <span className="font-mono tabular-nums text-slate-300">{items.length}</span>
                      </div>
                      <p className="text-[11px] text-slate-400 truncate">{meta.desc}</p>
                    </div>
                  </div>
                </button>

                {isOpen && (
                  <div className="border-t border-slate-800/80 divide-y divide-slate-800/70 bg-[#0d1424]/70">
                    {items.length === 0 ? (
                      <div className="px-4 py-3 text-slate-500">{t.anomaliesEmptyCategory}</div>
                    ) : (
                      items.map((anom) => {
                        const isSelected = selectedId === anom.id;
                        const nature = getNatureLabel(anom.nature);
                        const locationLabel = anom.line
                          ? `${anom.file}:${anom.line}`
                          : `${anom.file} · ${t.anomalyNoLineLabel}`;

                        return (
                          <button
                            key={anom.id}
                            type="button"
                            onClick={() => setSelectedId(isSelected ? null : anom.id)}
                            className={`w-full text-left px-4 py-3 space-y-1.5 transition-colors ${
                              isSelected ? 'bg-[#172033]' : 'hover:bg-[#151e2e]/70'
                            }`}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex items-center gap-2 min-w-0">
                                <span className="font-mono text-[11px] text-slate-400 shrink-0">
                                  {anom.id}
                                </span>
                                <span className="text-slate-600" aria-hidden="true">
                                  ·
                                </span>
                                <span className="font-medium text-slate-100 truncate">
                                  {anom.title}
                                </span>
                              </div>
                              <div className="flex items-center gap-2 text-[11px] shrink-0">
                                <span className={`font-medium ${nature.cls}`}>{nature.label}</span>
                                <span className="text-slate-600" aria-hidden="true">
                                  ·
                                </span>
                                <span className="font-mono text-slate-400">{anom.rule_id}</span>
                              </div>
                            </div>

                            <p className="text-slate-300 leading-relaxed">{anom.description}</p>

                            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                              <span className="font-mono">{locationLabel}</span>
                              <span className="text-blue-400">{t.anomalyViewDetailsHint}</span>
                            </div>
                          </button>
                        );
                      })
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Inline Anomaly Detail Inspector (without leaving Results page) */}
      {selectedAnomaly && (
        <div
          role="region"
          aria-label={t.anomalyDetailTitle}
          className="border border-blue-900/70 bg-[#111827] rounded-md p-4 space-y-3"
        >
          <div className="flex items-center justify-between gap-3 pb-2.5 border-b border-slate-800">
            <div className="flex items-center gap-2 min-w-0">
              {categoryMeta[selectedAnomaly.severity].icon}
              <span className="font-semibold text-slate-100 truncate">
                {t.anomalyDetailTitle} · {selectedAnomaly.id}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setSelectedId(null)}
              aria-label={t.anomalyCloseDetail}
              className="inline-flex items-center gap-1 px-2 py-1 text-[11px] text-slate-400 hover:text-slate-100 rounded"
            >
              <X className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{t.anomalyCloseDetail}</span>
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div>
              <div className="text-slate-400">{t.anomalyDetailSeverity}</div>
              <div className={`font-medium mt-0.5 ${categoryMeta[selectedAnomaly.severity].textClass}`}>
                {categoryMeta[selectedAnomaly.severity].title}
              </div>
            </div>
            <div>
              <div className="text-slate-400">{t.anomalyDetailNature}</div>
              <div className={`font-medium mt-0.5 ${getNatureLabel(selectedAnomaly.nature).cls}`}>
                {getNatureLabel(selectedAnomaly.nature).label}
              </div>
            </div>
            <div>
              <div className="text-slate-400">{t.anomalyDetailRule}</div>
              <div className="font-mono text-slate-200 mt-0.5">{selectedAnomaly.rule_id}</div>
            </div>
            <div>
              <div className="text-slate-400">{t.anomalyDetailFileLine}</div>
              <div className="font-mono text-slate-200 mt-0.5">
                {selectedAnomaly.file}
                {selectedAnomaly.line
                  ? ` · ${t.anomalyLineLabel} ${selectedAnomaly.line}`
                  : ` · ${t.anomalyNoLineLabel}`}
              </div>
            </div>
            <div>
              <div className="text-slate-400">{t.anomalyDetailOrigin}</div>
              <div className="font-mono text-slate-300 mt-0.5">{selectedAnomaly.origin}</div>
            </div>
            <div>
              <div className="text-slate-400">{t.anomalyDetailCheckState}</div>
              <div className="text-slate-300 mt-0.5">
                {selectedAnomaly.check_executed ? t.execStatusExecuted : t.execStatusNotExecuted}
              </div>
            </div>
          </div>

          {selectedAnomaly.code_snippet && (
            <div className="space-y-1">
              <div className="text-slate-400">{t.anomalyDetailSnippet}</div>
              <pre className="p-2.5 bg-[#0b1120] border border-slate-800 rounded font-mono text-[12px] text-slate-200 overflow-x-auto">
                {selectedAnomaly.code_snippet}
              </pre>
            </div>
          )}

          <div className="space-y-1">
            <div className="text-slate-400">{t.anomalyDetailRecommendation}</div>
            <p className="text-slate-200 leading-relaxed">{selectedAnomaly.recommendation}</p>
          </div>
        </div>
      )}
    </section>
  );
}
