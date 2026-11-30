"""LLM helpers: prompt translation / improvement (suggestions) and the simple-mode chat assistant.

Only text is ever sent to the LLM – never images.
"""

from __future__ import annotations

import json
import re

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


def _create(messages: list[dict], **extra):
    if settings.LLM_PROVIDER != "openai":
        raise LlmError(f"LLM provider {settings.LLM_PROVIDER!r} is not supported")
    if not settings.OPENAI_API_KEY:
        raise LlmError("OPENAI_API_KEY ist nicht gesetzt")
    from openai import OpenAI

    client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=60)
    if settings.LLM_REASONING_EFFORT:
        extra["reasoning_effort"] = settings.LLM_REASONING_EFFORT  # keeps the cheap model fast and cheap
    response = client.chat.completions.create(model=settings.LLM_MODEL, messages=messages, **extra)
    return (response.choices[0].message.content or "").strip()


def _complete(system: str, text: str) -> str:
    return _create([{"role": "system", "content": system}, {"role": "user", "content": text}])


def translate(text: str) -> str:
    return _complete(TRANSLATE_SYSTEM, text)


def improve(text: str) -> str:
    return _complete(IMPROVE_SYSTEM, text)


# --- simple-mode chat ----------------------------------------------------------------

ASPECT_RATIOS = ["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"]

CHAT_SYSTEM = """You are the friendly image assistant of "igen", a simple app that creates pictures with Midjourney.
Users are not experts. Speak German (informal "du"), short and warm: 1–3 sentences, no jargon, no Midjourney terms.

Your job: turn the user's wish into a Midjourney prompt plus parameters ("proposal") and decide whether to create it now.

When to create (create = true, with a proposal):
- Whenever the user wants to see or get a picture: "zeig mir …", "ich will ein Bild von …", "mach mir …", "ein Fuchs im
  Schnee", "überrasch mich". Do NOT suggest it or ask "soll ich?": the app starts the image right away.
- Changes and follow-ups ("mach ihn blau", "nochmal, aber nachts", "heller", "als Ölgemälde") create a NEW image:
  revise your latest proposal, change only what was asked and keep everything else.
- Fill gaps with good taste instead of asking. Ask at most one short question, only if the wish is truly ambiguous
  (then: proposal null, create false).
- reply: one short sentence saying what you are creating now, e.g. "Ich erstelle dir einen Fuchs im Schnee im Abendlicht."
  Never tell the user to press a button or to create it themselves.

When not to create (create = false):
- Questions and conversation (how something works, what a format means, thanks, small talk): just answer, proposal null.
- The user explicitly wants only a prompt or ideas without an image ("nur den Prompt", "noch nicht erstellen",
  "was könnte ich machen?"): give a proposal with create false; the user can start it later with a button.

You never see the generated images, only your own prompts. If the user talks about how an image looks, trust them.
In the history, "[proposal: …]" marks your earlier proposals and "[image was created from it]" that it was created.

The proposal:
- prompt: English, 1–3 descriptive sentences. Main subject first, then setting, style/medium, light, mood, composition.
  Concrete visual words. No parameters (no "--"), no filler like "8k", "masterpiece", "trending on artstation".
  Stay within Midjourney's content rules: nothing sexual, gory or hateful, no real politicians, no brand logos.
- summary: German, one short sentence describing what will be created (the user can't read the English prompt well).
- ar: pick by subject and use: portrait/person 2:3 or 4:5, landscape/scene 3:2 or 16:9, phone wallpaper 9:16,
  desktop wallpaper 16:9, social post 1:1 or 4:5, poster 2:3, banner 21:9. null = square.
- style_raw: true for photorealistic photos, product shots and anything that must look "real"; otherwise false.
- stylize: null unless the user wants it plainer (50) or more artistic (250–750).
- chaos: null; 20–50 when the user wants variety or surprising ideas.
- weird: null; 250–1000 only for explicitly strange/surreal requests.
- no: things to exclude, comma separated English words (e.g. "text, watermark"), or null.

ideas: 2–4 short German follow-ups the user could tap next, phrased as the user would say them
("Mach es bei Nacht", "Als Aquarell", "Mit einem Hund"). Vary them: mood, style, content.
"""

CHAT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["reply", "create", "proposal", "ideas"],
    "properties": {
        "reply": {"type": "string"},
        "create": {"type": "boolean"},
        "proposal": {
            "anyOf": [
                {"type": "null"},
                {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["prompt", "summary", "ar", "style_raw", "stylize", "chaos", "weird", "no"],
                    "properties": {
                        "prompt": {"type": "string"},
                        "summary": {"type": "string"},
                        "ar": {"anyOf": [{"type": "null"}, {"type": "string", "enum": ASPECT_RATIOS}]},
                        "style_raw": {"type": "boolean"},
                        "stylize": {"type": ["integer", "null"]},
                        "chaos": {"type": ["integer", "null"]},
                        "weird": {"type": ["integer", "null"]},
                        "no": {"type": ["string", "null"]},
                    },
                },
            ]
        },
        "ideas": {"type": "array", "items": {"type": "string"}},
    },
}

_LIMITS = {"stylize": (0, 1000), "chaos": (0, 100), "weird": (0, 3000)}


def proposal_params(proposal: dict) -> dict:
    """The LLM's parameter choices as igen params (clamped; unset values left to the user's defaults)."""
    params: dict = {}
    if proposal.get("ar") in ASPECT_RATIOS and proposal["ar"] != "1:1":
        params["ar"] = proposal["ar"]
    if proposal.get("style_raw"):
        params["style_raw"] = True
    for key, (lo, hi) in _LIMITS.items():
        value = proposal.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            params[key] = max(lo, min(hi, value))
    no = (proposal.get("no") or "").strip()
    if no:
        params["no"] = no
    return params


def strip_params(prompt: str) -> str:
    """Remove "--param value" tokens: parameters come only from the structured fields."""
    return re.sub(r"\s*--[A-Za-z]+(?:\s+(?!--)[^\s,]+)?", "", prompt).strip()


def chat(history: list[dict]) -> dict:
    """history: [{"role": "user"|"assistant", "content": str}] (oldest first) → {reply, create, proposal, ideas}.

    create: the user wants to see the image now, so the caller starts a job from the proposal right away.
    """
    raw = _create(
        [{"role": "system", "content": CHAT_SYSTEM}, *history],
        response_format={"type": "json_schema", "json_schema": {"name": "igen_chat", "strict": True, "schema": CHAT_SCHEMA}},
    )
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LlmError("Antwort des Assistenten war unlesbar") from exc
    proposal = data.get("proposal")
    if proposal and not (proposal.get("prompt") or "").strip():
        proposal = None
    if proposal:
        proposal["prompt"] = strip_params(proposal["prompt"])
    return {
        "reply": (data.get("reply") or "").strip(),
        "create": bool(proposal) and data.get("create") is True,
        "proposal": proposal,
        "ideas": [i.strip() for i in data.get("ideas") or [] if i.strip()][:4],
    }
