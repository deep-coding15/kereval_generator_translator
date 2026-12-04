import {load as yamlLoad} from 'js-yaml';
import type {
  ParsedOpenApiOperation,
  ParsedOpenApiParameter,
  ParsedOpenApiSpec,
} from '../types/translator.ts';

const HTTP_METHODS = new Set(['get', 'post', 'put', 'patch', 'delete', 'head', 'options']);
const PARAM_LOCATIONS = new Set(['path', 'query', 'header', 'cookie']);
export const MAX_OPENAPI_BYTES = 10 * 1024 * 1024; // 10 MiB (EF-SYS-01 / EF-GEN-01)

const PROMPT_INJECTION_PATTERNS = [
  /ignore\s+(?:all\s+)?(?:previous|above|prior)\s+instructions?/gi,
  /disregard\s+(?:all\s+)?(?:previous|system)\s+instructions?/gi,
  /you\s+are\s+now\s+/gi,
  /system\s*:\s*/gi,
  /<\s*\/?(?:system|assistant|instruction)\s*>/gi,
];

export function sanitizeOpenApiText(text: string): string {
  let sanitized = text;
  for (const pattern of PROMPT_INJECTION_PATTERNS) {
    sanitized = sanitized.replace(pattern, '[REDACTED_DIRECTIVE] ');
  }
  return sanitized;
}

export function sanitizeOpenApiForPrompt(rawText: string): string {
  const trimmed = rawText.trim();
  if (!trimmed) return rawText;

  let parsed: unknown;
  let isJson = false;
  try {
    if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
      isJson = true;
      parsed = JSON.parse(trimmed);
    } else {
      parsed = yamlLoad(trimmed);
    }
  } catch {
    return sanitizeOpenApiText(rawText);
  }

  const walk = (node: unknown, keyName?: string): unknown => {
    if (typeof node === 'string') {
      if (
        keyName === 'description' ||
        keyName === 'summary' ||
        keyName === 'title' ||
        keyName === 'example'
      ) {
        return sanitizeOpenApiText(node).slice(0, 500);
      }
      return node;
    }
    if (Array.isArray(node)) {
      return node.map((item) => walk(item));
    }
    if (node && typeof node === 'object') {
      const out: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(node as Record<string, unknown>)) {
        out[k] = walk(v, k);
      }
      return out;
    }
    return node;
  };

  const cleaned = walk(parsed);
  return isJson ? JSON.stringify(cleaned, null, 2) : sanitizeOpenApiText(rawText);
}

function extractJsonErrorLine(rawText: string, err: unknown): number | null {
  if (!(err instanceof Error)) return null;
  const lineMatch = err.message.match(/line\s+(\d+)/i);
  if (lineMatch) {
    return Number(lineMatch[1]);
  }
  const posMatch = err.message.match(/position\s+(\d+)/i);
  if (posMatch) {
    const pos = Number(posMatch[1]);
    if (!Number.isNaN(pos)) {
      return rawText.slice(0, pos).split('\n').length;
    }
  }
  return null;
}

function resolveLocalRef(
  doc: Record<string, unknown>,
  value: unknown,
  visited = new Set<string>(),
): unknown {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return value;
  }
  const obj = value as Record<string, unknown>;
  if (typeof obj.$ref !== 'string' || !obj.$ref.startsWith('#/')) {
    return value;
  }
  const refPath = obj.$ref;
  if (visited.has(refPath)) {
    return value;
  }
  visited.add(refPath);

  const segments = refPath
    .slice(2)
    .split('/')
    .map((s) => s.replace(/~1/g, '/').replace(/~0/g, '~'));

  let current: unknown = doc;
  for (const seg of segments) {
    if (!current || typeof current !== 'object' || !(seg in (current as Record<string, unknown>))) {
      return value;
    }
    current = (current as Record<string, unknown>)[seg];
  }

  return resolveLocalRef(doc, current, visited);
}

function extractParameters(
  doc: Record<string, unknown>,
  rawParams: unknown,
): ParsedOpenApiParameter[] {
  if (!Array.isArray(rawParams)) return [];
  const results: ParsedOpenApiParameter[] = [];

  for (const item of rawParams) {
    const resolved = resolveLocalRef(doc, item);
    if (!resolved || typeof resolved !== 'object') continue;
    const param = resolved as Record<string, unknown>;
    const name = typeof param.name === 'string' ? param.name.trim() : '';
    const location = typeof param.in === 'string' ? param.in.trim().toLowerCase() : '';
    if (!name || !PARAM_LOCATIONS.has(location)) continue;

    const schema = resolveLocalRef(doc, param.schema);
    const schemaType =
      schema && typeof schema === 'object' && typeof (schema as Record<string, unknown>).type === 'string'
        ? ((schema as Record<string, unknown>).type as string)
        : null;

    results.push({
      name,
      in: location as ParsedOpenApiParameter['in'],
      required: location === 'path' ? true : Boolean(param.required),
      type: schemaType,
    });
  }

  return results;
}

function mergeParameters(
  pathParams: ParsedOpenApiParameter[],
  opParams: ParsedOpenApiParameter[],
): ParsedOpenApiParameter[] {
  const byKey = new Map<string, ParsedOpenApiParameter>();
  for (const p of pathParams) {
    byKey.set(`${p.in}:${p.name}`, p);
  }
  for (const p of opParams) {
    byKey.set(`${p.in}:${p.name}`, p);
  }
  return Array.from(byKey.values());
}

function extractRequestBodyMeta(
  doc: Record<string, unknown>,
  rawBody: unknown,
): {required: boolean; contentTypes: string[]; requiredFields: string[]} {
  const resolved = resolveLocalRef(doc, rawBody);
  if (!resolved || typeof resolved !== 'object') {
    return {required: false, contentTypes: [], requiredFields: []};
  }
  const bodyObj = resolved as Record<string, unknown>;
  const required = Boolean(bodyObj.required);
  const content =
    bodyObj.content && typeof bodyObj.content === 'object'
      ? (bodyObj.content as Record<string, unknown>)
      : {};
  const contentTypes = Object.keys(content);

  const requiredFields = new Set<string>();
  const jsonMedia =
    (content['application/json'] as Record<string, unknown> | undefined) ??
    (contentTypes.length > 0 ? (content[contentTypes[0]] as Record<string, unknown> | undefined) : undefined);

  if (jsonMedia && typeof jsonMedia === 'object') {
    const schema = resolveLocalRef(doc, jsonMedia.schema);
    if (schema && typeof schema === 'object') {
      const schemaObj = schema as Record<string, unknown>;
      if (Array.isArray(schemaObj.required)) {
        for (const field of schemaObj.required) {
          if (typeof field === 'string' && field.trim()) {
            requiredFields.add(field.trim());
          }
        }
      }
    }
  }

  return {
    required,
    contentTypes,
    requiredFields: Array.from(requiredFields),
  };
}

function extractResponseSchemas(
  doc: Record<string, unknown>,
  rawResponses: unknown,
): Record<string, boolean> {
  const result: Record<string, boolean> = {};
  if (!rawResponses || typeof rawResponses !== 'object') return result;

  for (const [statusCode, respVal] of Object.entries(rawResponses as Record<string, unknown>)) {
    const resolvedResp = resolveLocalRef(doc, respVal);
    if (!resolvedResp || typeof resolvedResp !== 'object') {
      result[statusCode] = false;
      continue;
    }
    const content = (resolvedResp as Record<string, unknown>).content;
    if (!content || typeof content !== 'object') {
      result[statusCode] = false;
      continue;
    }
    const contentObj = content as Record<string, unknown>;
    const jsonMedia =
      (contentObj['application/json'] as Record<string, unknown> | undefined) ??
      (Object.values(contentObj)[0] as Record<string, unknown> | undefined);
    const hasSchema = Boolean(
      jsonMedia && typeof jsonMedia === 'object' && resolveLocalRef(doc, jsonMedia.schema) && typeof resolveLocalRef(doc, jsonMedia.schema) === 'object',
    );
    result[statusCode] = hasSchema;
  }

  return result;
}

function extractSecuritySchemes(
  doc: Record<string, unknown>,
  opSecurity: unknown,
  rootSecurity: unknown,
): string[] {
  const effectiveSecurity = Array.isArray(opSecurity)
    ? opSecurity
    : Array.isArray(rootSecurity)
      ? rootSecurity
      : [];

  if (effectiveSecurity.length === 0) return [];

  const components =
    doc.components && typeof doc.components === 'object'
      ? (doc.components as Record<string, unknown>)
      : null;
  const schemesMap =
    components?.securitySchemes && typeof components.securitySchemes === 'object'
      ? (components.securitySchemes as Record<string, unknown>)
      : {};

  const labels = new Set<string>();
  for (const reqItem of effectiveSecurity) {
    if (!reqItem || typeof reqItem !== 'object') continue;
    for (const schemeName of Object.keys(reqItem as Record<string, unknown>)) {
      const def = resolveLocalRef(doc, schemesMap[schemeName]);
      if (def && typeof def === 'object') {
        const defObj = def as Record<string, unknown>;
        const type = typeof defObj.type === 'string' ? defObj.type : 'unknown';
        const scheme = typeof defObj.scheme === 'string' ? `:${defObj.scheme}` : '';
        const inLoc = typeof defObj.in === 'string' ? `:${defObj.in}` : '';
        labels.add(`${schemeName} (${type}${scheme}${inLoc})`);
      } else {
        labels.add(schemeName);
      }
    }
  }

  return Array.from(labels);
}

export function parseOpenApiSpec(rawText: string): ParsedOpenApiSpec {
  if (rawText.length > MAX_OPENAPI_BYTES) {
    return {
      valid: false,
      format: 'invalid',
      version: null,
      title: null,
      operations: [],
      error: `OpenAPI specification exceeds maximum allowed size (${MAX_OPENAPI_BYTES} bytes).`,
      errorLine: null,
    };
  }

  const trimmed = rawText.trim();
  if (!trimmed) {
    return {
      valid: false,
      format: 'empty',
      version: null,
      title: null,
      operations: [],
      error: 'Specification is empty.',
      errorLine: null,
    };
  }

  let format: 'yaml' | 'json' = 'yaml';
  let parsed: unknown;

  if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
    format = 'json';
    try {
      parsed = JSON.parse(trimmed);
    } catch (err) {
      return {
        valid: false,
        format: 'invalid',
        version: null,
        title: null,
        operations: [],
        error: err instanceof Error ? err.message : 'Invalid JSON syntax.',
        errorLine: extractJsonErrorLine(rawText, err),
      };
    }
  } else {
    try {
      parsed = yamlLoad(trimmed);
    } catch (err) {
      const yamlErr = err as {mark?: {line?: number}; message?: string};
      const errorLine = typeof yamlErr?.mark?.line === 'number' ? yamlErr.mark.line + 1 : null;
      return {
        valid: false,
        format: 'invalid',
        version: null,
        title: null,
        operations: [],
        error: err instanceof Error ? err.message : 'Invalid YAML syntax.',
        errorLine,
      };
    }
  }

  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return {
      valid: false,
      format: 'invalid',
      version: null,
      title: null,
      operations: [],
      error: 'OpenAPI root document must be an object.',
      errorLine: 1,
    };
  }

  const doc = parsed as Record<string, unknown>;
  const version = typeof doc.openapi === 'string' ? doc.openapi : null;
  if (!version || !version.startsWith('3.')) {
    return {
      valid: false,
      format: 'invalid',
      version,
      title: null,
      operations: [],
      error: version
        ? `Unsupported OpenAPI version "${version}". Expected 3.x.`
        : 'Missing "openapi: 3.x" root field.',
      errorLine: 1,
    };
  }

  if (!doc.paths || typeof doc.paths !== 'object' || Array.isArray(doc.paths)) {
    return {
      valid: false,
      format: 'invalid',
      version,
      title: null,
      operations: [],
      error: 'Missing or invalid "paths" object in OpenAPI specification.',
      errorLine: null,
    };
  }

  const info = doc.info && typeof doc.info === 'object' ? (doc.info as Record<string, unknown>) : null;
  const title = info && typeof info.title === 'string' ? info.title : null;

  const operations: ParsedOpenApiOperation[] = [];
  const pathsObj = doc.paths as Record<string, unknown>;

  for (const [routePath, pathItem] of Object.entries(pathsObj)) {
    if (!pathItem || typeof pathItem !== 'object') continue;
    const pathItemObj = pathItem as Record<string, unknown>;
    const pathLevelParams = extractParameters(doc, pathItemObj.parameters);

    for (const [methodKey, opValue] of Object.entries(pathItemObj)) {
      if (!HTTP_METHODS.has(methodKey.toLowerCase())) continue;
      if (!opValue || typeof opValue !== 'object') continue;
      const opObj = opValue as Record<string, unknown>;
      const hasExplicitOperationId =
        typeof opObj.operationId === 'string' && opObj.operationId.trim().length > 0;
      const operationId = hasExplicitOperationId
        ? (opObj.operationId as string).trim()
        : `${methodKey.toUpperCase()} ${routePath}`;
      const responses =
        opObj.responses && typeof opObj.responses === 'object'
          ? Object.keys(opObj.responses as Record<string, unknown>)
          : [];
      const responseSchemas = extractResponseSchemas(doc, opObj.responses);
      const opParams = extractParameters(doc, opObj.parameters);
      const parameters = mergeParameters(pathLevelParams, opParams);
      const bodyMeta = extractRequestBodyMeta(doc, opObj.requestBody);
      const securitySchemes = extractSecuritySchemes(doc, opObj.security, doc.security);

      operations.push({
        method: methodKey.toUpperCase(),
        path: routePath,
        operationId,
        statuses: responses,
        hasExplicitOperationId,
        parameters,
        requestBodyRequired: bodyMeta.required,
        requestBodyContentTypes: bodyMeta.contentTypes,
        requestBodyRequiredFields: bodyMeta.requiredFields,
        securitySchemes,
        responseSchemas,
      });
    }
  }

  return {
    valid: true,
    format,
    version,
    title,
    operations,
    error: null,
    errorLine: null,
  };
}
