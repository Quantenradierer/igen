"""Simple mode: chat with the LLM, which writes prompt + parameters ("proposal").

When the user wants to see an image the LLM sets ``create`` and the job starts immediately; a proposal
without ``create`` (the user only asked for a prompt) can still be turned into a job with one tap.

The LLM only ever sees text (the conversation and its own earlier proposals), never images.
"""

from __future__ import annotations

import logging
from datetime import datetime

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from ninja import Router, Schema
from ninja.errors import HttpError

import llm

from . import api as studio
from .models import Chat, ChatMessage, Job

router = Router(tags=["chat"])
log = logging.getLogger(__name__)

MAX_MESSAGE = 2000


class ChatOut(Schema):
    id: int
    title: str
    updated_at: datetime


class MessageOut(Schema):
    id: int
    role: str
    text: str
    proposal: dict | None
    ideas: list[str]
    job: studio.JobOut | None
    created_at: datetime

    @staticmethod
    def of(m: ChatMessage) -> "MessageOut":
        return MessageOut(
            id=m.pk, role=m.role, text=m.text, proposal=m.proposal, ideas=m.ideas or [],
            job=studio.JobOut.of(m.job) if m.job else None, created_at=m.created_at,
        )


class ChatDetail(ChatOut):
    messages: list[MessageOut]


def _chat(request, chat_id: int) -> Chat:
    return get_object_or_404(Chat, pk=chat_id, user=request.user)


def _history(chat: Chat) -> list[dict]:
    """Recent conversation for the LLM. Assistant turns carry their proposal so revisions build on it."""
    messages = list(chat.messages.exclude(role=ChatMessage.Role.RESULT).order_by("-created_at", "-pk")
                    [: settings.CHAT_HISTORY_MESSAGES])
    history = []
    for m in reversed(messages):
        if m.role == ChatMessage.Role.USER:
            history.append({"role": "user", "content": m.text})
            continue
        content = m.text
        if m.proposal:
            p = {k: m.proposal.get(k) for k in ("prompt", "ar", "style_raw", "stylize", "chaos", "weird", "no")}
            content += f"\n[proposal: {p}]" + (" [image was created from it]" if m.job_id else "")
        history.append({"role": "assistant", "content": content})
    return history


@router.get("/chats", response=list[ChatOut])
def list_chats(request):
    return list(Chat.objects.filter(user=request.user)[:50])


@router.post("/chats", response=ChatOut)
def create_chat(request):
    return Chat.objects.create(user=request.user)


@router.get("/chats/{chat_id}", response=ChatDetail)
def get_chat(request, chat_id: int):
    chat = _chat(request, chat_id)
    messages = chat.messages.select_related("job").prefetch_related("job__images")
    return ChatDetail(id=chat.pk, title=chat.title, updated_at=chat.updated_at, messages=[MessageOut.of(m) for m in messages])


@router.delete("/chats/{chat_id}", response={204: None})
def delete_chat(request, chat_id: int):
    _chat(request, chat_id).delete()  # jobs and images stay in the gallery
    return 204, None


class SendIn(Schema):
    text: str


CREATE_FAILED = "Das Bild konnte nicht gestartet werden"


def _imagine(request, proposal: dict) -> studio.JobOut:
    """An imagine job from a proposal through the normal create path (defaults, mode permission, prompt checks)."""
    return studio.imagine(request, studio.ImagineIn(
        text=llm.strip_params(proposal["prompt"]),
        params=llm.proposal_params(proposal),
    ))


@router.post("/chats/{chat_id}/messages", response=list[MessageOut])
def send(request, chat_id: int, data: SendIn):
    chat = _chat(request, chat_id)
    text = data.text.strip()
    if not text:
        raise HttpError(422, "Bitte etwas schreiben")
    if len(text) > MAX_MESSAGE:
        raise HttpError(422, f"Bitte höchstens {MAX_MESSAGE} Zeichen")
    history = _history(chat) + [{"role": "user", "content": text}]
    try:
        answer = llm.chat(history)
    except llm.LlmError as exc:  # nothing is stored, so the user can simply send again
        raise HttpError(502, f"Der Assistent ist gerade nicht erreichbar: {exc}")
    except Exception:  # provider errors are English and technical: log them, show a plain message
        log.exception("chat LLM call failed")
        raise HttpError(502, "Der Assistent ist gerade nicht erreichbar. Bitte gleich noch einmal senden.")
    with transaction.atomic():
        user_msg = ChatMessage.objects.create(chat=chat, role=ChatMessage.Role.USER, text=text)
        reply = ChatMessage.objects.create(
            chat=chat, role=ChatMessage.Role.ASSISTANT, text=answer["reply"],
            proposal=answer["proposal"], ideas=answer["ideas"],
        )
        if answer["create"] and answer["proposal"]:
            # The user asked to see an image: start it right away (same validation as "Bild erstellen").
            try:
                with transaction.atomic():
                    reply.job_id = _imagine(request, answer["proposal"]).id
                reply.save(update_fields=["job"])
            except HttpError as exc:  # e.g. banned word, turbo not allowed: keep the proposal, explain, offer retry
                reply.text = f"{reply.text}\n\n{CREATE_FAILED}: {exc}".strip()
                reply.save(update_fields=["text"])
        if not chat.title:
            chat.title = text[:120]
        chat.save()  # bumps updated_at
    return [MessageOut.of(user_msg), MessageOut.of(reply)]


@router.post("/chats/{chat_id}/messages/{message_id}/create", response=MessageOut)
def create_from_proposal(request, chat_id: int, message_id: int):
    chat = _chat(request, chat_id)
    with transaction.atomic():
        # Lock the message so a double tap can't start two paid jobs.
        message = get_object_or_404(ChatMessage.objects.select_for_update(), pk=message_id, chat=chat)
        if not message.proposal:
            raise HttpError(422, "Diese Nachricht enthält keinen Vorschlag")
        # A failed or cancelled job produced nothing (and cost nothing), so the proposal may be tried again.
        if message.job_id and message.job.status not in (Job.Status.FAILED, Job.Status.CANCELLED):
            raise HttpError(409, "Aus diesem Vorschlag wurde schon ein Bild erstellt")
        message.job_id = _imagine(request, message.proposal).id
        message.save(update_fields=["job"])
        chat.save()
    return MessageOut.of(message)


class ChatActionIn(Schema):
    image_id: int
    custom_id: str


@router.post("/chats/{chat_id}/actions", response=MessageOut)
def chat_action(request, chat_id: int, data: ChatActionIn):
    """Upscale / vary an image shown in the chat; the new job appears as a result message."""
    chat = _chat(request, chat_id)
    job_out = studio.run_action(request, data.image_id, studio.ActionIn(custom_id=data.custom_id))
    job = Job.objects.get(pk=job_out.id)
    message = ChatMessage.objects.create(chat=chat, role=ChatMessage.Role.RESULT, text=job.action_label, job=job)
    chat.save()
    return MessageOut.of(message)
