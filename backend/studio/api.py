from __future__ import annotations

import base64
import io
import ipaddress
import re
import socket
from datetime import datetime, timedelta
from urllib.parse import urlparse

import httpx
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import File, Router, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile
from ninja.pagination import PageNumberPagination, paginate
from PIL import Image as PILImage
from PIL import UnidentifiedImageError

import llm
from accounts.models import UserSettings
from midjourney import actions
from midjourney.inpaint import mask_coverage
from midjourney.prompt import PromptError, validate_params, validate_zoom

from . import media
from .cleanup import delete_image_files
from .models import Asset, Image, Job, JobAsset, MjInfo
from .prompting import build_for, merged_params, placeholder_urls, warnings_for

router = Router(tags=["studio"])

MAX_UPLOAD = 25 * 1024 * 1024


def media_url(name: str | None) -> str | None:
    return f"/media/{name}" if name else None


# --- schemas -------------------------------------------------------------------


class AssetOut(Schema):
    id: int
    url: str
    width: int | None
    height: int | None
    source: str

    @staticmethod
    def of(a: Asset) -> "AssetOut":
        return AssetOut(id=a.pk, url=media_url(a.file.name), width=a.width, height=a.height, source=a.source)


class ImageOut(Schema):
    id: int
    kind: str
    url: str
    thumbnail: str
    quadrants: list[str]
    width: int
    height: int
    prompt: str
    favorite: bool
    job_id: int
    created_at: datetime

    @staticmethod
    def of(i: Image) -> "ImageOut":
        return ImageOut(
            id=i.pk, kind=i.kind, url=media_url(i.file.name), thumbnail=media_url(i.thumbnail.name),
            quadrants=[media_url(q) for q in i.quadrants], width=i.width, height=i.height,
            prompt=i.prompt_final, favorite=i.favorite, job_id=i.job_id, created_at=i.created_at,
        )


class JobOut(Schema):
    id: int
    kind: str
    status: str
    status_label: str
    progress: int
    mj_queued: bool
    preview: str | None
    prompt_text: str
    prompt_final: str
    action_label: str
    parent_image_id: int | None
    image_ids: list[int]
    text_result: dict | None
    error_title: str
    error_message: str
    queue_position: int | None
    created_at: datetime
    finished_at: datetime | None

    @staticmethod
    def of(j: Job) -> "JobOut":
        position = None
        if j.status == Job.Status.QUEUED:
            position = Job.objects.filter(status=Job.Status.QUEUED, created_at__lt=j.created_at).count() + 1
        return JobOut(
            id=j.pk, kind=j.kind, status=j.status, status_label=j.get_status_display(), progress=j.progress,
            mj_queued=j.mj_queued, preview=media_url(j.preview.name) if j.preview else None,
            prompt_text=j.prompt_text, prompt_final=j.prompt_final, action_label=j.action_label,
            parent_image_id=j.parent_id, image_ids=[i.pk for i in j.images.all()], text_result=j.text_result,
            error_title=j.error_title, error_message=j.error_message, queue_position=position,
            created_at=j.created_at, finished_at=j.finished_at,
        )


class ActionOut(Schema):
    custom_id: str
    label: str
    group: str
    remix: bool
    needs_input: bool
    needs_mask: bool
    available: bool
    used: bool


class LineageImage(Schema):
    id: int
    thumbnail: str
    label: str


class ImageDetail(ImageOut):
    actions: list[ActionOut]
    parent: LineageImage | None
    children: list[LineageImage]
    prompt_original: str
    prompt_translated: str
    prompt_improved: str
    params: dict
    deleted: bool


# --- helpers -------------------------------------------------------------------


def _own_assets(user, ids: list[int]) -> list[Asset]:
    found = {a.pk: a for a in Asset.objects.filter(user=user, pk__in=ids)}
    if len(found) != len(set(ids)):
        raise HttpError(404, "Bild-Eingabe nicht gefunden")
    return [found[i] for i in ids]


def _check_mode(user, params: dict) -> None:
    if params.get("mode") == "turbo" and not UserSettings.for_user(user).can_turbo:
        raise HttpError(403, "Turbo ist für dich nicht freigeschaltet")


def _lineage(i: Image) -> LineageImage:
    label = i.job.action_label or i.job.get_kind_display()
    return LineageImage(id=i.pk, thumbnail=media_url(i.thumbnail.name), label=label)


def _detail(i: Image) -> ImageDetail:
    job = i.job
    parent = job.parent if job.parent and job.parent.deleted_at is None else None
    children = Image.objects.visible().filter(job__parent=i).select_related("job").order_by("created_at")
    root = job
    while root.kind == Job.Kind.ACTION and root.parent:  # original texts live on the imagine job
        root = root.parent.job
    return ImageDetail(
        **ImageOut.of(i).dict(),
        actions=[ActionOut(**a.__dict__) for a in actions.actions_for(i.components)],
        parent=_lineage(parent) if parent else None,
        children=[_lineage(c) for c in children],
        prompt_original=root.prompt_original, prompt_translated=root.prompt_translated,
        prompt_improved=root.prompt_improved, params=root.params, deleted=i.deleted_at is not None,
    )


def _create_job(user, kind: str, assets: list[tuple[Asset, str]] = (), **fields) -> Job:
    with transaction.atomic():
        job = Job.objects.create(user=user, kind=kind, **fields)
        for position, (asset, role) in enumerate(assets):
            JobAsset.objects.create(job=job, asset=asset, role=role, position=position)
    return job


def _assert_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HttpError(422, "Nur http(s)-URLs erlaubt")
    try:
        for info in socket.getaddrinfo(parsed.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise HttpError(422, "Interne Adressen sind nicht erlaubt")
    except socket.gaierror:
        raise HttpError(422, "Host nicht gefunden")


def _store_asset(user, data: bytes, **fields) -> Asset:
    try:
        webp = media.normalize_upload(data)
    except (UnidentifiedImageError, OSError):
        raise HttpError(422, "Datei ist kein gültiges Bild")
    with PILImage.open(io.BytesIO(webp)) as img:
        width, height = img.size
    asset = Asset(user=user, width=width, height=height, **fields)
    asset.file.save("asset.webp", ContentFile(webp), save=False)
    asset.save()
    return asset


# --- assets --------------------------------------------------------------------


@router.post("/assets", response=AssetOut)
def upload_asset(request, file: File[UploadedFile]):
    if file.size > MAX_UPLOAD:
        raise HttpError(413, "Datei zu groß (max. 25 MB)")
    return AssetOut.of(_store_asset(request.user, file.read(), source=Asset.Source.UPLOAD))


class UrlIn(Schema):
    url: str


@router.post("/assets/url", response=AssetOut)
def asset_from_url(request, data: UrlIn):
    _assert_public_url(data.url)
    try:
        response = httpx.get(data.url, timeout=30, follow_redirects=False)
        response.raise_for_status()
    except httpx.HTTPError:
        raise HttpError(422, "Bild konnte nicht geladen werden")
    if len(response.content) > MAX_UPLOAD:
        raise HttpError(413, "Datei zu groß (max. 25 MB)")
    return AssetOut.of(_store_asset(request.user, response.content, source=Asset.Source.URL, source_url=data.url))


class FromImageIn(Schema):
    image_id: int
    quadrant: int | None = None


@router.post("/assets/from-image", response=AssetOut)
def asset_from_image(request, data: FromImageIn):
    image = get_object_or_404(Image, pk=data.image_id, user=request.user)
    name = image.file.name
    if data.quadrant and image.quadrants and 1 <= data.quadrant <= len(image.quadrants):
        name = image.quadrants[data.quadrant - 1]
    with image.file.storage.open(name, "rb") as fh:
        content = fh.read()
    return AssetOut.of(_store_asset(request.user, content, source=Asset.Source.GALLERY, origin_image=image))


@router.get("/assets", response=list[AssetOut])
def list_assets(request):
    return [AssetOut.of(a) for a in Asset.objects.filter(user=request.user)[:60]]


# --- prompt helpers ------------------------------------------------------------


class PreviewIn(Schema):
    text: str
    params: dict = {}
    image_count: int = 0
    sref_count: int = 0
    oref: bool = False


class PreviewOut(Schema):
    prompt: str
    errors: list[str]
    warnings: list[str]


@router.post("/prompt/preview", response=PreviewOut)
def preview_prompt(request, data: PreviewIn):
    params = merged_params(request.user, data.params)
    urls = placeholder_urls({JobAsset.Role.IMAGE: data.image_count, JobAsset.Role.SREF: data.sref_count,
                             JobAsset.Role.OREF: int(data.oref)})
    try:
        prompt = build_for(request.user, data.text, params, urls)
        errors = []
    except PromptError as exc:
        prompt, errors = "", exc.errors
    return PreviewOut(prompt=prompt, errors=errors, warnings=warnings_for(data.text))


class TextIn(Schema):
    text: str


@router.post("/prompt/translate")
def translate(request, data: TextIn):
    try:
        return {"text": llm.translate(data.text)}
    except Exception as exc:
        raise HttpError(502, f"Übersetzung fehlgeschlagen: {exc}")


@router.post("/prompt/improve")
def improve(request, data: TextIn):
    try:
        return {"text": llm.improve(data.text)}
    except Exception as exc:
        raise HttpError(502, f"Verbesserung fehlgeschlagen: {exc}")


# --- jobs ----------------------------------------------------------------------


class ImagineIn(Schema):
    text: str
    prompt_original: str = ""
    prompt_translated: str = ""
    prompt_improved: str = ""
    params: dict = {}
    image_asset_ids: list[int] = []
    sref_asset_ids: list[int] = []
    oref_asset_id: int | None = None


@router.post("/jobs/imagine", response=JobOut)
def imagine(request, data: ImagineIn):
    params = merged_params(request.user, data.params)
    _check_mode(request.user, params)
    images = _own_assets(request.user, data.image_asset_ids)
    srefs = _own_assets(request.user, data.sref_asset_ids)
    oref = _own_assets(request.user, [data.oref_asset_id]) if data.oref_asset_id else []
    urls = placeholder_urls({"image": len(images), "sref": len(srefs), "oref": len(oref)})
    try:
        preview = build_for(request.user, data.text, params, urls)  # validates; real URLs come at submit
    except PromptError as exc:
        raise HttpError(422, "; ".join(exc.errors))
    job = _create_job(
        request.user, Job.Kind.IMAGINE,
        [(a, "image") for a in images] + [(a, "sref") for a in srefs] + [(a, "oref") for a in oref],
        prompt_text=data.text.strip(), prompt_original=data.prompt_original or data.text,
        prompt_translated=data.prompt_translated, prompt_improved=data.prompt_improved,
        params=params, prompt_final=preview,
    )
    return JobOut.of(job)


BLEND_RATIOS = ("2:3", "1:1", "3:2")  # the only choices MJ's /blend "dimensions" option offers


class BlendIn(Schema):
    asset_ids: list[int]
    ar: str | None = None


@router.post("/jobs/blend", response=JobOut)
def blend(request, data: BlendIn):
    if not 2 <= len(data.asset_ids) <= 5:
        raise HttpError(422, "Blend braucht 2 bis 5 Bilder")
    if data.ar and data.ar not in BLEND_RATIOS:
        raise HttpError(422, "Blend erlaubt nur die Formate 2:3, 1:1 und 3:2")
    assets = _own_assets(request.user, data.asset_ids)
    job = _create_job(request.user, Job.Kind.BLEND, [(a, "blend") for a in assets], params={"ar": data.ar} if data.ar else {})
    return JobOut.of(job)


class DescribeIn(Schema):
    asset_id: int


@router.post("/jobs/describe", response=JobOut)
def describe(request, data: DescribeIn):
    (asset,) = _own_assets(request.user, [data.asset_id])
    return JobOut.of(_create_job(request.user, Job.Kind.DESCRIBE, [(asset, "describe")]))


@router.post("/jobs/shorten", response=JobOut)
def shorten(request, data: TextIn):
    if not data.text.strip():
        raise HttpError(422, "Prompt ist leer")
    return JobOut.of(_create_job(request.user, Job.Kind.SHORTEN, prompt_text=data.text.strip()))


_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class ShowIn(Schema):
    mj_job_id: str = ""  # MJ job id or a midjourney.com/jobs/... link
    image_id: int | None = None  # refresh the buttons of one of my images


@router.post("/jobs/show", response=JobOut)
def show(request, data: ShowIn):
    if data.image_id:
        mj_job_id = get_object_or_404(Image, pk=data.image_id, user=request.user).mj_job_id
    else:
        match = _UUID_RE.search(data.mj_job_id.lower())
        if not match:
            raise HttpError(422, "Keine gültige Midjourney-Job-ID")
        mj_job_id = match.group(0)
    if Image.objects.filter(mj_job_id=mj_job_id).exclude(user=request.user).exists():
        raise HttpError(403, "Dieser Job gehört einem anderen Benutzer")
    if Job.objects.filter(user=request.user, kind=Job.Kind.SHOW, mj_job_id=mj_job_id, status__in=Job.OPEN).exists():
        raise HttpError(409, "Dieser Job wird bereits geladen")
    return JobOut.of(_create_job(request.user, Job.Kind.SHOW, mj_job_id=mj_job_id, prompt_text=f"/show {mj_job_id}"))


# Undismissed failures stay in the job tray this long, so a missed failure is still seen and retried.
FAILED_VISIBLE = timedelta(days=7)


@router.get("/jobs", response=list[JobOut])
def list_jobs(request, active: bool = False, kind: str | None = None, limit: int = 30):
    jobs = Job.objects.filter(user=request.user).prefetch_related("images")
    if active:
        # Open jobs, anything that just finished, and failures until the user dismisses (or retries) them.
        now = timezone.now()
        jobs = jobs.filter(
            Q(status__in=Job.OPEN)
            | Q(finished_at__gte=now - timedelta(seconds=30))
            | Q(status=Job.Status.FAILED, dismissed_at__isnull=True, finished_at__gte=now - FAILED_VISIBLE)
        )
    if kind:
        jobs = jobs.filter(kind=kind)
    return [JobOut.of(j) for j in jobs[: min(limit, 100)]]


@router.get("/jobs/{job_id}", response=JobOut)
def get_job(request, job_id: int):
    return JobOut.of(get_object_or_404(Job, pk=job_id, user=request.user))


@router.post("/jobs/{job_id}/cancel", response=JobOut)
def cancel_job(request, job_id: int):
    job = get_object_or_404(Job, pk=job_id, user=request.user)
    updated = Job.objects.filter(pk=job.pk, status=Job.Status.QUEUED).update(
        status=Job.Status.CANCELLED, finished_at=timezone.now()
    )
    if not updated:
        raise HttpError(409, "Nur wartende Jobs können abgebrochen werden")
    job.refresh_from_db()
    return JobOut.of(job)


@router.post("/jobs/{job_id}/retry", response=JobOut)
def retry_job(request, job_id: int):
    old = get_object_or_404(Job, pk=job_id, user=request.user)
    if old.status not in (Job.Status.FAILED, Job.Status.CANCELLED):
        raise HttpError(409, "Nur fehlgeschlagene Jobs können wiederholt werden")
    fields = {f: getattr(old, f) for f in (
        "prompt_original", "prompt_translated", "prompt_improved", "prompt_text", "params", "prompt_final",
        "parent", "action_custom_id", "action_label", "remix_prompt", "mask")}
    assets = [(ja.asset, ja.role) for ja in JobAsset.objects.filter(job=old).select_related("asset")]
    new = _create_job(request.user, old.kind, assets, **fields)
    if old.dismissed_at is None:  # the retry replaces the failure in the job tray
        old.dismissed_at = timezone.now()
        old.save(update_fields=["dismissed_at"])
    return JobOut.of(new)


@router.post("/jobs/{job_id}/dismiss", response=JobOut)
def dismiss_job(request, job_id: int):
    """Hide a finished job (in practice: a failure) from the job tray."""
    job = get_object_or_404(Job, pk=job_id, user=request.user)
    if job.status in Job.OPEN:
        raise HttpError(409, "Laufende Aufträge können nicht ausgeblendet werden")
    if job.dismissed_at is None:
        job.dismissed_at = timezone.now()
        job.save(update_fields=["dismissed_at"])
    return JobOut.of(job)


# --- images --------------------------------------------------------------------


class ActionIn(Schema):
    custom_id: str
    remix_prompt: str | None = None
    mask: str | None = None  # Vary Region: PNG data URL, white = regenerate


MAX_MASK = 8 * 1024 * 1024


def _decode_mask(data_url: str) -> bytes:
    payload = data_url.split(",", 1)[-1]
    if len(payload) > MAX_MASK:
        raise HttpError(413, "Maske zu groß")
    try:
        raw = base64.b64decode(payload, validate=True)
        coverage = mask_coverage(raw)
    except (ValueError, UnidentifiedImageError, OSError):
        raise HttpError(422, "Maske ist kein gültiges Bild")
    if coverage < 0.005:
        raise HttpError(422, "Bitte einen Bereich markieren")
    if coverage > 0.95:
        raise HttpError(422, "Der markierte Bereich ist zu groß – nutze dafür „Leicht abwandeln“ oder „Stark abwandeln“")
    return raw


@router.post("/images/{image_id}/actions", response=JobOut)
def run_action(request, image_id: int, data: ActionIn):
    image = get_object_or_404(Image, pk=image_id, user=request.user, deleted_at__isnull=True)
    action = actions.find(image.components, data.custom_id)
    if not action or not action.available:
        raise HttpError(422, "Diese Aktion ist hier nicht verfügbar")
    remix = (data.remix_prompt or "").strip() or None
    if action.needs_input and not remix:
        raise HttpError(422, "Bitte einen Prompt mit --zoom angeben")
    mask = None
    if action.needs_mask:
        if not data.mask:
            raise HttpError(422, "Bitte einen Bereich markieren")
        mask = ContentFile(_decode_mask(data.mask), name="mask.png")
    if remix:
        errors = validate_zoom(remix)
        if errors:
            raise HttpError(422, "; ".join(errors))
        if "--turbo" in remix and not UserSettings.for_user(request.user).can_turbo:
            raise HttpError(403, "Turbo ist für dich nicht freigeschaltet")
    job = _create_job(
        request.user, Job.Kind.ACTION, parent=image, action_custom_id=action.custom_id,
        action_label=action.label, remix_prompt=remix, prompt_final=remix or image.prompt_final,
        prompt_text=remix or image.prompt_final, mask=mask,
    )
    return JobOut.of(job)


class ImagePage(PageNumberPagination):
    page_size = 40


@router.get("/images", response=list[ImageOut])
@paginate(ImagePage)
def list_images(request, search: str = "", favorite: bool = False, kind: str | None = None,
                ar: str | None = None, version: str | None = None, trash: bool = False):
    images = Image.objects.filter(user=request.user)
    images = images.trashed() if trash else images.visible()
    for term in search.split():
        images = images.filter(prompt_final__icontains=term)
    if favorite:
        images = images.filter(favorite=True)
    if kind:
        images = images.filter(kind=kind)
    if ar:
        images = images.filter(prompt_final__contains=f"--ar {ar}")
    if version:
        flag = f"--niji {version.split()[-1]}" if version.startswith("niji") else f"--v {version}"
        images = images.filter(prompt_final__contains=flag)
    return [ImageOut.of(i) for i in images.order_by("-deleted_at" if trash else "-created_at")]


@router.get("/images/{image_id}", response=ImageDetail)
def get_image(request, image_id: int):
    image = get_object_or_404(Image.objects.select_related("job__parent"), pk=image_id, user=request.user)
    return _detail(image)


class ImagePatch(Schema):
    favorite: bool | None = None


@router.patch("/images/{image_id}", response=ImageDetail)
def patch_image(request, image_id: int, data: ImagePatch):
    image = get_object_or_404(Image, pk=image_id, user=request.user)
    if data.favorite is not None:
        image.favorite = data.favorite
        image.save(update_fields=["favorite"])
    return _detail(image)


@router.delete("/images/{image_id}")
def trash_image(request, image_id: int):
    Image.objects.filter(pk=image_id, user=request.user, deleted_at__isnull=True).update(deleted_at=timezone.now())
    return {"ok": True}


@router.delete("/images/{image_id}/permanent")
def delete_image_permanently(request, image_id: int):
    image = get_object_or_404(Image, pk=image_id, user=request.user, deleted_at__isnull=False)
    delete_image_files(image)
    image.delete()
    return {"ok": True}


@router.post("/trash/empty")
def empty_trash(request):
    count = 0
    for image in Image.objects.filter(user=request.user).trashed():
        delete_image_files(image)
        image.delete()
        count += 1
    return {"deleted": count}


@router.post("/images/{image_id}/restore", response=ImageDetail)
def restore_image(request, image_id: int):
    image = get_object_or_404(Image, pk=image_id, user=request.user)
    image.deleted_at = None
    image.save(update_fields=["deleted_at"])
    return _detail(image)


# --- info ----------------------------------------------------------------------


class InfoOut(Schema):
    text: str | None
    fetched_at: datetime | None
    refreshing: bool
    personalize_text: str | None
    personalize_fetched_at: datetime | None
    personalize_refreshing: bool
    active_jobs: int
    queued_jobs: int


def _open(kind: str) -> bool:
    return Job.objects.filter(kind=kind, status__in=Job.OPEN).exists()


@router.get("/info", response=InfoOut)
def info(request):
    snapshot = MjInfo.objects.first()
    return InfoOut(
        text=(snapshot.text or None) if snapshot else None,
        fetched_at=snapshot.fetched_at if snapshot else None,
        refreshing=_open(Job.Kind.INFO),
        personalize_text=(snapshot.personalize_text or None) if snapshot else None,
        personalize_fetched_at=snapshot.personalize_fetched_at if snapshot else None,
        personalize_refreshing=_open(Job.Kind.PERSONALIZE),
        active_jobs=Job.objects.filter(status__in=Job.ACTIVE).count(),
        queued_jobs=Job.objects.filter(status=Job.Status.QUEUED).count(),
    )


@router.post("/info/refresh", response=InfoOut)
def refresh_info(request):
    if not _open(Job.Kind.INFO):
        _create_job(request.user, Job.Kind.INFO)
    return info(request)


@router.post("/info/personalize", response=InfoOut)
def refresh_personalize(request):
    if not _open(Job.Kind.PERSONALIZE):
        _create_job(request.user, Job.Kind.PERSONALIZE)
    return info(request)
