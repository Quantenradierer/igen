"""Apply Midjourney events to Jobs and Images. Synchronous ORM code, run from the worker thread pool.

Returns follow-up commands for the async side (e.g. submit a modal) instead of doing network I/O
for Discord itself; only plain CDN downloads happen here, via the injected `fetch`.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from django.core.files.base import ContentFile
from django.db.models import Q
from django.utils import timezone

from midjourney import actions
from midjourney import events as ev

from . import media
from .queue import ERR_TIMEOUT
from .models import Image, Job, MjInfo

log = logging.getLogger(__name__)

Fetch = Callable[[str], bytes]

ERROR_TITLES_DE = {
    "Request cancelled due to output filters": "Von Midjourney gefiltert",
    "Invalid parameter": "Ungültiger Parameter",
    "Stopped": "Von Midjourney abgebrochen",
    "Banned prompt detected": "Verbotener Begriff im Prompt",
    "Action needed to continue": "Aktion in Discord nötig",
    "Pending mod message": "Moderationshinweis von Midjourney",
}


@dataclass(frozen=True)
class SubmitModal:
    job_id: int
    nonce: str
    modal_id: str
    custom_id: str
    values: dict


@dataclass(frozen=True)
class SubmitInpaint:
    job_id: int
    code: str


FollowUp = SubmitModal | SubmitInpaint


def handle(event: ev.Event, fetch: Fetch) -> list[FollowUp]:
    handler = _HANDLERS.get(type(event))
    return handler(event, fetch) or [] if handler else []


# --- lookup --------------------------------------------------------------------


def _job_for(interaction_id: str | None, mj_job_id: str | None) -> Job | None:
    query = Q()
    if interaction_id:
        query |= Q(interaction_id=interaction_id)
    if mj_job_id:
        query |= Q(mj_job_id=mj_job_id)
    if not query:
        return None
    return Job.objects.filter(query).order_by("-created_at").first()


def _strip_urls(text: str) -> str:
    """Comparable form of a prompt: no URLs (MJ rewrites them) and no --v (MJ appends its default)."""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"--(?:v|version)\s+\S+", "", text)
    return " ".join(text.split())


def _fallback_job_for_result(result: ev.JobResult) -> Job | None:
    """A result whose MJ job id we never saw: accept only an unambiguous prompt (+ parent) match."""
    timed_out = Q(status=Job.Status.FAILED, error_title=ERR_TIMEOUT)
    candidates = Job.objects.filter(Q(status__in=Job.ACTIVE) | timed_out, mj_job_id="").order_by("submitted_at")
    if result.reference_message_id:
        candidates = candidates.filter(parent__discord_message_id=result.reference_message_id)
    wanted = _strip_urls(result.prompt)
    matches = [j for j in candidates if wanted and _strip_urls(j.prompt_final) == wanted]
    return matches[0] if len(matches) == 1 else None


# --- handlers ------------------------------------------------------------------


def _accepted(event: ev.InteractionAccepted, fetch):
    job = Job.objects.filter(nonce=event.nonce).first()
    if not job:
        return
    job.interaction_id = event.interaction_id
    if job.status == Job.Status.SUBMITTING:
        job.status = Job.Status.SUBMITTED
    job.save(update_fields=["interaction_id", "status"])


def _failed_interaction(event: ev.InteractionFailed, fetch):
    job = Job.objects.filter(nonce=event.nonce).first()
    if job and job.status in Job.OPEN:
        job.fail("Discord hat die Aktion abgelehnt", "Die Interaktion wurde von Discord nicht angenommen.")
        job.save()


def _modal(event: ev.ModalOpened, fetch):
    job = Job.objects.filter(nonce=event.nonce).first()
    if not job or not event.inputs:
        return
    first = event.inputs[0]
    value = (job.remix_prompt or "").strip() or first.value
    values = {first.custom_id: value, **{i.custom_id: i.value for i in event.inputs[1:]}}
    return [SubmitModal(job.pk, "", event.modal_id, event.custom_id, values)]


def _iframe(event: ev.IframeOpened, fetch):
    job = Job.objects.filter(nonce=event.nonce).first()
    if not job or job.status not in Job.OPEN:
        return
    if not job.mask or not event.code:
        job.fail("Vary Region nicht möglich", "Midjourney hat den Editor geöffnet, aber igen hat keine Maske für diesen Auftrag.")
        job.save()
        return
    return [SubmitInpaint(job.pk, event.code)]


def _progress(event: ev.JobProgress, fetch):
    job = _job_for(event.interaction_id, event.mj_job_id)
    if not job or job.status not in Job.OPEN:
        return
    fields = ["status", "progress", "progress_message_id"]
    job.status = Job.Status.RUNNING
    job.progress_message_id = event.message_id
    if event.mj_job_id and not job.mj_job_id:
        job.mj_job_id = event.mj_job_id
        fields.append("mj_job_id")
    if event.percent > 0:
        job.mj_queued = False
        fields.append("mj_queued")
    if event.preview_url and (event.percent > job.progress or not job.preview):
        try:
            job.preview.save(f"{job.pk}.webp", ContentFile(media.to_preview(fetch(event.preview_url))), save=False)
            fields.append("preview")
        except Exception:
            log.warning("could not fetch preview for job %s", job.pk, exc_info=True)
    job.progress = max(job.progress, event.percent)
    job.save(update_fields=fields)


def _queued(event: ev.JobQueued, fetch):
    job = _job_for(event.interaction_id, event.mj_job_id)
    if job and job.status in Job.OPEN:
        job.mj_queued = True
        job.status = Job.Status.SUBMITTED
        job.save(update_fields=["mj_queued", "status"])


def _failed(event: ev.JobFailed, fetch):
    job = _job_for(event.interaction_id, event.mj_job_id)
    if not job or job.status not in Job.OPEN:
        return
    title = ERROR_TITLES_DE.get(event.title, f"Midjourney: {event.title}")
    job.fail(title, event.description)
    job.save()


def _job_for_result(event: ev.JobResult) -> Job | None:
    if event.interaction_id:  # direct answer to our slash command (/show)
        job = Job.objects.filter(interaction_id=event.interaction_id).first()
        if job:
            return job
    by_id = Job.objects.filter(mj_job_id=event.mj_job_id).order_by("-created_at")
    return (
        by_id.filter(status__in=Job.ACTIVE).first()
        or by_id.exclude(kind=Job.Kind.SHOW).first()
        or _fallback_job_for_result(event)
    )


def _complete(job: Job) -> None:
    job.status = Job.Status.COMPLETED
    job.progress = 100
    job.finished_at = timezone.now()
    if job.preview:
        job.preview.delete(save=False)
    job.save()


def _store_image(job: Job, event: ev.JobResult, fetch: Fetch) -> Image:
    grid = actions.is_grid(event.components)
    processed = media.process_result(fetch(event.image_url), is_grid=grid)
    image = Image(
        user_id=job.user_id,
        job=job,
        kind=Image.Kind.GRID if grid else Image.Kind.SINGLE,
        width=processed.width,
        height=processed.height,
        mj_job_id=event.mj_job_id,
        discord_message_id=event.message_id,
        components=event.components,
        prompt_final=event.prompt or job.prompt_final,
    )
    image.file.save("original.webp", ContentFile(processed.original), save=False)
    image.thumbnail.save("thumb.webp", ContentFile(processed.thumbnail), save=False)
    storage = image.file.storage
    base = image.file.name.rsplit("/", 1)[0]
    image.quadrants = [
        storage.save(f"{base}/q{i}.webp", ContentFile(data)) for i, data in enumerate(processed.quadrants, 1)
    ]
    image.save()
    return image


def _result(event: ev.JobResult, fetch):
    known = Image.objects.filter(discord_message_id=event.message_id)
    if known.exists():
        if event.is_update:  # MJ restyles pressed buttons
            known.update(components=event.components)
        return
    job = _job_for_result(event)
    late = job is not None and job.status == Job.Status.FAILED and job.error_title == ERR_TIMEOUT
    if not job or (job.status not in Job.OPEN and not late):
        return  # not ours (SINner, manual use), cancelled, or a repost of something already stored
    job.error_title = job.error_message = ""

    if job.kind == Job.Kind.SHOW:
        # /show re-posts a job with fresh buttons: refresh the stored image, or import it if new.
        existing = Image.objects.filter(user_id=job.user_id, mj_job_id=event.mj_job_id).order_by("-created_at").first()
        if existing:
            existing.discord_message_id = event.message_id
            existing.components = event.components
            existing.deleted_at = None
            existing.save(update_fields=["discord_message_id", "components", "deleted_at"])
            job.text_result = {"kind": "show", "image_id": existing.pk}
        else:
            image = _store_image(job, event, fetch)
            job.text_result = {"kind": "show", "image_id": image.pk}
        _complete(job)
        return

    _store_image(job, event, fetch)
    job.mj_job_id = event.mj_job_id
    _complete(job)


def _text(event: ev.TextResult, fetch):
    job = Job.objects.filter(interaction_id=event.interaction_id).first() if event.interaction_id else None
    if event.kind in ("info", "personalize"):
        info = MjInfo.objects.first() or MjInfo()
        if event.kind == "info":
            info.text, info.fetched_at = event.description, timezone.now()
        else:
            info.personalize_text, info.personalize_fetched_at = event.description, timezone.now()
        info.save()
    if not job:
        return
    job.text_result = {
        "kind": event.kind,
        "title": event.title,
        "description": event.description,
        "options": ev.text_options(event.kind, event.description),
        "image_url": event.image_url,
        "message_id": event.message_id,
        "components": event.components,
    }
    _complete(job)


_HANDLERS = {
    ev.InteractionAccepted: _accepted,
    ev.InteractionFailed: _failed_interaction,
    ev.ModalOpened: _modal,
    ev.IframeOpened: _iframe,
    ev.JobProgress: _progress,
    ev.JobQueued: _queued,
    ev.JobFailed: _failed,
    ev.JobResult: _result,
    ev.TextResult: _text,
}
