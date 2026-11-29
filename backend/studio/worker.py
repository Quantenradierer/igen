"""The only process that talks to Discord: gateway listener + job submitter."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from urllib.parse import parse_qs, urlparse

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.utils import timezone

from midjourney import events as ev
from midjourney.gateway import Gateway
from midjourney.inpaint import InpaintClient, InpaintError, build_mask
from midjourney.prompt import PromptError
from midjourney.rest import USER_AGENT, DiscordClient, DiscordError, make_nonce

from . import cleanup, ingest, queue
from .models import Asset, Job, JobAsset
from .prompting import final_prompt

log = logging.getLogger(__name__)
db = sync_to_async  # thread_sensitive=True: all ORM work runs in one thread, in event order


def fetch(url: str) -> bytes:
    response = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True)
    response.raise_for_status()
    return response.content


def cdn_expiry(url: str) -> datetime | None:
    ex = parse_qs(urlparse(url).query).get("ex")
    return datetime.fromtimestamp(int(ex[0], 16), tz=dt_timezone.utc) if ex else None


# --- sync helpers --------------------------------------------------------------


def _load(job_id: int) -> tuple[Job, list[JobAsset]]:
    job = Job.objects.select_related("parent", "user").get(pk=job_id)
    return job, list(JobAsset.objects.filter(job=job).select_related("asset"))


def _set_nonce(job_id: int, nonce: str, **fields) -> None:
    Job.objects.filter(pk=job_id).update(nonce=nonce, **fields)


def _fail(job_id: int, title: str, message: str) -> None:
    job = Job.objects.get(pk=job_id)
    job.fail(title, message)
    job.save()


def _asset_bytes(asset: Asset) -> bytes:
    with asset.file.open("rb") as fh:
        return fh.read()


def _mask_and_job(job_id: int) -> tuple[Job, bytes]:
    job = Job.objects.get(pk=job_id)
    with job.mask.open("rb") as fh:
        return job, fh.read()


def _inpaint_sent(job_id: int, prompt: str) -> None:
    Job.objects.filter(pk=job_id).update(prompt_final=prompt)


def _remember_url(asset_id: int, url: str) -> None:
    Asset.objects.filter(pk=asset_id).update(discord_url=url, discord_url_expires=cdn_expiry(url))


class Worker:
    def __init__(self):
        self.channel_id = settings.MJ_CHANNEL_ID
        self.client = DiscordClient(settings.MJ_DISCORD_TOKEN, settings.MJ_SERVER_ID, self.channel_id)
        self.gateway = Gateway(settings.MJ_DISCORD_TOKEN, self.on_dispatch)
        self.inpaint = InpaintClient()
        self._tasks: set[asyncio.Task] = set()

    async def run(self) -> None:
        await db(queue.recover_after_restart)()
        await self.client.commands()
        log.info("worker started for channel %s", self.channel_id)
        await asyncio.gather(self.gateway.run_forever(), self.scheduler())

    # --- incoming --------------------------------------------------------------

    async def on_dispatch(self, message: dict) -> None:
        for event in ev.parse(message, self.channel_id):
            follow_ups = await db(ingest.handle)(event, fetch)
            for follow_up in follow_ups:
                if isinstance(follow_up, ingest.SubmitInpaint):
                    self._spawn(self.submit_inpaint(follow_up))
                else:
                    await self.submit_modal(follow_up)

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def submit_inpaint(self, cmd: ingest.SubmitInpaint) -> None:
        """Vary Region: send the user's mask + prompt to MJ's editor backend."""
        try:
            job, mask = await db(_mask_and_job)(cmd.job_id)
            info = await self.inpaint.image_info(cmd.code)
            size = await self.inpaint.image_size(info.image_url)
            prompt = (job.remix_prompt or "").strip() or info.prompt
            await self.inpaint.submit(cmd.code, build_mask(mask, size), prompt)
            await db(_inpaint_sent)(cmd.job_id, prompt)
        except (InpaintError, httpx.HTTPError) as exc:
            log.warning("vary region for job %s failed: %s", cmd.job_id, exc)
            await db(_fail)(cmd.job_id, "Vary Region abgelehnt", str(exc))
        except Exception as exc:
            log.exception("vary region for job %s crashed", cmd.job_id)
            await db(_fail)(cmd.job_id, "Interner Fehler", str(exc))

    async def submit_modal(self, cmd: ingest.SubmitModal) -> None:
        nonce = make_nonce()
        await db(_set_nonce)(cmd.job_id, nonce)
        try:
            await self.client.modal_submit(self.gateway.session_id, nonce, cmd.modal_id, cmd.custom_id, cmd.values)
        except DiscordError as exc:
            await db(_fail)(cmd.job_id, "Senden fehlgeschlagen", str(exc))

    # --- outgoing --------------------------------------------------------------

    async def scheduler(self) -> None:
        last_expiry = last_purge = 0.0
        loop = asyncio.get_running_loop()
        while True:
            await self.gateway.ready.wait()
            for job_id in await db(queue.claim_jobs)():
                self._spawn(self.submit(job_id))
            if loop.time() - last_expiry > 30:
                expired = await db(queue.expire_stale_jobs)()
                if expired:
                    log.info("expired %d stale jobs", expired)
                last_expiry = loop.time()
            if loop.time() - last_purge > 3600:
                purged = await db(cleanup.purge_trash)()
                if purged:
                    log.info("purged %d images from the trash", purged)
                last_purge = loop.time()
            await asyncio.sleep(1)

    async def submit(self, job_id: int) -> None:
        try:
            await self._submit(job_id)
        except PromptError as exc:
            await db(_fail)(job_id, "Ungültiger Prompt", "; ".join(exc.errors))
        except DiscordError as exc:
            log.warning("submit of job %s failed: %s", job_id, exc)
            await db(_fail)(job_id, "Senden fehlgeschlagen", str(exc))
        except Exception as exc:
            log.exception("submit of job %s crashed", job_id)
            await db(_fail)(job_id, "Interner Fehler", str(exc))

    async def _submit(self, job_id: int) -> None:
        job, job_assets = await db(_load)(job_id)
        session = self.gateway.session_id
        nonce = make_nonce()
        K = Job.Kind

        if job.kind == K.ACTION:
            if not job.parent:
                raise DiscordError(0, "Ausgangsbild existiert nicht mehr")
            await db(_set_nonce)(job_id, nonce)
            await self.client.button(session, nonce, job.parent.discord_message_id, job.action_custom_id)

        elif job.kind == K.IMAGINE:
            urls: dict[str, list[str]] = {}
            for ja in job_assets:
                urls.setdefault(ja.role, []).append(await self._asset_url(ja.asset))
            prompt = await db(final_prompt)(job, urls)
            await db(_set_nonce)(job_id, nonce, prompt_final=prompt)
            await self.client.slash(session, nonce, "imagine", [{"type": 3, "name": "prompt", "value": prompt}])

        elif job.kind in (K.BLEND, K.DESCRIBE):
            files = [(f"{ja.asset.pk}.webp", await db(_asset_bytes)(ja.asset)) for ja in job_assets]
            staged = await self.client.upload(files)
            if job.kind == K.BLEND:
                options = [{"type": 11, "name": f"image{i + 1}", "value": i} for i in range(len(staged))]
                if job.params.get("ar"):
                    options.append({"type": 3, "name": "dimensions", "value": f"--ar {job.params['ar']}"})
            else:
                options = [{"type": 11, "name": "image", "value": 0}]
            await db(_set_nonce)(job_id, nonce)
            await self.client.slash(session, nonce, job.kind, options, staged)

        elif job.kind == K.SHORTEN:
            await db(_set_nonce)(job_id, nonce)
            await self.client.slash(session, nonce, "shorten", [{"type": 3, "name": "prompt", "value": job.prompt_text}])

        elif job.kind == K.INFO:
            await db(_set_nonce)(job_id, nonce)
            await self.client.slash(session, nonce, "info", [])

        elif job.kind == K.SHOW:
            await db(_set_nonce)(job_id, nonce)
            await self.client.slash(session, nonce, "show", [{"type": 3, "name": "job_id", "value": job.mj_job_id}])

        elif job.kind == K.PERSONALIZE:
            await db(_set_nonce)(job_id, nonce)
            await self.client.slash(session, nonce, "list_personalize_codes", [])

    async def _asset_url(self, asset: Asset) -> str:
        """Discord CDN URL for an asset, re-posted when the signed URL is about to expire."""
        if asset.discord_url and asset.discord_url_expires and asset.discord_url_expires > timezone.now() + timedelta(hours=1):
            return asset.discord_url
        url = await self.client.post_image(f"{asset.pk}.webp", await db(_asset_bytes)(asset))
        await db(_remember_url)(asset.pk, url)
        return url
