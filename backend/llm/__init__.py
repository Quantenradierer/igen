"""Prompt translation / improvement via an LLM. Results are suggestions the user accepts or edits."""

from __future__ import annotations

from django.conf import settings

TRANSLATE_SYSTEM = """You translate image prompts for Midjourney into English.
- Keep the meaning, style words and any Midjourney parameters (--ar, --v, …) and URLs unchanged.
- Do not add content. Answer only with the translated prompt."""

IMPROVE_SYSTEM = """You are an expert Midjourney prompt writer.
Rewrite the user's prompt so it produces a better image:
- answer in English, 1–3 plain descriptive sentences, main subject first, then details, then light and mood
- concrete visual facts only; no filler like "8k", "masterpiece", "trending"
- keep any Midjourney parameters (--ar, --v, --sref …) and URLs exactly as given, at the end
- answer only with the improved prompt"""


class LlmError(RuntimeError):
    pass


def _complete(system: str, text: str) -> str:
    if settings.LLM_PROVIDER != "openai":
        raise LlmError(f"LLM provider {settings.LLM_PROVIDER!r} is not supported")
    if not settings.OPENAI_API_KEY:
        raise LlmError("OPENAI_API_KEY ist nicht gesetzt")
    from openai import OpenAI

    client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=60)
    response = client.chat.completions.create(
        model=settings.LLM_MODEL,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": text}],
    )
    return (response.choices[0].message.content or "").strip()


def translate(text: str) -> str:
    return _complete(TRANSLATE_SYSTEM, text)


def improve(text: str) -> str:
    return _complete(IMPROVE_SYSTEM, text)
