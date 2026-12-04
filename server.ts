import 'dotenv/config';
import express from 'express';
import path from 'path';
import {fileURLToPath} from 'url';
import {
  GeminiTranslationError,
  getConfiguredDefaultModel,
  SUGGESTED_GEMINI_MODELS,
  translateWithGemini,
} from './server/geminiTranslator.ts';
import type {TechnicalInfo, TranslatorConstraints} from './src/types/translator.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT) || 3000;

async function startServer() {
  const app = express();
  app.use(express.json({limit: '2mb'}));

  app.get('/api/health', (_req, res) => {
    res.json({ok: true});
  });

  app.get('/api/config', (_req, res) => {
    res.json({
      default_model: getConfiguredDefaultModel(),
      suggested_models: SUGGESTED_GEMINI_MODELS,
    });
  });

  app.post('/api/translate', async (req, res) => {
    const body = req.body as {
      gherkin?: unknown;
      openapi?: unknown;
      constraints?: Partial<TranslatorConstraints>;
    };

    const gherkin = typeof body?.gherkin === 'string' ? body.gherkin.trim() : '';
    const openapi = typeof body?.openapi === 'string' ? body.openapi.trim() : '';

    const constraints: TranslatorConstraints = {
      baseUrlVar:
        typeof body?.constraints?.baseUrlVar === 'string' && body.constraints.baseUrlVar.trim()
          ? body.constraints.baseUrlVar.trim()
          : '${baseUrl}',
      strictMode: body?.constraints?.strictMode !== false,
      allowSchemaCheck: Boolean(body?.constraints?.allowSchemaCheck),
      customRules: typeof body?.constraints?.customRules === 'string' ? body.constraints.customRules : '',
      modelId: typeof body?.constraints?.modelId === 'string' ? body.constraints.modelId.trim() : '',
    };

    if (!gherkin || !openapi) {
      const missingField = !gherkin ? 'Gherkin scenario' : 'OpenAPI specification';
      const errorMsg = `${missingField} is required.`;
      const technicalInfo: TechnicalInfo = {
        model_used: constraints.modelId || getConfiguredDefaultModel(),
        generation_status: 'error',
        constraints_applied: {
          baseUrlVar: constraints.baseUrlVar,
          strictMode: constraints.strictMode,
          allowSchemaCheck: constraints.allowSchemaCheck,
          customRules: constraints.customRules,
        },
        communication_error: errorMsg,
      };
      res.status(400).json({error: errorMsg, technical_info: technicalInfo});
      return;
    }

    try {
      const result = await translateWithGemini(gherkin, openapi, constraints);
      res.json(result);
    } catch (error: unknown) {
      const isGeminiErr = error instanceof GeminiTranslationError;
      const status = isGeminiErr ? error.statusCode : 500;
      const modelUsed = isGeminiErr ? error.modelUsed : constraints.modelId || getConfiguredDefaultModel();
      const rawMessage = error instanceof Error ? error.message : 'Unexpected server error.';

      let clientMessage = rawMessage;
      if (status === 400 || status === 403) {
        clientMessage = `API request or key rejected (${status}). Verify GEMINI_API_KEY in Settings > Secrets. Details: ${rawMessage}`;
      } else if (status === 404) {
        clientMessage = `Configured Gemini model "${modelUsed}" was not found (404). Update the model identifier in KEREVAL Constraints. Details: ${rawMessage}`;
      } else if (status === 429) {
        clientMessage = `Gemini quota or rate limit reached (429). Wait briefly and retry. Details: ${rawMessage}`;
      } else if (status === 502 || status === 503 || status === 504) {
        clientMessage = `Upstream Gemini service temporarily unavailable (${status}). Please retry in a few seconds. Details: ${rawMessage}`;
      }

      const technicalInfo: TechnicalInfo = {
        model_used: modelUsed,
        generation_status: 'error',
        constraints_applied: {
          baseUrlVar: constraints.baseUrlVar,
          strictMode: constraints.strictMode,
          allowSchemaCheck: constraints.allowSchemaCheck,
          customRules: constraints.customRules,
        },
        communication_error: clientMessage,
      };

      // AI Studio's nginx proxy intercepts 403, 502, 503, and 504 and replaces the body
      // with HTML pages. Map those upstream codes to 400/500 so JSON reaches the client intact.
      const safeHttpStatus =
        status === 403
          ? 400
          : status === 502 || status === 503 || status === 504
            ? 500
            : status >= 400 && status < 600
              ? status
              : 500;

      res.status(safeHttpStatus).json({
        error: clientMessage,
        technical_info: technicalInfo,
      });
    }
  });

  app.use('/api', (_req, res) => {
    res.status(404).json({error: 'API endpoint not found.'});
  });

  app.use((err: unknown, req: express.Request, res: express.Response, next: express.NextFunction) => {
    if (req.path.startsWith('/api')) {
      const message = err instanceof Error ? err.message : 'Unexpected API error.';
      res.status(400).json({error: message});
      return;
    }
    next(err);
  });

  if (process.env.NODE_ENV !== 'production') {
    const {createServer: createViteServer} = await import('vite');
    const vite = await createViteServer({
      server: {middlewareMode: true},
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distPath = path.resolve(__dirname, 'dist');
    app.use(express.static(distPath));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distPath, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`Spec2Robot Studio server listening on http://0.0.0.0:${PORT}`);
  });
}

startServer().catch((err) => {
  console.error('Failed to start server:', err);
  process.exit(1);
});
