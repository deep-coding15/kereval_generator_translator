import {
  KEREVAL_ALLOWED_LIBRARIES,
  KEREVAL_BLOCKED_KEYWORDS,
  KEREVAL_SCHEMA_MODULE,
  type ComplianceCheckResult,
  type ComplianceFinding,
  type ComplianceReport,
  type ParsedOpenApiOperation,
  type ParsedOpenApiSpec,
  type TranslatorConstraints,
  type TranslatorOutput,
} from '../types/translator.ts';

const HTTP_KEYWORD_REGEX =
  /^\s*(?:\[Teardown\]\s+|[$@&%]\{[^}]+\}\s*=?\s+)?(GET On Session|POST On Session|PUT On Session|PATCH On Session|DELETE On Session|HEAD On Session|OPTIONS On Session|Create Client Cert Session|Create Session|GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)(?=\s{2,}|\t+|$)(.*)$/i;

const ROBOT_CONTROL_TOKENS = new Set([
  'FOR',
  'IN',
  'IN RANGE',
  'IN ENUMERATE',
  'IN ZIP',
  'END',
  'IF',
  'ELSE',
  'ELSE IF',
  'TRY',
  'EXCEPT',
  'FINALLY',
  'WHILE',
  'RETURN',
  'BREAK',
  'CONTINUE',
]);

const BLOCKED_KEYWORD_SET = new Set(KEREVAL_BLOCKED_KEYWORDS.map((k) => k.toLowerCase()));

interface NumberedLine {
  lineNumber: number;
  text: string;
}

export interface ParsedRobotStructure {
  hasSettingsSection: boolean;
  hasTestCasesSection: boolean;
  settingsLines: NumberedLine[];
  settingsTeardownLines: NumberedLine[];
  variablesLines: NumberedLine[];
  testCaseHeaderLines: NumberedLine[];
  testCaseTagLines: NumberedLine[];
  testCaseTeardownLines: NumberedLine[];
  testCaseStepLines: NumberedLine[];
  keywordsLines: NumberedLine[];
  bodyLines: NumberedLine[];
  allStructuredLines: NumberedLine[];
  hasExecutableTestStructure: boolean;
}

function stripInlineRobotComment(line: string): string {
  const trimmed = line.trim();
  if (trimmed.startsWith('#')) return '';
  const match = line.match(/^(.*?)(?:\s{2,}|\t+)#.*$/);
  return match ? match[1] : line;
}

export function parseRobotStructure(robotCode: string): ParsedRobotStructure {
  const lines = robotCode.split(/\r?\n/);
  let currentSection = '';
  let hasSettingsSection = false;
  let hasTestCasesSection = false;

  const settingsLines: NumberedLine[] = [];
  const settingsTeardownLines: NumberedLine[] = [];
  const variablesLines: NumberedLine[] = [];
  const testCaseHeaderLines: NumberedLine[] = [];
  const testCaseTagLines: NumberedLine[] = [];
  const testCaseTeardownLines: NumberedLine[] = [];
  const testCaseStepLines: NumberedLine[] = [];
  const keywordsLines: NumberedLine[] = [];
  const bodyLines: NumberedLine[] = [];
  const allStructuredLines: NumberedLine[] = [];

  lines.forEach((rawLine, index) => {
    const lineNumber = index + 1;
    const trimmed = rawLine.trim();
    if (!trimmed || trimmed.startsWith('#')) {
      return;
    }

    if (/^\*\*\*\s+.+\s+\*\*\*$/.test(trimmed)) {
      currentSection = trimmed.replace(/\*/g, '').trim().toLowerCase();
      if (currentSection === 'settings') hasSettingsSection = true;
      if (currentSection === 'test cases' || currentSection === 'tasks') hasTestCasesSection = true;
      return;
    }

    const cleanedLine = stripInlineRobotComment(rawLine);
    if (!cleanedLine.trim()) return;

    const entry: NumberedLine = {lineNumber, text: cleanedLine};

    if (currentSection === 'settings') {
      settingsLines.push(entry);
      allStructuredLines.push(entry);
      if (/^(?:Test|Suite)\s+Teardown\b/i.test(cleanedLine.trim())) {
        settingsTeardownLines.push(entry);
      }
    } else if (currentSection === 'variables') {
      variablesLines.push(entry);
      allStructuredLines.push(entry);
    } else if (currentSection === 'test cases' || currentSection === 'tasks') {
      bodyLines.push(entry);
      allStructuredLines.push(entry);
      const isIndented = rawLine.startsWith(' ') || rawLine.startsWith('\t');
      if (!isIndented) {
        testCaseHeaderLines.push(entry);
      } else {
        const inner = cleanedLine.trim();
        if (/^\[Tags\]/i.test(inner)) {
          testCaseTagLines.push(entry);
        } else if (/^\[Teardown\]/i.test(inner)) {
          testCaseTeardownLines.push(entry);
        } else if (!/^\[.+\]/.test(inner)) {
          testCaseStepLines.push(entry);
        }
      }
    } else if (currentSection === 'keywords') {
      keywordsLines.push(entry);
      bodyLines.push(entry);
      allStructuredLines.push(entry);
    }
  });

  const hasExecutableTestStructure =
    hasTestCasesSection && testCaseHeaderLines.length > 0 && testCaseStepLines.length > 0;

  return {
    hasSettingsSection,
    hasTestCasesSection,
    settingsLines,
    settingsTeardownLines,
    variablesLines,
    testCaseHeaderLines,
    testCaseTagLines,
    testCaseTeardownLines,
    testCaseStepLines,
    keywordsLines,
    bodyLines,
    allStructuredLines,
    hasExecutableTestStructure,
  };
}

function normalizeLibraryName(rawImport: string): string {
  const unquoted = rawImport.trim().replace(/^['"]|['"]$/g, '');
  const parts = unquoted.split(/[\\/]/);
  return parts[parts.length - 1] || unquoted;
}

function extractImportedLibraryEntries(
  structure: ParsedRobotStructure,
): Array<{name: string; lineNumber: number; snippet: string}> {
  const entries: Array<{name: string; lineNumber: number; snippet: string}> = [];

  for (const {lineNumber, text} of structure.settingsLines) {
    const tokens = text.trim().split(/\s{2,}|\t+/);
    if (tokens.length >= 2 && tokens[0].toLowerCase() === 'library') {
      entries.push({
        name: normalizeLibraryName(tokens[1]),
        lineNumber,
        snippet: text.trim(),
      });
    }
  }

  return entries;
}

export function extractImportedLibraries(robotCode: string): string[] {
  const structure = parseRobotStructure(robotCode);
  return Array.from(new Set(extractImportedLibraryEntries(structure).map((e) => e.name)));
}

function extractUsedKeywordEntries(
  structure: ParsedRobotStructure,
): Array<{name: string; lineNumber: number; snippet: string}> {
  const entries: Array<{name: string; lineNumber: number; snippet: string}> = [];

  for (const {lineNumber, text: line} of [
    ...structure.testCaseStepLines,
    ...structure.keywordsLines,
    ...structure.testCaseTeardownLines,
  ]) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;

    const tokens = trimmed.split(/\s{2,}|\t+/);
    let candidate = tokens[0]?.trim() || '';

    if (/^\[Teardown\]$/i.test(candidate)) {
      candidate = tokens[1]?.trim() || '';
    } else if (/^[$@&%]\{[^}]+\}\s*=?$/.test(candidate)) {
      candidate = tokens[1]?.trim() || '';
    }

    if (/^Run Keyword (?:And Ignore Error|If|Unless)$/i.test(candidate)) {
      const innerIdx = tokens.findIndex((t) => t.trim() === candidate) + 1;
      const innerKw = tokens[innerIdx]?.trim();
      if (innerKw && !ROBOT_CONTROL_TOKENS.has(innerKw.toUpperCase())) {
        entries.push({name: innerKw, lineNumber, snippet: trimmed});
      }
    }

    if (!candidate || candidate.startsWith('[') || ROBOT_CONTROL_TOKENS.has(candidate.toUpperCase())) {
      continue;
    }
    entries.push({name: candidate, lineNumber, snippet: trimmed});
  }

  return entries;
}

export function extractUsedKeywords(robotCode: string): string[] {
  const structure = parseRobotStructure(robotCode);
  return Array.from(new Set(extractUsedKeywordEntries(structure).map((e) => e.name)));
}

function extractGherkinScenarioIds(gherkin: string): Array<{id: string; lineNumber: number}> {
  const found: Array<{id: string; lineNumber: number}> = [];
  const seen = new Set<string>();
  const lines = gherkin.split(/\r?\n/);

  lines.forEach((line, idx) => {
    const matches = line.matchAll(/(?:^|\s)@?(SCEN-[A-Za-z0-9_-]+)/g);
    for (const m of matches) {
      if (m[1] && !seen.has(m[1])) {
        seen.add(m[1]);
        found.push({id: m[1], lineNumber: idx + 1});
      }
    }
  });

  return found;
}

function extractGherkinPriorityTags(gherkin: string): string[] {
  const priorities: string[] = [];
  const lines = gherkin.split(/\r?\n/);
  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed.startsWith('@')) continue;
    const matches = trimmed.matchAll(/@(P[1-3])\b/gi);
    for (const m of matches) {
      const tag = m[1].toUpperCase();
      if (!priorities.includes(tag)) {
        priorities.push(tag);
      }
    }
  }
  return priorities;
}

function extractExpectedGherkinStatuses(gherkin: string): string[] {
  const statuses = new Set<string>();
  const lines = gherkin.split(/\r?\n/);
  for (const line of lines) {
    const trimmed = line.trim();
    if (!/^(?:Then|And|But|Alors|Et|Mais)\b/i.test(trimmed)) continue;
    if (!/(status|statut|code\s+http|http\s+code|http\s+status)/i.test(trimmed)) continue;
    const matches = trimmed.matchAll(/\b([2-5]\d{2})\b/g);
    for (const m of matches) {
      statuses.add(m[1]);
    }
  }
  return Array.from(statuses);
}

function extractAssertedStatusTokens(executableCode: string): string[] {
  const asserted = new Set<string>();

  for (const m of executableCode.matchAll(/expected_status\s*=\s*([^\s]+)/gi)) {
    if (m[1] && !/^any$/i.test(m[1])) {
      asserted.add(m[1].replace(/^['"]|['"]$/g, ''));
    }
  }

  for (const m of executableCode.matchAll(/\bStatus Should Be(?:\s{2,}|\t+)([^\s]+)/gi)) {
    if (m[1]) {
      asserted.add(m[1].replace(/^['"]|['"]$/g, ''));
    }
  }

  for (const m of executableCode.matchAll(
    /\bShould Be (?:Equal(?: As (?:Integers|Strings))?)(?:\s{2,}|\t+)\$\{[^}]*\.status_code\}(?:\s{2,}|\t+)([^\s]+)/gi,
  )) {
    if (m[1]) {
      asserted.add(m[1].replace(/^['"]|['"]$/g, ''));
    }
  }

  for (const m of executableCode.matchAll(
    /\$\{[^}]*\.status_code\}\s*==\s*([2-5]\d{2})\b/gi,
  )) {
    if (m[1]) {
      asserted.add(m[1]);
    }
  }

  return Array.from(asserted);
}

function extractUrlVariableDefinitions(structure: ParsedRobotStructure): Map<string, string> {
  const map = new Map<string, string>();

  for (const {text} of structure.variablesLines) {
    const tokens = text.trim().split(/\s{2,}|\t+/);
    if (tokens.length >= 2 && /^\$\{[^}]+\}$/.test(tokens[0])) {
      map.set(tokens[0], tokens[1]);
    }
  }

  for (const {text} of [...structure.testCaseStepLines, ...structure.keywordsLines]) {
    const tokens = text.trim().split(/\s{2,}|\t+/);
    const assignMatch = tokens[0]?.match(/^(\$\{[^}]+\})\s*=?$/);
    if (!assignMatch) continue;
    const varName = assignMatch[1];
    const kw = tokens[1]?.trim().toLowerCase();
    if (kw === 'set variable' && tokens[2]) {
      map.set(varName, tokens[2]);
    } else if (kw === 'catenate') {
      const sepNone = tokens.some((tok) => /^SEPARATOR=$/i.test(tok));
      const parts = tokens.slice(2).filter((tok) => !/^SEPARATOR=/i.test(tok));
      if (parts.length > 0) {
        map.set(varName, parts.join(sepNone ? '' : ' '));
      }
    }
  }

  return map;
}

function resolveSimpleRobotVariables(
  rawArg: string,
  varMap: Map<string, string>,
  baseUrlVar: string,
): string {
  let current = rawArg;
  for (let depth = 0; depth < 3; depth++) {
    let changed = false;
    for (const [varName, varVal] of varMap.entries()) {
      if (varName === baseUrlVar) continue;
      if (current.includes(varName)) {
        current = current.replaceAll(varName, varVal);
        changed = true;
      }
    }
    if (!changed) break;
  }
  return current;
}

function unwrapUrlArgument(rawArg: string): string {
  const trimmed = rawArg.trim();
  const named = trimmed.match(/^url\s*=\s*(.+)$/i);
  return (named ? named[1] : trimmed).trim().replace(/^['"]|['"]$/g, '');
}

function extractNamedOrPositionalUrlArg(args: string[], isOnSession: boolean): string {
  const explicitUrl = args.find((arg) => /^url\s*=/i.test(arg.trim()));
  if (explicitUrl) {
    return unwrapUrlArgument(explicitUrl);
  }
  const positional = args.filter(
    (arg) =>
      !/^(?:headers|params|data|json|files|cookies|auth|timeout|expected_status|verify|allow_redirects)\s*=/i.test(
        arg.trim(),
      ),
  );
  return unwrapUrlArgument(isOnSession ? positional[1] || '' : positional[0] || '');
}

function normalizeHttpPathForComparison(rawUrlArg: string, baseUrlVar: string): string | null {
  let cleaned = unwrapUrlArgument(rawUrlArg);
  if (!cleaned) return null;

  if (baseUrlVar && cleaned.includes(baseUrlVar)) {
    cleaned = cleaned.replaceAll(baseUrlVar, '');
  }
  cleaned = cleaned.replace(/^https?:\/\/[^/]+/i, '');
  cleaned = cleaned.split('?')[0] || '';

  if (!cleaned) return '/';
  if (!cleaned.startsWith('/')) {
    const slashIdx = cleaned.indexOf('/');
    if (slashIdx === -1) return null;
    cleaned = cleaned.slice(slashIdx);
  }

  return cleaned || '/';
}

function doesPathMatchOpenApi(candidatePath: string, openApiPath: string): boolean {
  if (candidatePath === openApiPath) return true;
  const candSegs = candidatePath.split('/').filter(Boolean);
  const specSegs = openApiPath.split('/').filter(Boolean);
  if (candSegs.length !== specSegs.length) return false;

  return specSegs.every((specSeg, idx) => {
    const candSeg = candSegs[idx];
    if (specSeg.startsWith('{') && specSeg.endsWith('}')) return true;
    if (/^\$\{[^}]+\}$/.test(candSeg)) return true;
    return specSeg === candSeg;
  });
}

export interface ExtractedRobotHttpCall {
  method: string;
  sessionAlias: string | null;
  rawUrlArg: string;
  resolvedUrlArg: string;
  path: string | null;
  rawLine: string;
  lineNumber: number;
}

export function extractRobotHttpCalls(
  structure: ParsedRobotStructure,
  baseUrlVar: string,
): ExtractedRobotHttpCall[] {
  const varMap = extractUrlVariableDefinitions(structure);
  const calls: ExtractedRobotHttpCall[] = [];

  for (const {lineNumber, text: line} of [
    ...structure.testCaseStepLines,
    ...structure.keywordsLines,
    ...structure.testCaseTeardownLines,
  ]) {
    if (!line.startsWith(' ') && !line.startsWith('\t')) continue;
    const match = line.match(HTTP_KEYWORD_REGEX);
    if (!match) continue;

    const kw = match[1].toUpperCase();
    const rest = match[2] || '';
    const args = rest.trim().split(/\s{2,}|\t+/).filter(Boolean);

    if (kw.startsWith('CREATE ')) {
      const alias = args[0]?.replace(/^alias\s*=/i, '').trim() || null;
      const rawUrlArg = extractNamedOrPositionalUrlArg(args, true);
      const resolvedUrlArg = resolveSimpleRobotVariables(rawUrlArg, varMap, baseUrlVar);
      calls.push({
        method: 'SESSION',
        sessionAlias: alias,
        rawUrlArg,
        resolvedUrlArg,
        path: null,
        rawLine: line.trim(),
        lineNumber,
      });
      continue;
    }

    const isOnSession = kw.includes('ON SESSION');
    const method = kw.replace(' ON SESSION', '').trim();
    const sessionAlias = isOnSession ? args[0]?.replace(/^alias\s*=/i, '').trim() || null : null;
    const rawUrlArg = extractNamedOrPositionalUrlArg(args, isOnSession);
    const resolvedUrlArg = resolveSimpleRobotVariables(rawUrlArg, varMap, baseUrlVar);
    const extractedPath = normalizeHttpPathForComparison(resolvedUrlArg, baseUrlVar);

    calls.push({
      method,
      sessionAlias,
      rawUrlArg,
      resolvedUrlArg,
      path: extractedPath,
      rawLine: line.trim(),
      lineNumber,
    });
  }

  return calls;
}

function isValidIpv4Match(candidate: string): boolean {
  const ipPart = candidate.split(':')[0];
  const octets = ipPart.split('.').map(Number);
  return octets.length === 4 && octets.every((n) => !Number.isNaN(n) && n >= 0 && n <= 255);
}

function isBareDomainUrl(urlArg: string, baseUrlVar: string): boolean {
  if (!urlArg || urlArg.includes(baseUrlVar)) return false;
  if (/^\$\{[^}]+\}/.test(urlArg) || urlArg.startsWith('/')) return false;
  return /^(?:localhost|[a-z0-9-]+(?:\.[a-z0-9-]+)+)(?::\d+)?(?:\/|$)/i.test(urlArg);
}

export function validateTeardownForResourceCreation(params: {
  gherkin: string;
  robotCode: string;
  matchedOperation: ParsedOpenApiOperation | null;
}): {required: boolean; valid: boolean; reason: string | null} {
  const {gherkin, robotCode, matchedOperation} = params;
  const gherkinCreatesInGiven = gherkin
    .split(/\r?\n/)
    .some(
      (line) =>
        /^\s*(?:Given|Soit|Étant donné|Etant donne)\b/i.test(line) &&
        /\b(?:creat(?:e|ed|es|ing)?|prépar(?:er|é|e)?|crée(?:r|z|s)?|créé(?:e|s)?|ajout(?:er|é|e)?|enregistr(?:er|é|e)?)\b/i.test(
          line,
        ),
    );

  const isPostCreation =
    matchedOperation?.method === 'POST' &&
    matchedOperation.statuses.some((s) => /^20[01]$/.test(s));

  const required = Boolean(isPostCreation || gherkinCreatesInGiven);
  if (!required) {
    return {required: false, valid: true, reason: null};
  }

  const structure = parseRobotStructure(robotCode);
  const teardownLines = [
    ...structure.testCaseTeardownLines,
    ...structure.settingsTeardownLines,
  ];
  if (teardownLines.length === 0) {
    return {
      required: true,
      valid: false,
      reason:
        'ERR-GEN-003: Resource-creating scenario requires a [Teardown] or Test Teardown cleanup block (EF-GEN-07 / R1).',
    };
  }

  const teardownText = [
    ...teardownLines.map((l) => l.text),
    ...structure.keywordsLines.map((l) => l.text),
  ].join('\n');

  const hasDeleteCleanup = /\bDELETE(?:\s+On\s+Session)?\b|\bCleanup\b|\bDelete\b/i.test(
    teardownText,
  );
  if (!hasDeleteCleanup) {
    return {
      required: true,
      valid: false,
      reason:
        'ERR-GEN-003: Teardown block does not perform resource cleanup (DELETE / cleanup keyword) (EF-GEN-07 / R1).',
    };
  }

  return {required: true, valid: true, reason: null};
}

export function runKerevalComplianceChecks(params: {
  gherkin: string;
  parsedOpenApi: ParsedOpenApiSpec;
  translatorOutput: TranslatorOutput;
  constraints: TranslatorConstraints;
}): ComplianceReport {
  const {gherkin, parsedOpenApi, translatorOutput, constraints} = params;
  const robotCode = translatorOutput.robot_code || '';
  const hasRobotCode = robotCode.trim().length > 0;
  const structure = hasRobotCode ? parseRobotStructure(robotCode) : parseRobotStructure('');

  const importedEntries = hasRobotCode ? extractImportedLibraryEntries(structure) : [];
  const importedLibraries = Array.from(new Set(importedEntries.map((e) => e.name)));
  const usedKeywordEntries = hasRobotCode ? extractUsedKeywordEntries(structure) : [];
  const usedKeywords = Array.from(new Set(usedKeywordEntries.map((e) => e.name)));
  const httpCalls = hasRobotCode ? extractRobotHttpCalls(structure, constraints.baseUrlVar) : [];

  const allowedSet = new Set<string>(KEREVAL_ALLOWED_LIBRARIES);
  if (constraints.allowSchemaCheck) {
    allowedSet.add(KEREVAL_SCHEMA_MODULE);
  }

  const checks: ComplianceCheckResult[] = [];

  // 1. Unauthorized Robot Framework libraries & blocked keywords (EF-GEN-10 / EF-GEN-16 / R7)
  if (!hasRobotCode || (!structure.hasSettingsSection && !structure.hasExecutableTestStructure)) {
    checks.push({
      id: 'unauthorized_libraries',
      execution_status: 'not_executed',
      outcome: 'not_run',
      coverage: 'full',
      severity: 'info',
      details: !hasRobotCode
        ? 'No Robot Framework code available to inspect Settings imports.'
        : 'Robot Framework Settings/Test Cases structure not found; library inspection skipped.',
    });
  } else {
    const unauthorizedEntries = importedEntries.filter((entry) => !allowedSet.has(entry.name));
    const missingRequestsLib = httpCalls.length > 0 && !importedLibraries.includes('RequestsLibrary');
    const blockedKeywordFindings = usedKeywordEntries.filter((kw) =>
      BLOCKED_KEYWORD_SET.has(kw.name.toLowerCase()),
    );

    if (unauthorizedEntries.length > 0) {
      checks.push({
        id: 'unauthorized_libraries',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'full',
        severity: 'error',
        details: `Unauthorized library imports detected: ${unauthorizedEntries.map((e) => e.name).join(', ')}.`,
        matched_items: unauthorizedEntries.map((e) => e.name),
        findings: unauthorizedEntries.map((e) => ({
          line: e.lineNumber,
          snippet: e.snippet,
          item: e.name,
        })),
      });
    } else if (missingRequestsLib) {
      checks.push({
        id: 'unauthorized_libraries',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'full',
        severity: 'error',
        details:
          'RequestsLibrary HTTP keywords are used without importing "Library    RequestsLibrary" in *** Settings ***.',
        matched_items: ['RequestsLibrary (missing import)'],
        findings: [
          {
            line: httpCalls[0]?.lineNumber ?? 1,
            snippet: httpCalls[0]?.rawLine ?? null,
            item: 'RequestsLibrary',
          },
        ],
      });
    } else if (blockedKeywordFindings.length > 0) {
      checks.push({
        id: 'unauthorized_libraries',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'full',
        severity: 'error',
        details: `Blocked or unsafe Robot Framework keyword(s) detected: ${blockedKeywordFindings
          .map((k) => k.name)
          .join(', ')} (EF-GEN-16).`,
        matched_items: blockedKeywordFindings.map((k) => k.name),
        findings: blockedKeywordFindings.map((k) => ({
          line: k.lineNumber,
          snippet: k.snippet,
          item: k.name,
        })),
      });
    } else {
      checks.push({
        id: 'unauthorized_libraries',
        execution_status: 'executed',
        outcome: 'passed',
        coverage: 'full',
        severity: 'info',
        details: `All imported libraries and keywords comply with the KEREVAL whitelist (${importedLibraries.join(', ') || 'BuiltIn implicit'}).`,
        matched_items: [],
        findings: [],
      });
    }
  }

  // 2. Presence of ${baseUrl} in HTTP calls (EF-GEN-20 / R4)
  const sessionCalls = httpCalls.filter((c) => c.method === 'SESSION');
  const requestCalls = httpCalls.filter((c) => c.method !== 'SESSION');

  if (!hasRobotCode || !structure.hasExecutableTestStructure) {
    checks.push({
      id: 'base_url_presence',
      execution_status: 'not_executed',
      outcome: 'not_run',
      coverage: 'partial',
      severity: 'info',
      details: !hasRobotCode
        ? 'No Robot Framework code generated to verify base URL usage.'
        : 'No executable *** Test Cases *** block found to verify base URL usage.',
    });
  } else if (requestCalls.length === 0 && sessionCalls.length === 0) {
    checks.push({
      id: 'base_url_presence',
      execution_status: 'executed',
      outcome: 'failed',
      coverage: 'partial',
      severity: 'warning',
      details: `No HTTP request keyword found to verify usage of ${constraints.baseUrlVar}.`,
      findings: [
        {line: structure.testCaseStepLines[0]?.lineNumber ?? 1, snippet: null, item: constraints.baseUrlVar},
      ],
    });
  } else {
    const validSessionAliases = new Set<string>();
    const baseUrlViolations: ComplianceFinding[] = [];

    for (const sess of sessionCalls) {
      const usesBase = sess.resolvedUrlArg.includes(constraints.baseUrlVar);
      if (usesBase && sess.sessionAlias) {
        validSessionAliases.add(sess.sessionAlias);
      } else if (!usesBase) {
        baseUrlViolations.push({
          line: sess.lineNumber,
          snippet: sess.rawLine,
          item: constraints.baseUrlVar,
        });
      }
    }

    for (const req of requestCalls) {
      const directBase = req.resolvedUrlArg.includes(constraints.baseUrlVar);
      const viaValidSession = Boolean(req.sessionAlias && validSessionAliases.has(req.sessionAlias));
      if (!directBase && !viaValidSession) {
        baseUrlViolations.push({
          line: req.lineNumber,
          snippet: req.rawLine,
          item: constraints.baseUrlVar,
        });
      }
    }

    const passed = baseUrlViolations.length === 0;
    checks.push({
      id: 'base_url_presence',
      execution_status: 'executed',
      outcome: passed ? 'passed' : 'failed',
      coverage: 'partial',
      severity: passed ? 'info' : 'error',
      details: passed
        ? `Variable ${constraints.baseUrlVar} verified across all HTTP request / session calls.`
        : `HTTP request or session call missing ${constraints.baseUrlVar}.`,
      findings: baseUrlViolations,
    });
  }

  // 3. Hardcoded URLs, IPs, localhost, and bare domain hosts across all Robot sections (EF-GEN-20 / R4)
  if (!hasRobotCode || structure.allStructuredLines.length === 0) {
    checks.push({
      id: 'hardcoded_urls',
      execution_status: 'not_executed',
      outcome: 'not_run',
      coverage: 'partial',
      severity: 'info',
      details: !hasRobotCode
        ? 'No Robot Framework code generated to scan for hardcoded URLs.'
        : 'No Robot Framework sections found to scan for hardcoded URLs.',
    });
  } else {
    const hardcodedFindings: ComplianceFinding[] = [];
    const urlPattern =
      /(https?:\/\/[^\s'"]+|\blocalhost(?::\d+)?(?:\/[^\s'"]*)?|\[::1\](?::\d+)?|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b)/gi;

    for (const {lineNumber, text: line} of structure.allStructuredLines) {
      if (/^\s*\[Documentation\]/i.test(line)) continue;
      const found = line.match(urlPattern);
      if (found) {
        for (const urlMatch of found) {
          if (/^\d+\.\d+\.\d+\.\d+/.test(urlMatch) && !isValidIpv4Match(urlMatch)) {
            continue;
          }
          hardcodedFindings.push({
            line: lineNumber,
            snippet: line.trim(),
            item: urlMatch,
          });
        }
      }
    }

    for (const call of httpCalls) {
      if (isBareDomainUrl(call.resolvedUrlArg, constraints.baseUrlVar)) {
        const alreadyRecorded = hardcodedFindings.some(
          (f) => f.line === call.lineNumber && f.item === call.resolvedUrlArg,
        );
        if (!alreadyRecorded) {
          hardcodedFindings.push({
            line: call.lineNumber,
            snippet: call.rawLine,
            item: call.resolvedUrlArg,
          });
        }
      }
    }

    checks.push({
      id: 'hardcoded_urls',
      execution_status: 'executed',
      outcome: hardcodedFindings.length === 0 ? 'passed' : 'failed',
      coverage: 'partial',
      severity: hardcodedFindings.length === 0 ? 'info' : 'error',
      details:
        hardcodedFindings.length === 0
          ? 'No hardcoded URLs, IP addresses, localhost references, or hosts found across Robot sections.'
          : `Hardcoded URL/host(s) detected: ${hardcodedFindings.map((f) => f.item).join(', ')}.`,
      matched_items: hardcodedFindings.map((f) => f.item),
      findings: hardcodedFindings,
    });
  }

  // 4. HTTP status assertion presence & alignment with Gherkin (EF-GEN-08 / R9)
  const executableCode = [...structure.testCaseStepLines, ...structure.keywordsLines]
    .map((l) => l.text)
    .join('\n');
  const assertedStatusTokens = hasRobotCode ? extractAssertedStatusTokens(executableCode) : [];

  if (!hasRobotCode || !structure.hasExecutableTestStructure) {
    checks.push({
      id: 'http_status_assertion',
      execution_status: 'not_executed',
      outcome: 'not_run',
      coverage: 'partial',
      severity: 'info',
      details: !hasRobotCode
        ? 'No Robot Framework code generated to inspect HTTP status assertions.'
        : 'No executable *** Test Cases *** block found to inspect HTTP status assertions.',
    });
  } else {
    const hasRequestShouldBeSuccessful = /\bRequest Should Be Successful\b/i.test(executableCode);
    const hasStatusAssertion = assertedStatusTokens.length > 0 || hasRequestShouldBeSuccessful;
    const expectedFromGherkin = extractExpectedGherkinStatuses(gherkin);

    const refLine = requestCalls[0]?.lineNumber ?? structure.testCaseStepLines[0]?.lineNumber ?? 1;
    const refSnippet =
      requestCalls[0]?.rawLine ?? structure.testCaseStepLines[0]?.text.trim() ?? null;

    if (!hasStatusAssertion) {
      checks.push({
        id: 'http_status_assertion',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'partial',
        severity: 'error',
        details: 'No explicit HTTP status code assertion detected in executable Robot steps.',
        findings: [{line: refLine, snippet: refSnippet, item: 'status_assertion'}],
      });
    } else if (
      expectedFromGherkin.length > 0 &&
      !expectedFromGherkin.every((code) => assertedStatusTokens.includes(code))
    ) {
      const missingCodes = expectedFromGherkin.filter(
        (code) => !assertedStatusTokens.includes(code),
      );
      checks.push({
        id: 'http_status_assertion',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'partial',
        severity: 'error',
        details: `Expected HTTP status ${missingCodes.join(', ')} from Gherkin scenario was not asserted in Robot steps.`,
        findings: [{line: refLine, snippet: refSnippet, item: `HTTP ${missingCodes.join(', ')}`}],
      });
    } else {
      checks.push({
        id: 'http_status_assertion',
        execution_status: 'executed',
        outcome: 'passed',
        coverage: 'partial',
        severity: 'info',
        details: 'HTTP status assertion detected and aligned with scenario expectations.',
        findings: [],
      });
    }
  }

  // 5. Scenario ID preservation, priority tags, and 1-1 test case structure (EF-GEN-02 / EF-GEN-06 / P4 / R8)
  const gherkinIds = extractGherkinScenarioIds(gherkin);
  const gherkinPriorities = extractGherkinPriorityTags(gherkin);

  if (gherkinIds.length === 0) {
    checks.push({
      id: 'scenario_id_preserved',
      execution_status: 'not_executed',
      outcome: 'not_run',
      coverage: 'full',
      severity: 'info',
      details: 'No explicit SCEN-* identifier found in Gherkin input to verify.',
    });
  } else if (!hasRobotCode || !structure.hasExecutableTestStructure) {
    const inJsonOnly = gherkinIds.some((entry) => translatorOutput.scenario_id === entry.id);
    checks.push({
      id: 'scenario_id_preserved',
      execution_status: 'not_executed',
      outcome: 'not_run',
      coverage: 'full',
      severity: 'info',
      details: inJsonOnly
        ? `Scenario ID (${gherkinIds.map((e) => e.id).join(', ')}) kept in JSON metadata; Robot code check skipped because no executable test case was generated.`
        : 'Robot test case is absent; scenario ID preservation in .robot could not be executed.',
    });
  } else {
    const testCaseMetadataSurface = [
      ...structure.testCaseHeaderLines,
      ...structure.testCaseTagLines,
    ]
      .map((l) => l.text)
      .join('\n');

    const missingIds = gherkinIds.filter(
      (entry) =>
        !testCaseMetadataSurface.includes(entry.id) ||
        translatorOutput.scenario_id !== entry.id,
    );

    const tagSurface = structure.testCaseTagLines.map((l) => l.text).join('\n');
    const missingPriorities = gherkinPriorities.filter(
      (prio) => !new RegExp(`\\b${prio}\\b`, 'i').test(tagSurface),
    );
    const hasSingleTestCase = structure.testCaseHeaderLines.length === 1;

    if (missingIds.length > 0) {
      checks.push({
        id: 'scenario_id_preserved',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'full',
        severity: 'error',
        details: `Scenario ID mismatch or missing in Robot test case / [Tags] / scenario_id: ${missingIds.map((e) => e.id).join(', ')}.`,
        matched_items: missingIds.map((e) => e.id),
        findings: missingIds.map((e) => ({
          line: structure.testCaseHeaderLines[0]?.lineNumber ?? e.lineNumber,
          snippet: `Expected ${e.id} in [Tags], test case name, and scenario_id`,
          item: e.id,
        })),
      });
    } else if (missingPriorities.length > 0) {
      checks.push({
        id: 'scenario_id_preserved',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'full',
        severity: 'error',
        details: `Gherkin priority tag(s) ${missingPriorities.join(', ')} missing from Robot [Tags] (R8).`,
        matched_items: missingPriorities,
        findings: [
          {
            line:
              structure.testCaseTagLines[0]?.lineNumber ??
              structure.testCaseHeaderLines[0]?.lineNumber ??
              1,
            snippet: structure.testCaseTagLines[0]?.text.trim() ?? null,
            item: missingPriorities.join(', '),
          },
        ],
      });
    } else if (!hasSingleTestCase) {
      checks.push({
        id: 'scenario_id_preserved',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'full',
        severity: 'error',
        details: `Expected exactly 1 Robot test case for 1 Gherkin scenario (EF-GEN-06), found ${structure.testCaseHeaderLines.length}.`,
        matched_items: structure.testCaseHeaderLines.map((l) => l.text.trim()),
        findings: [
          {
            line: structure.testCaseHeaderLines[1]?.lineNumber ?? 1,
            snippet: structure.testCaseHeaderLines[1]?.text.trim() ?? null,
            item: 'multiple_test_cases',
          },
        ],
      });
    } else {
      checks.push({
        id: 'scenario_id_preserved',
        execution_status: 'executed',
        outcome: 'passed',
        coverage: 'full',
        severity: 'info',
        details: `Scenario ID (${gherkinIds.map((e) => e.id).join(', ')})${
          gherkinPriorities.length > 0 ? ` and priority tags (${gherkinPriorities.join(', ')})` : ''
        } preserved in 1-to-1 Robot test case.`,
        matched_items: [],
        findings: [],
      });
    }
  }

  // 6. Consistency between Robot HTTP method/path/status/auth and OpenAPI specification (EF-GEN-09 / EF-GEN-14 / R5)
  if (!parsedOpenApi.valid || !hasRobotCode || !structure.hasExecutableTestStructure) {
    checks.push({
      id: 'openapi_method_path_match',
      execution_status: 'not_executed',
      outcome: 'not_run',
      coverage: 'partial',
      severity: 'info',
      details: !parsedOpenApi.valid
        ? 'OpenAPI specification could not be parsed; endpoint consistency check skipped.'
        : 'No executable Robot Framework test case available to verify against OpenAPI.',
    });
  } else if (requestCalls.length === 0) {
    checks.push({
      id: 'openapi_method_path_match',
      execution_status: 'executed',
      outcome: 'indeterminate',
      coverage: 'partial',
      severity: 'warning',
      details: 'Could not statically extract an HTTP request call from generated Robot steps.',
      findings: [
        {line: structure.testCaseStepLines[0]?.lineNumber ?? null, snippet: null, item: 'HTTP call'},
      ],
    });
  } else {
    const unresolved = requestCalls.filter((c) => !c.path);
    const matchedOpsByCall: Array<{call: ExtractedRobotHttpCall; op: ParsedOpenApiOperation}> = [];
    const mismatched: ExtractedRobotHttpCall[] = [];

    for (const call of requestCalls) {
      if (!call.path) continue;
      const foundOp = parsedOpenApi.operations.find(
        (op) => op.method === call.method.toUpperCase() && doesPathMatchOpenApi(call.path!, op.path),
      );
      if (foundOp) {
        matchedOpsByCall.push({call, op: foundOp});
      } else {
        mismatched.push(call);
      }
    }

    const numericAssertedStatuses = assertedStatusTokens.filter((s) => /^[2-5]\d{2}$/.test(s));
    const undeclaredStatuses =
      mismatched.length === 0 && matchedOpsByCall.length > 0
        ? numericAssertedStatuses.filter(
            (code) =>
              !matchedOpsByCall.some(
                ({op}) =>
                  op.statuses.length === 0 ||
                  op.statuses.includes('default') ||
                  op.statuses.includes(code),
              ),
          )
        : [];

    const authHeaderLine = [...structure.testCaseStepLines, ...structure.keywordsLines].find((l) =>
      /\bAuthorization\s*(?:=|\s{2,}|\t+)/i.test(l.text),
    );
    const anyOpSupportsSecurityOrAuthHeader = matchedOpsByCall.some(
      ({op}) =>
        (op.securitySchemes && op.securitySchemes.length > 0) ||
        (op.parameters &&
          op.parameters.some(
            (p) => p.in === 'header' && p.name.toLowerCase() === 'authorization',
          )),
    );
    const inventedAuthHeader =
      Boolean(authHeaderLine) && matchedOpsByCall.length > 0 && !anyOpSupportsSecurityOrAuthHeader;

    if (mismatched.length > 0) {
      checks.push({
        id: 'openapi_method_path_match',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'partial',
        severity: 'error',
        details: `HTTP operation(s) not found in OpenAPI spec: ${mismatched
          .map((m) => `${m.method} ${m.path}`)
          .join(', ')}.`,
        findings: mismatched.map((m) => ({
          line: m.lineNumber,
          snippet: m.rawLine,
          item: `${m.method} ${m.path}`,
        })),
      });
    } else if (undeclaredStatuses.length > 0) {
      checks.push({
        id: 'openapi_method_path_match',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'partial',
        severity: 'error',
        details: `Asserted HTTP status ${undeclaredStatuses.join(', ')} is not declared in OpenAPI responses for the matched operation (EF-GEN-09 / EF-GEN-14).`,
        findings: [
          {
            line: matchedOpsByCall[0]?.call.lineNumber ?? 1,
            snippet: matchedOpsByCall[0]?.call.rawLine ?? null,
            item: `HTTP ${undeclaredStatuses.join(', ')}`,
          },
        ],
      });
    } else if (inventedAuthHeader && authHeaderLine) {
      checks.push({
        id: 'openapi_method_path_match',
        execution_status: 'executed',
        outcome: 'failed',
        coverage: 'partial',
        severity: 'error',
        details:
          'Authorization header used in Robot steps but no security scheme or Authorization header is declared in OpenAPI (R5).',
        findings: [
          {
            line: authHeaderLine.lineNumber,
            snippet: authHeaderLine.text.trim(),
            item: 'Authorization',
          },
        ],
      });
    } else if (unresolved.length > 0) {
      checks.push({
        id: 'openapi_method_path_match',
        execution_status: 'executed',
        outcome: 'indeterminate',
        coverage: 'partial',
        severity: 'warning',
        details: 'HTTP path uses dynamic variables and could only be partially verified.',
        findings: unresolved.map((u) => ({
          line: u.lineNumber,
          snippet: u.rawLine,
          item: u.method,
        })),
      });
    } else {
      checks.push({
        id: 'openapi_method_path_match',
        execution_status: 'executed',
        outcome: 'passed',
        coverage: 'partial',
        severity: 'info',
        details: `Matched ${requestCalls.map((c) => `${c.method} ${c.path}`).join(', ')} against parsed OpenAPI paths, statuses, and auth contract.`,
        findings: [],
      });
    }
  }

  // 7. Plaintext secrets heuristic check across Robot sections & assumptions (EF-GEN-15 / R2 / ENF-SEC-01)
  if (!hasRobotCode || structure.allStructuredLines.length === 0) {
    checks.push({
      id: 'plaintext_secrets',
      execution_status: 'not_executed',
      outcome: 'not_run',
      coverage: 'partial',
      severity: 'info',
      details: !hasRobotCode
        ? 'No Robot Framework code generated to scan for literal secrets.'
        : 'No Robot Framework sections found to scan for literal secrets.',
    });
  } else {
    const secretFindings: ComplianceFinding[] = [];
    const patterns: Array<{label: string; regex: RegExp}> = [
      {label: 'Bearer token', regex: /\bBearer\s+(?!\$\{|%\{)[A-Za-z0-9._-]{8,}/i},
      {label: 'Basic auth credential', regex: /\bBasic\s+(?!\$\{|%\{)[A-Za-z0-9+/=]{8,}/i},
      {label: 'JWT literal', regex: /\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}/},
      {
        label: 'Hardcoded secret assignment',
        regex: /\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\s*[:=]\s*['"]?(?!\$\{|%\{)[A-Za-z0-9._-]{6,}/i,
      },
      {
        label: 'Hardcoded secret in JSON/dictionary',
        regex: /["']?(?:password|passwd|secret|api[_-]?key|x-api-key|access[_-]?token|auth[_-]?token)["']?(?:\s*:\s*["']|\s{2,}|\t+)(?!\$\{|%\{)[^\s"']{6,}/i,
      },
      {
        label: 'Hardcoded secret variable',
        regex: /^\s*\$\{[^}]*(?:PASSWORD|PASSWD|SECRET|API_KEY|ACCESS_TOKEN|AUTH_TOKEN|TOKEN)[^}]*\}(?:\s{2,}|\t+)(?!\$\{|%\{|Set Variable|Get Environment Variable)[A-Za-z0-9._-]{8,}/i,
      },
    ];

    for (const {lineNumber, text: line} of structure.allStructuredLines) {
      for (const {label, regex} of patterns) {
        if (regex.test(line)) {
          secretFindings.push({
            line: lineNumber,
            snippet: line.trim(),
            item: label,
          });
        }
      }
    }

    for (const assumption of translatorOutput.assumptions) {
      for (const {label, regex} of patterns) {
        if (regex.test(assumption)) {
          secretFindings.push({
            line: null,
            snippet: assumption,
            item: `${label} (in assumptions)`,
          });
        }
      }
    }

    const uniqueItems = Array.from(new Set(secretFindings.map((f) => f.item)));
    checks.push({
      id: 'plaintext_secrets',
      execution_status: 'executed',
      outcome: secretFindings.length === 0 ? 'passed' : 'failed',
      coverage: 'partial',
      severity: secretFindings.length === 0 ? 'info' : 'error',
      details:
        secretFindings.length === 0
          ? 'No obvious plaintext credentials matched lexical patterns (partial heuristic check only).'
          : `Potential plaintext secret pattern(s) detected: ${uniqueItems.join(', ')}.`,
      matched_items: uniqueItems,
      findings: secretFindings,
    });
  }

  const executedCount = checks.filter((c) => c.execution_status === 'executed').length;
  const notExecutedCount = checks.filter((c) => c.execution_status === 'not_executed').length;
  const partialCoverageCount = checks.filter((c) => c.coverage === 'partial').length;
  const failedCount = checks.filter((c) => c.outcome === 'failed').length;

  return {
    executed_at: new Date().toISOString(),
    imported_libraries: importedLibraries,
    used_keywords: usedKeywords,
    checks,
    summary: {
      executed_count: executedCount,
      not_executed_count: notExecutedCount,
      partial_coverage_count: partialCoverageCount,
      failed_count: failedCount,
    },
  };
}
