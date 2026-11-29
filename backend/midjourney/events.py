"""Translate raw Discord gateway dispatches into Midjourney domain events.

Pure functions, no I/O. See docs/protocol/discord-mj.md for the observed protocol.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MJ_BOT_ID = "936929561302675456"
EPHEMERAL = 64

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_UUID_RE = re.compile(_UUID)
_PROGRESS_RE = re.compile(r"\((\d{1,3})%\)")
_PROMPT_RE = re.compile(r"\*\*(.+?)\*\*", re.S)
_JOB_LINK_RE = re.compile(rf"midjourney\.com/jobs/({_UUID})")


@dataclass(frozen=True)
class InteractionAccepted:
    nonce: str
    interaction_id: str


@dataclass(frozen=True)
class InteractionFailed:
    nonce: str
    interaction_id: str


@dataclass(frozen=True)
class ModalInput:
    custom_id: str
    value: str
    label: str = ""


@dataclass(frozen=True)
class ModalOpened:
    nonce: str
    modal_id: str
    custom_id: str
    title: str
    inputs: tuple[ModalInput, ...]


@dataclass(frozen=True)
class IframeOpened:
    """A button opened an embedded app (Vary Region editor); `code` authorises its API calls."""

    nonce: str
    interaction_id: str
    custom_id: str
    path: str

    @property
    def code(self) -> str:
        return self.custom_id.split("::")[2] if self.custom_id.count("::") >= 2 else ""


@dataclass(frozen=True)
class JobProgress:
    interaction_id: str | None
    message_id: str
    mj_job_id: str | None
    percent: int
    preview_url: str | None
    prompt: str


@dataclass(frozen=True)
class JobQueued:
    interaction_id: str | None
    message_id: str
    mj_job_id: str | None


@dataclass(frozen=True)
class JobFailed:
    interaction_id: str | None
    message_id: str
    mj_job_id: str | None
    title: str
    description: str


@dataclass(frozen=True)
class JobResult:
    message_id: str
    mj_job_id: str
    image_url: str
    filename: str
    width: int | None
    height: int | None
    components: list = field(hash=False)
    prompt: str
    reference_message_id: str | None
    is_update: bool
    interaction_id: str | None = None  # set when the result answers our slash command directly (/show)


@dataclass(frozen=True)
class TextResult:
    """Embed answer to /describe, /shorten or /info."""

    interaction_id: str | None
    message_id: str
    kind: str  # describe | shorten | info | personalize
    title: str
    description: str
    image_url: str | None
    components: list = field(hash=False)


@dataclass(frozen=True)
class MessageDeleted:
    message_id: str


Event = (
    InteractionAccepted
    | InteractionFailed
    | ModalOpened
    | IframeOpened
    | JobProgress
    | JobQueued
    | JobFailed
    | JobResult
    | TextResult
    | MessageDeleted
)


def iter_buttons(components: list) -> list[dict]:
    """Flatten Discord action rows into a list of button dicts."""
    buttons = []
    for row in components or []:
        for comp in row.get("components", []):
            if comp.get("type") == 2:
                buttons.append(comp)
    return buttons


def mj_job_id_from_components(components: list) -> str | None:
    for button in iter_buttons(components):
        match = _UUID_RE.search(button.get("custom_id", ""))
        if match:
            return match.group(0)
    return None


def extract_prompt(content: str) -> str:
    match = _PROMPT_RE.search(content or "")
    if not match:
        return ""
    # MJ wraps links as <https://...>; Discord-clients show them without the brackets.
    return re.sub(r"<(https?://[^>]+)>", r"\1", match.group(1)).strip()


_KEYCAP_RE = re.compile(r"(?:^|\n)\s*([1-9])\ufe0f?\u20e3\s*")


def text_options(kind: str, description: str) -> list[str]:
    """The numbered prompts of a /describe or /shorten answer, in order."""
    if kind == "shorten":
        description = description.split("## Shortened prompts", 1)[-1]
    elif kind != "describe":
        return []
    parts = _KEYCAP_RE.split(description)
    # parts = [preamble, "1", text, "2", text, ...]
    return [" ".join(text.split()) for text in parts[2::2] if text.strip()]


# Slash commands whose answer is plain (ephemeral) message text.
_PLAIN_TEXT_COMMANDS = {"list_personalize_codes": "personalize"}


def parse(dispatch: dict, channel_id: str) -> list[Event]:
    """Return zero or more events for one gateway dispatch (op 0)."""
    kind = dispatch.get("t") or ""
    data = dispatch.get("d")
    if not isinstance(data, dict):
        return []

    if kind == "INTERACTION_SUCCESS":
        return [InteractionAccepted(data["nonce"], data["id"])] if data.get("nonce") else []
    if kind == "INTERACTION_FAILURE":
        return [InteractionFailed(data["nonce"], data["id"])] if data.get("nonce") else []
    if kind == "INTERACTION_MODAL_CREATE":
        if data.get("channel_id") not in (None, channel_id):
            return []
        inputs = tuple(
            ModalInput(c.get("custom_id", ""), c.get("value") or "", c.get("label", ""))
            for row in data.get("components", [])
            for c in row.get("components", [])
            if c.get("type") == 4
        )
        return [ModalOpened(data.get("nonce", ""), data["id"], data["custom_id"], data.get("title", ""), inputs)]

    if kind == "INTERACTION_IFRAME_MODAL_CREATE":
        if data.get("channel_id") not in (None, channel_id) or not data.get("custom_id"):
            return []
        return [IframeOpened(data.get("nonce", ""), data["id"], data["custom_id"], data.get("iframe_path", ""))]

    if data.get("channel_id") != channel_id:
        return []
    if kind == "MESSAGE_DELETE":
        return [MessageDeleted(data["id"])]
    if kind not in ("MESSAGE_CREATE", "MESSAGE_UPDATE"):
        return []
    if (data.get("author") or {}).get("id") != MJ_BOT_ID:
        return []
    return _parse_mj_message(data, is_update=kind == "MESSAGE_UPDATE")


def _parse_mj_message(msg: dict, is_update: bool) -> list[Event]:
    content = msg.get("content") or ""
    message_id = msg["id"]
    interaction_id = (msg.get("interaction_metadata") or {}).get("id")
    components = msg.get("components") or []
    mj_job_id = mj_job_id_from_components(components)
    embeds = msg.get("embeds") or []
    attachments = msg.get("attachments") or []
    embed = embeds[0] if embeds else None
    title = (embed or {}).get("title") or ""
    description = (embed or {}).get("description") or ""

    command = (msg.get("interaction_metadata") or {}).get("name")
    if command in _PLAIN_TEXT_COMMANDS:
        text = content or description
        if not text:  # "thinking…" placeholder (flags 128)
            return []
        return [TextResult(interaction_id, message_id, _PLAIN_TEXT_COMMANDS[command], title, text, None, components)]

    if embed and title == "Job Queued":
        return [JobQueued(interaction_id, message_id, mj_job_id)]

    if "(Stopped)" in content:
        return [JobFailed(interaction_id, message_id, mj_job_id, title or "Stopped", description)]

    if embed and not content:
        if title.startswith("Your info"):
            return [TextResult(interaction_id, message_id, "info", title, description, None, components)]
        if "## Shortened prompts" in description:
            return [TextResult(interaction_id, message_id, "shorten", title, description, None, components)]
        if description.startswith("1️⃣") or any(
            b.get("custom_id", "").startswith("MJ::Job::PicReader") for b in iter_buttons(components)
        ):
            image_url = (embed.get("image") or {}).get("url")
            return [TextResult(interaction_id, message_id, "describe", title, description, image_url, components)]
        if title:
            return [JobFailed(interaction_id, message_id, mj_job_id, title, description)]
        return []

    prompt = extract_prompt(content)
    progress = _PROGRESS_RE.search(content)
    waiting = "(Waiting to start)" in content
    if progress or waiting:
        preview = attachments[0]["url"] if attachments else None
        percent = int(progress.group(1)) if progress else 0
        if not mj_job_id and attachments:
            # queued jobs and slash commands lack the cancel button; previews are named <uuid>_grid_0.webp
            found = _UUID_RE.search(attachments[0].get("filename", ""))
            mj_job_id = found.group(0) if found else None
        return [JobProgress(interaction_id, message_id, mj_job_id, percent, preview, prompt)]

    if attachments and not (msg.get("flags", 0) & EPHEMERAL):
        if not mj_job_id:
            link = _JOB_LINK_RE.search(content) or _UUID_RE.search(attachments[0].get("filename", ""))
            mj_job_id = link.group(link.lastindex or 0) if link else None
        if mj_job_id:
            att = attachments[0]
            return [
                JobResult(
                    message_id=message_id,
                    mj_job_id=mj_job_id,
                    image_url=att["url"],
                    filename=att.get("filename", ""),
                    width=att.get("width"),
                    height=att.get("height"),
                    components=components,
                    prompt=prompt,
                    reference_message_id=(msg.get("message_reference") or {}).get("message_id"),
                    is_update=is_update,
                    interaction_id=interaction_id,
                )
            ]
    return []
