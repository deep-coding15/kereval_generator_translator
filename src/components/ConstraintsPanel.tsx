import React from 'react';
import {ChevronDown, ChevronUp, RotateCcw, SlidersHorizontal} from 'lucide-react';
import type {UiDictionary} from '../i18n/translations';
import type {TranslatorConstraints} from '../types/translator';

interface ConstraintsPanelProps {
  t: UiDictionary;
  constraints: TranslatorConstraints;
  defaultModel: string;
  suggestedModels: string[];
  onChange: (next: TranslatorConstraints) => void;
  onReset: () => void;
  isOpen: boolean;
  onToggleOpen: () => void;
}

export function ConstraintsPanel({
  t,
  constraints,
  defaultModel,
  suggestedModels,
  onChange,
  onReset,
  isOpen,
  onToggleOpen,
}: ConstraintsPanelProps) {
  const update = <K extends keyof TranslatorConstraints>(key: K, value: TranslatorConstraints[K]) => {
    onChange({...constraints, [key]: value});
  };

  const activeModelDisplay = constraints.modelId.trim() || defaultModel || t.constraintsModelPlaceholder;

  return (
    <section
      id="constraints-panel"
      className="bg-[#111827] border border-slate-800 rounded-lg overflow-hidden"
    >
      <div className="flex items-center justify-between gap-4 px-4 py-2.5 bg-[#151e2e]">
        <button
          type="button"
          onClick={onToggleOpen}
          className="flex items-center gap-2.5 text-left min-w-0 flex-1"
          aria-expanded={isOpen}
        >
          <SlidersHorizontal className="w-4 h-4 text-slate-400 shrink-0" aria-hidden="true" />
          <span className="text-sm font-medium text-slate-100 whitespace-nowrap shrink-0">
            {t.constraintsTitle}
          </span>
          <span className="text-slate-600 select-none hidden sm:inline" aria-hidden="true">
            ·
          </span>
          <span className="text-xs text-slate-400 font-mono truncate hidden sm:inline">
            {constraints.baseUrlVar} · {constraints.strictMode ? t.constraintsStrictOn : t.constraintsStrictOff} ·{' '}
            {activeModelDisplay}
          </span>
        </button>

        <div className="flex items-center gap-2 shrink-0">
          {isOpen && (
            <button
              type="button"
              onClick={onReset}
              className="flex items-center gap-1.5 px-2.5 py-1 text-xs text-slate-400 hover:text-slate-100 transition-colors whitespace-nowrap shrink-0"
            >
              <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{t.constraintsReset}</span>
            </button>
          )}
          <button
            type="button"
            onClick={onToggleOpen}
            aria-label={t.constraintsTitle}
            className="p-1.5 text-slate-400 hover:text-slate-100 transition-colors rounded"
          >
            {isOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {isOpen && (
        <div className="p-4 border-t border-slate-800 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
          <div className="space-y-1.5">
            <label htmlFor="base-url-var" className="block text-xs font-medium text-slate-300">
              {t.constraintsBaseUrlLabel}
            </label>
            <input
              id="base-url-var"
              type="text"
              value={constraints.baseUrlVar}
              onChange={(e) => update('baseUrlVar', e.target.value)}
              placeholder="${baseUrl}"
              className="w-full bg-[#0b1120] border border-slate-800 rounded-md px-3 py-2 text-xs font-mono text-slate-100 placeholder-slate-600 focus:border-blue-500 focus:outline-none"
            />
          </div>

          <div className="space-y-1.5">
            <span className="block text-xs font-medium text-slate-300">{t.constraintsStrictLabel}</span>
            <div className="flex items-center gap-1 p-1 bg-[#0b1120] border border-slate-800 rounded-md">
              <button
                type="button"
                onClick={() => update('strictMode', true)}
                className={`flex-1 px-2.5 py-1.5 text-xs font-medium rounded transition-colors duration-150 whitespace-nowrap shrink-0 ${
                  constraints.strictMode
                    ? 'bg-[#1e293b] text-slate-100'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {t.constraintsStrictOn}
              </button>
              <button
                type="button"
                onClick={() => update('strictMode', false)}
                className={`flex-1 px-2.5 py-1.5 text-xs font-medium rounded transition-colors duration-150 whitespace-nowrap shrink-0 ${
                  !constraints.strictMode
                    ? 'bg-[#1e293b] text-slate-100'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {t.constraintsStrictOff}
              </button>
            </div>
          </div>

          <div className="space-y-1.5">
            <span className="block text-xs font-medium text-slate-300">{t.constraintsSchemaCheckLabel}</span>
            <div className="flex items-center gap-1 p-1 bg-[#0b1120] border border-slate-800 rounded-md">
              <button
                type="button"
                onClick={() => update('allowSchemaCheck', false)}
                className={`flex-1 px-2.5 py-1.5 text-xs font-medium rounded transition-colors duration-150 whitespace-nowrap shrink-0 ${
                  !constraints.allowSchemaCheck
                    ? 'bg-[#1e293b] text-slate-100'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {t.constraintsSchemaCheckOff}
              </button>
              <button
                type="button"
                onClick={() => update('allowSchemaCheck', true)}
                className={`flex-1 px-2.5 py-1.5 text-xs font-medium rounded transition-colors duration-150 whitespace-nowrap shrink-0 ${
                  constraints.allowSchemaCheck
                    ? 'bg-[#1e293b] text-slate-100'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {t.constraintsSchemaCheckOn}
              </button>
            </div>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="gemini-model-id" className="block text-xs font-medium text-slate-300">
              {t.constraintsModelLabel}
            </label>
            <input
              id="gemini-model-id"
              list="gemini-model-suggestions"
              type="text"
              value={constraints.modelId}
              onChange={(e) => update('modelId', e.target.value)}
              placeholder={defaultModel || t.constraintsModelPlaceholder}
              className="w-full bg-[#0b1120] border border-slate-800 rounded-md px-3 py-2 text-xs font-mono text-slate-100 placeholder-slate-500 focus:border-blue-500 focus:outline-none"
            />
            <datalist id="gemini-model-suggestions">
              {suggestedModels.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
          </div>

          <div className="md:col-span-2 xl:col-span-4 space-y-1.5">
            <label htmlFor="custom-rules" className="block text-xs font-medium text-slate-300">
              {t.constraintsCustomRulesLabel}
            </label>
            <textarea
              id="custom-rules"
              rows={2}
              value={constraints.customRules}
              onChange={(e) => update('customRules', e.target.value)}
              placeholder={t.constraintsCustomRulesPlaceholder}
              className="w-full bg-[#0b1120] border border-slate-800 rounded-md px-3 py-2 text-xs font-mono text-slate-100 placeholder-slate-600 focus:border-blue-500 focus:outline-none resize-y"
            />
          </div>
        </div>
      )}
    </section>
  );
}
