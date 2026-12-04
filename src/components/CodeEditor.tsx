import React, {useRef} from 'react';

interface CodeEditorProps {
  id: string;
  label: string;
  language: 'gherkin' | 'openapi';
  value: string;
  onChange: (next: string) => void;
  placeholder?: string;
  metaText?: string;
  statusText?: string;
  statusTone?: 'nominal' | 'error' | 'neutral';
  actions?: React.ReactNode;
  minHeightClass?: string;
}

function highlightGherkinLine(line: string, lineIdx: number): React.ReactNode {
  const trimmed = line.trim();
  if (!trimmed) return '\n';

  if (trimmed.startsWith('#')) {
    return (
      <span key={lineIdx} className="text-slate-500 italic">
        {line}
        {'\n'}
      </span>
    );
  }

  if (trimmed.startsWith('@')) {
    return (
      <span key={lineIdx} className="text-violet-400">
        {line}
        {'\n'}
      </span>
    );
  }

  const headerMatch = line.match(/^(\s*)(Feature|Fonctionnalité|Scenario Outline|Plan du scénario|Scenario|Scénario|Background|Contexte):(.*)$/i);
  if (headerMatch) {
    return (
      <span key={lineIdx}>
        {headerMatch[1]}
        <span className="text-sky-400 font-semibold">{headerMatch[2]}:</span>
        <span className="text-amber-200">{headerMatch[3]}</span>
        {'\n'}
      </span>
    );
  }

  const stepMatch = line.match(/^(\s*)(Given|When|Then|And|But|Soit|Étant donné|Quand|Lorsque|Alors|Et|Mais)\b(.*)$/i);
  if (stepMatch) {
    const restParts = stepMatch[3].split(/("[^"]*")/g);
    return (
      <span key={lineIdx}>
        {stepMatch[1]}
        <span className="text-blue-400 font-medium">{stepMatch[2]}</span>
        {restParts.map((part, pIdx) =>
          part.startsWith('"') && part.endsWith('"') ? (
            <span key={pIdx} className="text-emerald-300">
              {part}
            </span>
          ) : (
            <span key={pIdx} className="text-slate-200">
              {part}
            </span>
          ),
        )}
        {'\n'}
      </span>
    );
  }

  if (/^SCEN-[A-Za-z0-9_-]+$/.test(trimmed)) {
    return (
      <span key={lineIdx} className="text-teal-300 font-medium">
        {line}
        {'\n'}
      </span>
    );
  }

  return (
    <span key={lineIdx} className="text-slate-200">
      {line}
      {'\n'}
    </span>
  );
}

function highlightOpenApiLine(line: string, lineIdx: number): React.ReactNode {
  const trimmed = line.trim();
  if (!trimmed) return '\n';

  if (trimmed.startsWith('#')) {
    return (
      <span key={lineIdx} className="text-slate-500 italic">
        {line}
        {'\n'}
      </span>
    );
  }

  const kvMatch = line.match(/^(\s*)(-?\s*)([A-Za-z0-9_./{}-]+|"[^"]+")(\s*:\s*)(.*)$/);
  if (kvMatch) {
    const [, indent, dash, key, sep, val] = kvMatch;
    const isHttpMethod = /^(get|post|put|patch|delete|head|options)$/i.test(key.replace(/"/g, ''));
    return (
      <span key={lineIdx}>
        {indent}
        <span className="text-slate-500">{dash}</span>
        <span className={isHttpMethod ? 'text-amber-300 font-semibold' : 'text-sky-300'}>{key}</span>
        <span className="text-slate-500">{sep}</span>
        <span className={val.startsWith('"') || val.startsWith("'") ? 'text-emerald-300' : 'text-slate-200'}>
          {val}
        </span>
        {'\n'}
      </span>
    );
  }

  return (
    <span key={lineIdx} className="text-slate-200">
      {line}
      {'\n'}
    </span>
  );
}

export function CodeEditor({
  id,
  label,
  language,
  value,
  onChange,
  placeholder,
  metaText,
  statusText,
  statusTone = 'neutral',
  actions,
  minHeightClass = 'min-h-[210px]',
}: CodeEditorProps) {
  const gutterRef = useRef<HTMLDivElement>(null);
  const highlightRef = useRef<HTMLPreElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const lines = value.split('\n');
  const lineCount = Math.max(lines.length, 1);

  const handleScroll = () => {
    const ta = textareaRef.current;
    if (!ta) return;
    if (gutterRef.current) {
      gutterRef.current.scrollTop = ta.scrollTop;
    }
    if (highlightRef.current) {
      highlightRef.current.scrollTop = ta.scrollTop;
      highlightRef.current.scrollLeft = ta.scrollLeft;
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Tab') {
      e.preventDefault();
      const target = e.currentTarget;
      const start = target.selectionStart;
      const end = target.selectionEnd;
      const indent = '  ';
      const nextValue = value.substring(0, start) + indent + value.substring(end);
      onChange(nextValue);
      requestAnimationFrame(() => {
        target.selectionStart = start + indent.length;
        target.selectionEnd = start + indent.length;
      });
    }
  };

  const statusColorClass =
    statusTone === 'nominal'
      ? 'text-emerald-400'
      : statusTone === 'error'
        ? 'text-red-400'
        : 'text-slate-400';

  return (
    <section className="flex flex-col bg-[#111827] border border-slate-800 rounded-lg overflow-hidden">
      <div className="flex items-center justify-between gap-4 px-4 py-2.5 border-b border-slate-800 bg-[#151e2e]">
        <div className="flex items-center gap-3 min-w-0">
          <label htmlFor={id} className="text-sm font-medium text-slate-100 whitespace-nowrap shrink-0">
            {label}
          </label>
          {metaText && (
            <>
              <span className="text-slate-600 select-none" aria-hidden="true">
                ·
              </span>
              <span className="text-xs text-slate-400 font-mono tabular-nums truncate">{metaText}</span>
            </>
          )}
          {statusText && (
            <>
              <span className="text-slate-600 select-none" aria-hidden="true">
                ·
              </span>
              <span className={`text-xs font-medium truncate ${statusColorClass}`}>{statusText}</span>
            </>
          )}
        </div>
        {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
      </div>

      <div className={`relative flex flex-1 ${minHeightClass} max-h-[340px] bg-[#0d1424]`}>
        <div
          ref={gutterRef}
          aria-hidden="true"
          className="w-11 shrink-0 py-3 pr-2.5 text-right select-none overflow-hidden bg-[#0b101d] border-r border-slate-800/80 text-xs leading-6 font-mono tabular-nums text-slate-600"
        >
          {Array.from({length: lineCount}, (_, i) => (
            <div key={i}>{i + 1}</div>
          ))}
        </div>

        <div className="relative flex-1 min-w-0 overflow-hidden">
          <pre
            ref={highlightRef}
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 m-0 py-3 px-4 font-mono text-[13px] leading-6 whitespace-pre overflow-hidden select-none"
          >
            {lines.map((line, idx) =>
              language === 'gherkin' ? highlightGherkinLine(line, idx) : highlightOpenApiLine(line, idx),
            )}
          </pre>
          <textarea
            ref={textareaRef}
            id={id}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onScroll={handleScroll}
            onKeyDown={handleKeyDown}
            wrap="off"
            spellCheck={false}
            placeholder={placeholder}
            className="code-input relative z-10 w-full h-full resize-none bg-transparent py-3 px-4 text-[13px] leading-6 font-mono text-transparent caret-slate-100 placeholder-slate-600 focus:outline-none overflow-auto selection:bg-blue-500/30"
          />
        </div>
      </div>
    </section>
  );
}
