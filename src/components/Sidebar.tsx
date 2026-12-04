import React from 'react';
import {RotateCcw, ShieldCheck, SlidersHorizontal, X} from 'lucide-react';
import {KEREVAL_ALLOWED_LIBRARIES, KEREVAL_SCHEMA_MODULE, type UiLocale} from '../types/translator';
import type {UiDictionary} from '../i18n/translations';

interface SidebarProps {
  locale: UiLocale;
  onLocaleChange: (locale: UiLocale) => void;
  t: UiDictionary;
  allowSchemaCheck: boolean;
  strictMode: boolean;
  baseUrlVar: string;
  onOpenConstraints: () => void;
  onResetDemo: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export function Sidebar({
  locale,
  onLocaleChange,
  t,
  allowSchemaCheck,
  strictMode,
  baseUrlVar,
  onOpenConstraints,
  onResetDemo,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const sidebarContent = (
    <aside className="flex flex-col h-full w-[268px] bg-[#111827] border-r border-slate-800 shrink-0">
      <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between gap-3">
        <span className="font-display text-base font-semibold tracking-tight text-white whitespace-nowrap shrink-0">
          {t.appName}
        </span>

        <div className="flex items-center gap-2 shrink-0">
          <div
            role="group"
            aria-label="Language switcher"
            className="flex items-center p-0.5 bg-[#0b1120] border border-slate-800 rounded-md"
          >
            {(['fr', 'en'] as UiLocale[]).map((code) => (
              <button
                key={code}
                type="button"
                onClick={() => onLocaleChange(code)}
                className={`px-2 py-1 text-[11px] font-medium rounded transition-colors duration-150 whitespace-nowrap shrink-0 ${
                  locale === code
                    ? 'bg-[#1e293b] text-slate-100'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {code.toUpperCase()}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={onCloseMobile}
            aria-label={t.dismissLabel}
            className="lg:hidden p-1.5 text-slate-400 hover:text-slate-100 rounded"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      <div className="p-5 space-y-6 flex-1 overflow-y-auto">
        <p className="text-xs text-slate-400 leading-relaxed">{t.sidebarDescription}</p>

        <div className="space-y-2.5 pt-4 border-t border-slate-800/80">
          <button
            type="button"
            onClick={() => {
              onOpenConstraints();
              onCloseMobile();
            }}
            className="w-full flex items-center justify-between gap-2 px-3 py-2 text-xs font-medium text-slate-100 bg-[#172033] hover:bg-[#1e293b] border border-slate-800 rounded-md transition-colors whitespace-nowrap"
          >
            <span className="flex items-center gap-2">
              <SlidersHorizontal className="w-3.5 h-3.5 text-blue-400 shrink-0" aria-hidden="true" />
              <span>{t.sidebarConstraintsLink}</span>
            </span>
          </button>

          <button
            type="button"
            onClick={() => {
              onResetDemo();
              onCloseMobile();
            }}
            className="w-full flex items-center gap-2 px-3 py-2 text-xs font-medium text-slate-300 hover:text-white bg-[#0b1120] hover:bg-[#172033] border border-slate-800 rounded-md transition-colors whitespace-nowrap"
          >
            <RotateCcw className="w-3.5 h-3.5 text-slate-400 shrink-0" aria-hidden="true" />
            <span>{t.sidebarDemoReset}</span>
          </button>
        </div>

        <div className="space-y-3 pt-4 border-t border-slate-800/80">
          <div className="flex items-center gap-2 text-xs font-medium text-slate-200">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 shrink-0" aria-hidden="true" />
            <span>{t.whitelistTitle}</span>
          </div>

          <ul className="space-y-1.5 text-xs font-mono text-slate-400">
            {KEREVAL_ALLOWED_LIBRARIES.map((lib) => (
              <li key={lib} className="flex items-center justify-between py-0.5">
                <span className="text-slate-300">{lib}</span>
              </li>
            ))}
            <li className="flex items-center justify-between py-0.5 pt-1 border-t border-slate-800/60">
              <span className={allowSchemaCheck ? 'text-slate-300' : 'text-slate-500'}>
                {KEREVAL_SCHEMA_MODULE}
              </span>
              <span className="text-[11px] font-sans text-slate-500">
                {allowSchemaCheck ? 'On' : 'Off'}
              </span>
            </li>
          </ul>
        </div>

        <div className="space-y-2 pt-4 border-t border-slate-800/80 text-xs text-slate-400">
          <div className="flex items-center justify-between">
            <span>{t.constraintsStrictLabel}</span>
            <span className={strictMode ? 'text-emerald-400 font-medium' : 'text-amber-400 font-medium'}>
              {strictMode ? t.constraintsStrictOn : t.constraintsStrictOff}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span>URL</span>
            <span className="font-mono text-slate-200 truncate">{baseUrlVar}</span>
          </div>
        </div>
      </div>
    </aside>
  );

  return (
    <>
      <div className="hidden lg:flex lg:h-full">{sidebarContent}</div>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="fixed inset-0 bg-black/60" onClick={onCloseMobile} aria-hidden="true" />
          <div className="relative z-50 h-full">{sidebarContent}</div>
        </div>
      )}
    </>
  );
}
