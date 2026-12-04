import {GoogleGenAI, ThinkingLevel, Type, type Schema} from '@google/genai';
import {parseOpenApiSpec, sanitizeOpenApiForPrompt} from '../src/services/openApiParser.ts';
import type {
  LocalizedDefect,
  TechnicalInfo,
  TranslateApiResponse,
  TranslatorConstraints,
} from '../src/types/translator.ts';
import {buildKerevalTranslatorSystemPrompt} from './prompts/kerevalTranslatorPrompt.ts';
import {
  buildRefusalFromViolations,
  formatOpenApiCatalogForPrompt,
  validateAndNormalizeTranslatorPayload,
  validatePreTranslationInputs,
} from './translatorValidation.ts';

export const SUGGESTED_GEMINI_MODELS = ['gemini-4-hydrogen', 'gemini-3.1-flash-lite'] as const;

const VALID_GEMINI_MODEL_REGEX = /^(models\/)?gemini-[a-z0-9.-]+$/i;

export function getConfiguredDefaultModel(): string {
  const candidates = [process.env.SPEC2ROBOT_GEMINI_MODEL, process.env.GEMINI_MODEL];
  for (const raw of candidates) {
    const trimmed = raw?.trim();
    if (trimmed && VALID_GEMINI_MODEL_REGEX.test(trimmed)) {
      return trimmed.replace(/^models\//i, '');
    }
  }
  return SUGGESTED_GEMINI_MODELS[0];
}

const translatorResponseSchema: Schema = {
  type: Type.OBJECT,
  properties: {
    scenario_id: {
      type: Type.STRING,
      description: 'Extracted scenario identifier (e.g. SCEN-ITEM-001).',
    },
    status: {
      type: Type.STRING,
      enum: ['translated', 'not_translated'],
      description: 'Must be strictly "translated" or "not_translated".',
    },
    test_name: {
      type: Type.STRING,
      description: 'Robot Framework test case name.',
    },
    robot_code: {
      type: Type.STRING,
      description: 'Complete .robot content when translated, or empty string when not_translated.',
    },
    assumptions: {
      type: Type.ARRAY,
      items: {type: Type.STRING},
      description: 'List of assumptions made during translation.',
    },
    unsupported_reason: {
      type: Type.STRING,
      nullable: true,
      description: 'Explanation when status is not_translated, otherwise null.',
    },
    api_operation: {
      type: Type.OBJECT,
      nullable: true,
      properties: {
        method: {type: Type.STRING},
        path: {type: Type.STRING},
        operation_id: {type: Type.STRING},
      },
      required: ['method', 'path', 'operation_id'],
      description: 'Matched OpenAPI operation or null if none matched.',
    },
  },
  required: [
    'scenario_id',
    'status',
    'test_name',
    'robot_code',
    'assumptions',
    'unsupported_reason',
    'api_operation',
  ],
};

export class GeminiTranslationError extends Error {
  statusCode: number;
  modelUsed: string;

  constructor(message: string, statusCode: number, modelUsed: string) {
    super(message);
    this.name = 'GeminiTranslationError';
    this.statusCode = statusCode;
    this.modelUsed = modelUsed;
  }
}

function extractReadableGeminiError(rawMessage: string): string {
  const trimmed = rawMessage.trim();
  if (trimmed.startsWith('{')) {
    try {
      const parsed = JSON.parse(trimmed) as {error?: {message?: string; status?: string}};
      if (parsed?.error?.message) {
        return parsed.error.message;
      }
    } catch {
      // Fallback to raw message
    }
  }
  return trimmed;
}

export type ModelJsonCaller = (params: {
  model: string;
  systemInstruction: string;
  contents: string;
}) => Promise<unknown>;

function createGeminiModelCaller(): ModelJsonCaller {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey) {
    throw new GeminiTranslationError(
      'GEMINI_API_KEY is not configured in environment secrets.',
      500,
      getConfiguredDefaultModel(),
    );
  }

  const ai = new GoogleGenAI({
    apiKey,
    httpOptions: {
      headers: {
        'User-Agent': 'aistudio-build',
      },
    },
  });

  return async ({model, systemInstruction, contents}) => {
    const maxAttempts = 3;
    let lastError: unknown;

    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      try {
        const supportsThinkingLevel = /^gemini-[34]/i.test(model);
        const isGemini4 = /^gemini-4-/i.test(model);
        const response = await ai.models.generateContent({
          model,
          contents,
          config: {
            systemInstruction,
            responseMimeType: 'application/json',
            responseSchema: translatorResponseSchema,
            seed: 42,
            ...(!isGemini4 ? {temperature: 0.1} : {}),
            ...(supportsThinkingLevel ? {thinkingConfig: {thinkingLevel: ThinkingLevel.LOW}} : {}),
          },
        });

        const rawText = (response.text ?? '').trim();
        if (!rawText) {
          throw new GeminiTranslationError('Gemini returned an empty response.', 500, model);
        }

        try {
          return JSON.parse(rawText) as unknown;
        } catch {
          throw new GeminiTranslationError(
            'Gemini returned malformed JSON that failed parsing.',
            500,
            model,
          );
        }
      } catch (error: unknown) {
        lastError = error;
        if (error instanceof GeminiTranslationError) {
          throw error;
        }
        const errObj = error as {status?: number; message?: string};
        const status = typeof errObj?.status === 'number' ? errObj.status : 500;
        const isRetryable = status === 429 || status >= 500;
        if (!isRetryable || attempt === maxAttempts) {
          const message = extractReadableGeminiError(errObj?.message || 'Unknown Gemini API error.');
          throw new GeminiTranslationError(message, status, model);
        }
        const backoffMs = 1000 * 2 ** (attempt - 1);
        await new Promise((resolve) => setTimeout(resolve, backoffMs));
      }
    }

    throw lastError;
  };
}

function buildBasePromptContents(params: {
  gherkin: string;
  sanitizedOpenApi: string;
  openApiCatalog: string;
  scenarioId: string;
  tags: string[];
}): string {
  const {gherkin, sanitizedOpenApi, openApiCatalog, scenarioId, tags} = params;
  return [
    'Translate the following Gherkin scenario using the provided OpenAPI specification and catalog.',
    `Detected Scenario ID: ${scenarioId}`,
    tags.length > 0
      ? `Detected Gherkin Tags (must appear in [Tags]): ${tags.join(', ')}`
      : 'Detected Gherkin Tags: none',
    '',
    '=== PARSED OPENAPI OPERATIONS CATALOG (SOURCE OF TRUTH) ===',
    openApiCatalog,
    '',
    '=== GHERKIN ===',
    gherkin,
    '',
    '=== OPENAPI (SANITIZED) ===',
    sanitizedOpenApi,
  ].join('\n');
}

function formatDefectsForRepair(defects: LocalizedDefect[], fallbackViolations: string[]): string[] {
  if (defects.length > 0) {
    return defects.map(
      (d) =>
        `- [${d.rule_id}] (${d.file}${d.line !== null ? `:${d.line}` : ''}) ${d.message}`,
    );
  }
  return fallbackViolations.map((v) => `- ${v}`);
}

export async function runTranslationPipeline(params: {
  gherkin: string;
  openapi: string;
  constraints: TranslatorConstraints;
  callModel: ModelJsonCaller;
}): Promise<TranslateApiResponse> {
  const {gherkin, openapi, constraints, callModel} = params;
  const modelToUse = constraints.modelId.trim() || getConfiguredDefaultModel();

  const parsedOpenApi = parseOpenApiSpec(openapi);
  const preCheck = validatePreTranslationInputs(gherkin, parsedOpenApi);

  const buildTechInfo = (status: TechnicalInfo['generation_status']): TechnicalInfo => ({
    model_used: modelToUse,
    generation_status: status,
    constraints_applied: {
      baseUrlVar: constraints.baseUrlVar,
      strictMode: constraints.strictMode,
      allowSchemaCheck: constraints.allowSchemaCheck,
      customRules: constraints.customRules,
    },
    communication_error: null,
  });

  if (preCheck.valid === false) {
    return {
      translator_output: preCheck.refusal,
      technical_info: buildTechInfo(preCheck.refusal.status),
    };
  }

  const {analyzedGherkin} = preCheck;
  const systemInstruction = buildKerevalTranslatorSystemPrompt(constraints);
  const openApiCatalog = formatOpenApiCatalogForPrompt(parsedOpenApi);
  const sanitizedOpenApi = sanitizeOpenApiForPrompt(openapi);

  const baseContents = buildBasePromptContents({
    gherkin,
    sanitizedOpenApi,
    openApiCatalog,
    scenarioId: analyzedGherkin.scenarioId,
    tags: analyzedGherkin.tags,
  });

  const firstRawPayload = await callModel({
    model: modelToUse,
    systemInstruction,
    contents: baseContents,
  });

  const firstValidation = validateAndNormalizeTranslatorPayload({
    rawPayload: firstRawPayload,
    gherkin,
    analyzedGherkin,
    parsedOpenApi,
    constraints,
  });

  if (firstValidation.violations.length === 0) {
    return {
      translator_output: firstValidation.output,
      technical_info: buildTechInfo(firstValidation.output.status),
    };
  }

  if (firstValidation.repairable) {
    const repairContents = [
      baseContents,
      '',
      '=== PREVIOUS ROBOT CODE TO REPAIR ===',
      firstValidation.output.robot_code,
      '',
      '=== LOCALIZED DEFECTS TO REPAIR (EF-GEN-22) ===',
      ...formatDefectsForRepair(firstValidation.defects, firstValidation.violations),
      '',
      'Repair ONLY the defective lines/blocks above without altering valid test logic and without inventing routes, methods, parameters, credentials, or assertions. If the scenario cannot be cleanly fixed under KEREVAL rules, return status="not_translated" with robot_code="".',
    ].join('\n');

    const repairedRawPayload = await callModel({
      model: modelToUse,
      systemInstruction,
      contents: repairContents,
    });

    const repairedValidation = validateAndNormalizeTranslatorPayload({
      rawPayload: repairedRawPayload,
      gherkin,
      analyzedGherkin,
      parsedOpenApi,
      constraints,
    });

    if (repairedValidation.violations.length === 0) {
      return {
        translator_output: repairedValidation.output,
        technical_info: buildTechInfo(repairedValidation.output.status),
      };
    }

    const refusal = buildRefusalFromViolations(
      repairedValidation.output,
      repairedValidation.violations,
    );
    return {
      translator_output: refusal,
      technical_info: buildTechInfo(refusal.status),
    };
  }

  const refusal = buildRefusalFromViolations(
    firstValidation.output,
    firstValidation.violations,
  );
  return {
    translator_output: refusal,
    technical_info: buildTechInfo(refusal.status),
  };
}

/**
 * Targeted repair pipeline (EF-GEN-22): repairs a previously generated Robot Framework test case
 * given localized validator defects without re-translating from scratch.
 */
export async function repairTranslationPipeline(params: {
  gherkin: string;
  openapi: string;
  previousRobotCode: string;
  defects: LocalizedDefect[];
  constraints: TranslatorConstraints;
  callModel: ModelJsonCaller;
}): Promise<TranslateApiResponse> {
  const {gherkin, openapi, previousRobotCode, defects, constraints, callModel} = params;
  const modelToUse = constraints.modelId.trim() || getConfiguredDefaultModel();

  const parsedOpenApi = parseOpenApiSpec(openapi);
  const preCheck = validatePreTranslationInputs(gherkin, parsedOpenApi);

  const buildTechInfo = (status: TechnicalInfo['generation_status']): TechnicalInfo => ({
    model_used: modelToUse,
    generation_status: status,
    constraints_applied: {
      baseUrlVar: constraints.baseUrlVar,
      strictMode: constraints.strictMode,
      allowSchemaCheck: constraints.allowSchemaCheck,
      customRules: constraints.customRules,
    },
    communication_error: null,
  });

  if (preCheck.valid === false) {
    return {
      translator_output: preCheck.refusal,
      technical_info: buildTechInfo(preCheck.refusal.status),
    };
  }

  const {analyzedGherkin} = preCheck;
  const systemInstruction = buildKerevalTranslatorSystemPrompt(constraints);
  const openApiCatalog = formatOpenApiCatalogForPrompt(parsedOpenApi);
  const sanitizedOpenApi = sanitizeOpenApiForPrompt(openapi);

  const baseContents = buildBasePromptContents({
    gherkin,
    sanitizedOpenApi,
    openApiCatalog,
    scenarioId: analyzedGherkin.scenarioId,
    tags: analyzedGherkin.tags,
  });

  const repairContents = [
    baseContents,
    '',
    '=== TARGETED REPAIR MODE (EF-GEN-22) ===',
    'Repair ONLY the reported defects in the previous Robot Framework code while keeping valid steps intact.',
    '',
    '=== PREVIOUS ROBOT CODE ===',
    previousRobotCode,
    '',
    '=== LOCALIZED DEFECTS ===',
    ...formatDefectsForRepair(defects, ['No defect details provided.']),
  ].join('\n');

  const repairedRawPayload = await callModel({
    model: modelToUse,
    systemInstruction,
    contents: repairContents,
  });

  const repairedValidation = validateAndNormalizeTranslatorPayload({
    rawPayload: repairedRawPayload,
    gherkin,
    analyzedGherkin,
    parsedOpenApi,
    constraints,
  });

  if (repairedValidation.violations.length === 0) {
    return {
      translator_output: repairedValidation.output,
      technical_info: buildTechInfo(repairedValidation.output.status),
    };
  }

  const refusal = buildRefusalFromViolations(
    repairedValidation.output,
    repairedValidation.violations,
  );
  return {
    translator_output: refusal,
    technical_info: buildTechInfo(refusal.status),
  };
}

export async function translateWithGemini(
  gherkin: string,
  openapi: string,
  constraints: TranslatorConstraints,
): Promise<TranslateApiResponse> {
  const modelToUse = constraints.modelId.trim() || getConfiguredDefaultModel();
  if (!process.env.GEMINI_API_KEY) {
    throw new GeminiTranslationError(
      'GEMINI_API_KEY is not configured in environment secrets.',
      500,
      modelToUse,
    );
  }

  const callModel = createGeminiModelCaller();
  return runTranslationPipeline({
    gherkin,
    openapi,
    constraints,
    callModel,
  });
}

export async function repairWithGemini(params: {
  gherkin: string;
  openapi: string;
  previousRobotCode: string;
  defects: LocalizedDefect[];
  constraints: TranslatorConstraints;
}): Promise<TranslateApiResponse> {
  const modelToUse = params.constraints.modelId.trim() || getConfiguredDefaultModel();
  if (!process.env.GEMINI_API_KEY) {
    throw new GeminiTranslationError(
      'GEMINI_API_KEY is not configured in environment secrets.',
      500,
      modelToUse,
    );
  }

  const callModel = createGeminiModelCaller();
  return repairTranslationPipeline({
    ...params,
    callModel,
  });
}
