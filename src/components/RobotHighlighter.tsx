import React from 'react';

interface RobotHighlighterProps {
  code: string;
}

function renderRobotLine(line: string, lineIndex: number): React.ReactNode {
  const trimmed = line.trim();

  if (trimmed.startsWith('***') && trimmed.endsWith('***')) {
    return <span className="text-sky-400 font-semibold">{line}</span>;
  }

  if (trimmed.startsWith('#')) {
    return <span className="text-slate-500 italic">{line}</span>;
  }

  // Test case header (non-indented, non-section, non-comment)
  if (line.length > 0 && !line.startsWith(' ') && !line.startsWith('\t')) {
    return <span className="text-amber-300 font-medium">{line}</span>;
  }

  // Indented line: split on 2+ spaces or tabs to highlight tokens cleanly
  const segments = line.split(/(\s{2,}|\t+)/);
  let keywordTokenSeen = false;

  return segments.map((segment, idx) => {
    if (/^\s+$/.test(segment) || segment === '') {
      return <React.Fragment key={`${lineIndex}-${idx}`}>{segment}</React.Fragment>;
    }

    const segTrim = segment.trim();

    if (/^\[.+\]$/.test(segTrim)) {
      return (
        <span key={`${lineIndex}-${idx}`} className="text-violet-400 font-medium">
          {segment}
        </span>
      );
    }

    if (/^(FOR|IN|END|IF|ELSE|ELSE IF|RETURN|Library|Resource|Variables|Suite Setup|Suite Teardown|Documentation)$/i.test(segTrim)) {
      keywordTokenSeen = true;
      return (
        <span key={`${lineIndex}-${idx}`} className="text-sky-400 font-medium">
          {segment}
        </span>
      );
    }

    if (/^[$@&%]\{[^}]+\}/.test(segTrim)) {
      const hasAssign = segTrim.endsWith('=');
      return (
        <span key={`${lineIndex}-${idx}`} className={hasAssign ? 'text-teal-300' : 'text-emerald-300'}>
          {segment}
        </span>
      );
    }

    if (!keywordTokenSeen) {
      keywordTokenSeen = true;
      return (
        <span key={`${lineIndex}-${idx}`} className="text-blue-300">
          {segment}
        </span>
      );
    }

    return (
      <span key={`${lineIndex}-${idx}`} className="text-slate-200">
        {segment}
      </span>
    );
  });
}

export function RobotHighlighter({code}: RobotHighlighterProps) {
  const lines = code.replace(/\n$/, '').split('\n');

  return (
    <div className="font-mono text-[13px] leading-6 overflow-auto bg-[#0d1424] rounded-b-lg">
      <table className="w-full border-collapse">
        <tbody>
          {lines.map((line, idx) => (
            <tr key={idx} className="hover:bg-slate-800/30 transition-colors duration-100">
              <td className="w-11 shrink-0 select-none text-right pr-3 pl-2 py-0 text-xs text-slate-600 tabular-nums border-r border-slate-800/80 bg-[#0b101d] align-top">
                {idx + 1}
              </td>
              <td className="pl-4 pr-4 py-0 whitespace-pre text-slate-200 align-top">
                {renderRobotLine(line, idx)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
