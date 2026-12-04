import React, {useEffect, useMemo, useState} from 'react';
import {AlertCircle, Loader2, Menu, Play} from 'lucide-react';
import {CodeEditor} from './components/CodeEditor';
import {ConstraintsPanel} from './components/ConstraintsPanel';
import {ResultsPanel, type ResultsTab} from './components/ResultsPanel';
import {Sidebar} from './components/Sidebar';
import {DEFAULT_CONSTRAINTS, DEMO_GHERKIN, DEMO_OPENAPI_YAML} from './data/demoScenario';
import {TRANSLATIONS} from './i18n/translations';
import {buildKerevalAnomalyReport} from './services/kerevalAnomalies';
import {runKerevalComplianceChecks} from './services/kerevalCompliance';
import {parseOpenApiSpec} from './services/openApiParser';
import type {
  ComplianceReport,
  ParsedOpenApiSpec,
  TechnicalInfo,
  TranslateApiResponse,
  TranslatorConstraints,
  TranslatorOutput,
  UiLocale,
} from './types/translator';

interface EvaluationContext {
  gherkin: string;
  openapi: string;
  parsedOpenApi: ParsedOpenApiSpec;
  constraints: TranslatorConstraints;
}

const LOCALE_STORAGE_KEY = 'spec2robot_locale_v1';

function loadInitialLocale(): UiLocale {
  try {
    const saved = localStorage.getItem(LOCALE_STORAGE_KEY);
    return saved === 'en' ? 'en' : 'fr';
  } catch {
    return 'fr';
  }
}

export default function App() {
  const [locale, setLocale] = useState<UiLocale>(() => loadInitialLocale());
  const t = TRANSLATIONS[locale];

  const [gherkin, setGherkin] = useState<string>(DEMO_GHERKIN);
  const [openapi, setOpenapi] = useState<string>(DEMO_OPENAPI_YAML);
  const [constraints, setConstraints] = useState<TranslatorConstraints>({...DEFAULT_CONSTRAINTS});
  const [constraintsOpen, setConstraintsOpen] = useState<boolean>(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState<boolean>(false);

  const [defaultModel, setDefaultModel] = useState<string>('');
  const [suggestedModels, setSuggestedModels] = useState<string[]>([]);

  const [isTranslating, setIsTranslating] = useState<boolean>(false);
  const [translatorOutput, setTranslatorOutput] = useState<TranslatorOutput | null>(null);
  const [technicalInfo, setTechnicalInfo] = useState<TechnicalInfo | null>(null);
  const [complianceReport, setComplianceReport] = useState<ComplianceReport | null>(null);
  const [evaluationContext, setEvaluationContext] = useState<EvaluationContext | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<ResultsTab>('robot');

  useEffect(() => {
    try {
      localStorage.setItem(LOCALE_STORAGE_KEY, locale);
    } catch {
      // Ignore storage write failure
    }
  }, [locale]);

  useEffect(() => {
    let active = true;
    fetch('/api/config')
      .then((res) =>
        res.ok && res.headers.get('content-type')?.includes('application/json')
          ? res.json()
          : null,
      )
      .then((data: {default_model?: string; suggested_models?: string[]} | null) => {
        if (!active || !data) return;
        if (typeof data.default_model === 'string') setDefaultModel(data.default_model);
        if (Array.isArray(data.suggested_models)) setSuggestedModels(data.suggested_models);
      })
      .catch(() => {
        // Non-blocking config fetch
      });
    return () => {
      active = false;
    };
  }, []);

  const parsedOpenApi = useMemo(() => parseOpenApiSpec(openapi), [openapi]);

  const handleOpenConstraints = () => {
    setConstraintsOpen(true);
    requestAnimationFrame(() => {
      document.getElementById('constraints-panel')?.scrollIntoView({
        behavior: 'smooth',
        block: 'start',
      });
    });
  };

  const handleResetDemo = () => {
    setGherkin(DEMO_GHERKIN);
    setOpenapi(DEMO_OPENAPI_YAML);
    setConstraints({...DEFAULT_CONSTRAINTS});
    setTranslatorOutput(null);
    setTechnicalInfo(null);
    setComplianceReport(null);
    setEvaluationContext(null);
    setApiError(null);
    setActiveTab('robot');
  };

  const anomalyReport = useMemo(() => {
    if (!translatorOutput || !complianceReport || !evaluationContext) return null;
    return buildKerevalAnomalyReport({
      gherkin: evaluationContext.gherkin,
      openapi: evaluationContext.openapi,
      parsedOpenApi: evaluationContext.parsedOpenApi,
      translatorOutput,
      complianceReport,
      constraints: evaluationContext.constraints,
      locale,
    });
  }, [translatorOutput, complianceReport, evaluationContext, locale]);

  const handleGenerate = async () => {
    if (!gherkin.trim() || !openapi.trim()) {
      const msg = !gherkin.trim() ? `${t.gherkinLabel} : requis.` : `${t.openapiLabel} : requis.`;
      setApiError(msg);
      return;
    }

    setIsTranslating(true);
    setApiError(null);

    try {
      const response = await fetch('/api/translate', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({gherkin, openapi, constraints}),
      });

      const rawBody = await response.text();
      let payload: (Partial<TranslateApiResponse> & {error?: string}) | null = null;
      try {
        payload = rawBody ? (JSON.parse(rawBody) as Partial<TranslateApiResponse> & {error?: string}) : null;
      } catch {
        const preview = rawBody.trim().slice(0, 120);
        throw new Error(
          `Server returned non-JSON response (HTTP ${response.status}). ${
            preview.startsWith('<')
              ? 'An upstream gateway or timeout page was returned instead of JSON.'
              : preview
          }`,
        );
      }

      if (!response.ok || !payload?.translator_output) {
        if (payload?.technical_info) {
          setTechnicalInfo(payload.technical_info);
        }
        throw new Error(payload?.error || `Request failed (${response.status}).`);
      }

      const nextOutput = payload.translator_output;
      const nextTechnical = payload.technical_info ?? null;
      const snapshotConstraints = {...constraints};
      const report = runKerevalComplianceChecks({
        gherkin,
        parsedOpenApi,
        translatorOutput: nextOutput,
        constraints: snapshotConstraints,
      });

      setTranslatorOutput(nextOutput);
      setTechnicalInfo(nextTechnical);
      setComplianceReport(report);
      setEvaluationContext({
        gherkin,
        openapi,
        parsedOpenApi,
        constraints: snapshotConstraints,
      });
      setActiveTab(nextOutput.status === 'not_translated' ? 'diagnostics' : 'robot');
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Unexpected communication error.';
      setApiError(message);
      setTranslatorOutput(null);
      setComplianceReport(null);
      setEvaluationContext(null);
    } finally {
      setIsTranslating(false);
    }
  };

  const openApiStatusText = parsedOpenApi.valid
    ? `${t.validSpec} (${parsedOpenApi.format.toUpperCase()} · ${parsedOpenApi.operations.length} op)`
    : `${t.invalidSpec}${parsedOpenApi.error ? `: ${parsedOpenApi.error}` : ''}`;

  return (
    <div className="min-h-screen flex bg-[#0b1120] text-slate-100">
      <Sidebar
        locale={locale}
        onLocaleChange={setLocale}
        t={t}
        allowSchemaCheck={constraints.allowSchemaCheck}
        strictMode={constraints.strictMode}
        baseUrlVar={constraints.baseUrlVar}
        onOpenConstraints={handleOpenConstraints}
        onResetDemo={handleResetDemo}
        mobileOpen={mobileSidebarOpen}
        onCloseMobile={() => setMobileSidebarOpen(false)}
      />

      <div className="flex-1 flex flex-col min-w-0">
        {/* Main Header */}
        <header className="sticky top-0 z-30 flex items-center justify-between gap-6 px-4 lg:px-6 py-3.5 bg-[#0b1120]/95 backdrop-blur border-b border-slate-800">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(true)}
              aria-label={t.appName}
              className="lg:hidden p-1.5 -ml-1.5 text-slate-300 hover:text-white rounded"
            >
              <Menu className="w-5 h-5" />
            </button>
            <h1 className="font-display text-base sm:text-lg font-semibold tracking-tight text-white truncate">
              {t.mainTitle}
            </h1>
          </div>

          <button
            type="button"
            onClick={handleGenerate}
            disabled={isTranslating}
            className="inline-flex items-center gap-2 px-4 py-2 text-xs font-medium text-white bg-blue-600 hover:bg-blue-500 disabled:bg-blue-600/60 disabled:cursor-not-allowed rounded-md transition-colors duration-150 whitespace-nowrap shrink-0"
          >
            {isTranslating ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                <span>{t.generatingButton}</span>
              </>
            ) : (
              <>
                <Play className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{t.generateButton}</span>
              </>
            )}
          </button>
        </header>

        <main className="flex-1 p-4 lg:p-6 flex flex-col gap-4 min-h-0">
          {apiError && (
            <div
              role="alert"
              className="flex items-start justify-between gap-4 px-4 py-3 bg-red-950/50 border border-red-900/80 rounded-lg text-xs sm:text-sm text-red-200"
            >
              <div className="flex items-start gap-2.5">
                <AlertCircle className="w-4 h-4 text-red-400 mt-0.5 shrink-0" aria-hidden="true" />
                <span>{apiError}</span>
              </div>
              <button
                type="button"
                onClick={() => setApiError(null)}
                className="text-xs font-medium text-red-300 hover:text-white whitespace-nowrap shrink-0"
              >
                {t.dismissLabel}
              </button>
            </div>
          )}

          <ConstraintsPanel
            t={t}
            constraints={constraints}
            defaultModel={defaultModel}
            suggestedModels={suggestedModels}
            onChange={setConstraints}
            onReset={() => setConstraints({...DEFAULT_CONSTRAINTS})}
            isOpen={constraintsOpen}
            onToggleOpen={() => setConstraintsOpen((prev) => !prev)}
          />

          <div className="flex-1 grid grid-cols-1 xl:grid-cols-2 gap-4 items-stretch min-h-0">
            <div className="flex flex-col gap-4 min-w-0">
              <CodeEditor
                id="gherkin-editor"
                label={t.gherkinLabel}
                language="gherkin"
                value={gherkin}
                onChange={setGherkin}
                metaText={`${gherkin.split('\n').length} ${t.linesUnit}`}
                placeholder={DEMO_GHERKIN}
                actions={
                  <button
                    type="button"
                    onClick={() => setGherkin('')}
                    className="px-2.5 py-1 text-xs text-slate-400 hover:text-slate-100 transition-colors whitespace-nowrap shrink-0"
                  >
                    {t.clearLabel}
                  </button>
                }
              />

              <CodeEditor
                id="openapi-editor"
                label={t.openapiLabel}
                language="openapi"
                value={openapi}
                onChange={setOpenapi}
                statusText={openApiStatusText}
                statusTone={parsedOpenApi.valid ? 'nominal' : 'error'}
                placeholder={DEMO_OPENAPI_YAML}
                minHeightClass="min-h-[280px]"
                actions={
                  <button
                    type="button"
                    onClick={() => setOpenapi('')}
                    className="px-2.5 py-1 text-xs text-slate-400 hover:text-slate-100 transition-colors whitespace-nowrap shrink-0"
                  >
                    {t.clearLabel}
                  </button>
                }
              />
            </div>

            <ResultsPanel
              t={t}
              isTranslating={isTranslating}
              translatorOutput={translatorOutput}
              technicalInfo={technicalInfo}
              complianceReport={complianceReport}
              anomalyReport={anomalyReport}
              parsedOpenApi={parsedOpenApi}
              apiError={apiError}
              activeTab={activeTab}
              onTabChange={setActiveTab}
            />
          </div>
        </main>
      </div>
    </div>
  );
}
