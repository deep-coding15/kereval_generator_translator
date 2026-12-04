from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Callable, Protocol

from agents.generator.translator.contracts import TranslatorOutput

SUGGESTED_GEMINI_MODELS: tuple[str, ...] = ("gemini-4-hydrogen", "gemini-3.1-flash-lite")
_VALID_GEMINI_MODEL_RE = re.compile(r"^(?:models/)?gemini-[a-z0-9.-]+$", re.IGNORECASE)


class GeminiTranslationError(RuntimeError):
    """Explicit error raised on missing configuration or upstream Gemini API failure."""

    def __init__(self, message: str, status_code: int, model_used: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.model_used = model_used


class ModelJsonCaller(Protocol):
    """Protocol allowing dependency-injected fake/mock callers in unit tests."""

    def __call__(
        self,
        *,
        model: str,
        system_instruction: str,
        contents: str,
    ) -> Any: ...


def get_configured_default_model() -> str:
    for env_name in ("SPEC2ROBOT_GEMINI_MODEL", "GEMINI_MODEL"):
        raw = os.environ.get(env_name, "").strip()
        if raw and _VALID_GEMINI_MODEL_RE.match(raw):
            return re.sub(r"^models/", "", raw, flags=re.IGNORECASE)
    return SUGGESTED_GEMINI_MODELS[0]


def build_gemini_generate_config(
    *,
    model: str,
    system_instruction: str,
    types_module: Any,
) -> Any:
    """Build google-genai GenerateContentConfig respecting ENF-ROB-03 and Gemini 4 rules."""
    is_gemini_4 = bool(re.match(r"^gemini-4-", model, re.IGNORECASE))
    supports_thinking = bool(re.match(r"^gemini-[34]", model, re.IGNORECASE))

    config_kwargs: dict[str, Any] = {
        "system_instruction": system_instruction,
        "response_mime_type": "application/json",
        "response_schema": TranslatorOutput,
        "seed": 42,
    }
    if not is_gemini_4:
        config_kwargs["temperature"] = 0.1
    if supports_thinking:
        config_kwargs["thinking_config"] = types_module.ThinkingConfig(thinking_level="LOW")

    return types_module.GenerateContentConfig(**config_kwargs)


def create_gemini_model_caller(
    *,
    api_key: str | None = None,
    client: Any = None,
    types_module: Any = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ModelJsonCaller:
    """Create a retry-safe JSON caller backed by the official Python `google-genai` SDK."""
    resolved_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "").strip()
    if client is None and not resolved_key:
        raise GeminiTranslationError(
            "GEMINI_API_KEY is not configured in environment secrets.",
            500,
            get_configured_default_model(),
        )

    if client is None or types_module is None:
        from google import genai  # type: ignore[import-not-found]
        from google.genai import types as sdk_types  # type: ignore[import-not-found]

        if client is None:
            client = genai.Client(
                api_key=resolved_key,
                http_options=sdk_types.HttpOptions(headers={"User-Agent": "aistudio-build"}),
            )
        if types_module is None:
            types_module = sdk_types

    def _call(*, model: str, system_instruction: str, contents: str) -> Any:
        max_attempts = 3
        last_error: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                config = build_gemini_generate_config(
                    model=model,
                    system_instruction=system_instruction,
                    types_module=types_module,
                )
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )
                raw_text = (getattr(response, "text", None) or "").strip()
                if not raw_text:
                    raise GeminiTranslationError("Gemini returned an empty response.", 500, model)
                try:
                    return json.loads(raw_text)
                except json.JSONDecodeError as exc:
                    raise GeminiTranslationError(
                        "Gemini returned malformed JSON that failed parsing.",
                        500,
                        model,
                    ) from exc
            except GeminiTranslationError:
                raise
            except Exception as exc:
                last_error = exc
                status = getattr(exc, "status_code", getattr(exc, "status", 500))
                status_int = int(status) if isinstance(status, (int, str)) and str(status).isdigit() else 500
                is_retryable = status_int == 429 or status_int >= 500
                if not is_retryable or attempt == max_attempts:
                    raise GeminiTranslationError(str(exc) or "Unknown Gemini API error.", status_int, model) from exc
                sleep_fn(float(2 ** (attempt - 1)))

        raise GeminiTranslationError(str(last_error or "Unknown Gemini API error."), 500, model)

    return _call
