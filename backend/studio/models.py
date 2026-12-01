import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


def _user_dir(user_id: int, sub: str, filename: str) -> str:
    return f"u{user_id}/{sub}/{filename}"


def asset_path(instance, filename):
    return _user_dir(instance.user_id, "assets", f"{uuid.uuid4().hex}.webp")


def mask_path(instance, filename):
    return _user_dir(instance.user_id, "masks", f"{uuid.uuid4().hex}.png")


def preview_path(instance, filename):
    return _user_dir(instance.user_id, "previews", f"{instance.pk or uuid.uuid4().hex}.webp")


class Asset(models.Model):
    """An input image (image prompt, sref, oref, blend, describe)."""

    class Source(models.TextChoices):
        UPLOAD = "upload", "Hochgeladen"
        GALLERY = "gallery", "Aus Galerie"
        URL = "url", "Externe URL"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="assets")
    file = models.ImageField(upload_to=asset_path)  # width/height set on save (Django cannot size WebP)
    width = models.PositiveIntegerField(null=True)
    height = models.PositiveIntegerField(null=True)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.UPLOAD)
    source_url = models.URLField(max_length=2000, blank=True)
    origin_image = models.ForeignKey("Image", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    discord_url = models.URLField(max_length=2000, blank=True)
    discord_url_expires = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Job(models.Model):
    class Kind(models.TextChoices):
        IMAGINE = "imagine", "Imagine"
        BLEND = "blend", "Blend"
        DESCRIBE = "describe", "Describe"
        SHORTEN = "shorten", "Shorten"
        ACTION = "action", "Aktion"
        INFO = "info", "Info"
        SHOW = "show", "Show"
        PERSONALIZE = "personalize", "Personalisierung"

    class Status(models.TextChoices):
        QUEUED = "queued", "Wartet"
        SUBMITTING = "submitting", "Wird gesendet"
        SUBMITTED = "submitted", "Gesendet"
        RUNNING = "running", "Läuft"
        COMPLETED = "completed", "Fertig"
        FAILED = "failed", "Fehlgeschlagen"
        CANCELLED = "cancelled", "Abgebrochen"

    ACTIVE = (Status.SUBMITTING, Status.SUBMITTED, Status.RUNNING)
    OPEN = (Status.QUEUED, *ACTIVE)

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="jobs")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED, db_index=True)

    # Prompt pipeline (imagine / shorten)
    prompt_original = models.TextField(blank=True)
    prompt_translated = models.TextField(blank=True)
    prompt_improved = models.TextField(blank=True)
    prompt_text = models.TextField(blank=True, help_text="Vom Benutzer gewählter Text")
    params = models.JSONField(default=dict, blank=True)
    prompt_final = models.TextField(blank=True)
    assets = models.ManyToManyField(Asset, through="JobAsset", related_name="jobs", blank=True)

    # Actions
    parent = models.ForeignKey("Image", null=True, blank=True, on_delete=models.SET_NULL, related_name="child_jobs")
    action_custom_id = models.CharField(max_length=200, blank=True)
    action_label = models.CharField(max_length=60, blank=True)
    remix_prompt = models.TextField(null=True, blank=True, help_text="Leer = Prompt unverändert")
    mask = models.ImageField(upload_to=mask_path, null=True, blank=True, help_text="Vary Region: weiß = neu erzeugen")

    # Discord correlation
    nonce = models.CharField(max_length=32, blank=True, db_index=True)
    interaction_id = models.CharField(max_length=32, blank=True, db_index=True)
    mj_job_id = models.CharField(max_length=36, blank=True, db_index=True)
    progress_message_id = models.CharField(max_length=32, blank=True)

    progress = models.PositiveSmallIntegerField(default=0)
    mj_queued = models.BooleanField(default=False)
    preview = models.ImageField(upload_to=preview_path, null=True, blank=True)
    text_result = models.JSONField(null=True, blank=True)
    error_title = models.CharField(max_length=200, blank=True)
    error_message = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    dismissed_at = models.DateTimeField(null=True, blank=True, help_text="Fehlschlag vom Benutzer ausgeblendet")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} #{self.pk} ({self.status})"

    def fail(self, title: str, message: str = "") -> None:
        self.status = self.Status.FAILED
        self.error_title = title[:200]
        self.error_message = message
        self.finished_at = timezone.now()


class JobAsset(models.Model):
    class Role(models.TextChoices):
        IMAGE = "image", "Bildprompt"
        SREF = "sref", "Stilreferenz"
        OREF = "oref", "Omni-Referenz"
        BLEND = "blend", "Blend"
        DESCRIBE = "describe", "Describe"

    job = models.ForeignKey(Job, on_delete=models.CASCADE)
    asset = models.ForeignKey(Asset, on_delete=models.PROTECT)
    role = models.CharField(max_length=10, choices=Role.choices)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["role", "position"]


def image_dir(instance) -> str:
    return f"u{instance.user_id}/images/{instance.mj_job_id or uuid.uuid4().hex}"


def image_path(instance, filename):
    return f"{image_dir(instance)}/{filename}"


class ImageQuerySet(models.QuerySet):
    def visible(self):
        return self.filter(deleted_at__isnull=True)

    def trashed(self):
        return self.filter(deleted_at__isnull=False)


class Image(models.Model):
    class Kind(models.TextChoices):
        GRID = "grid", "Raster"
        SINGLE = "single", "Einzelbild"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="images")
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="images")
    kind = models.CharField(max_length=6, choices=Kind.choices)
    file = models.ImageField(upload_to=image_path, help_text="Original, verlustfreies WebP")
    thumbnail = models.ImageField(upload_to=image_path)
    quadrants = models.JSONField(default=list, blank=True, help_text="Pfade der 4 Vorschaubilder (Raster)")
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    mj_job_id = models.CharField(max_length=36, db_index=True)
    discord_message_id = models.CharField(max_length=32, db_index=True)
    components = models.JSONField(default=list)
    prompt_final = models.TextField(blank=True)
    favorite = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = ImageQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.mj_job_id}"

    @property
    def parent(self):
        return self.job.parent


class MjInfo(models.Model):
    """Last /info answer (account-wide), refreshed only on request."""

    text = models.TextField(blank=True)
    fetched_at = models.DateTimeField(null=True, blank=True)
    personalize_text = models.TextField(blank=True)
    personalize_fetched_at = models.DateTimeField(null=True, blank=True)


class Chat(models.Model):
    """Simple mode: a conversation with the LLM, which proposes prompts and parameters."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chats")
    title = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return self.title or f"Chat #{self.pk}"


class ChatMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "Benutzer"
        ASSISTANT = "assistant", "Assistent"
        RESULT = "result", "Ergebnis"  # a job started from the chat (e.g. upscale of a chat image)

    chat = models.ForeignKey(Chat, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=Role.choices)
    text = models.TextField(blank=True)
    proposal = models.JSONField(null=True, blank=True, help_text="Vorschlag des Assistenten: Prompt + Parameter")
    ideas = models.JSONField(default=list, blank=True)
    job = models.ForeignKey(Job, null=True, blank=True, on_delete=models.SET_NULL, related_name="chat_messages")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
