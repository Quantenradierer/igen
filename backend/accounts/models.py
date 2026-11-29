from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models


class UserSettings(models.Model):
    """Per-user defaults; replaces Discord's account-wide /settings and /prefer suffix."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="igen_settings")
    defaults = models.JSONField(default=dict, blank=True, help_text="Parameter-Defaults (version, ar, stylize, mode …)")
    suffix = models.CharField(max_length=500, blank=True, help_text="Wird an jeden Prompt angehängt")
    translate_default = models.BooleanField(default=False)
    improve_default = models.BooleanField(default=False)
    can_turbo = models.BooleanField(default=False, help_text="Darf den Turbo-Modus verwenden")

    class Meta:
        verbose_name = "Benutzereinstellungen"
        verbose_name_plural = "Benutzereinstellungen"

    def __str__(self) -> str:
        return f"Einstellungen von {self.user}"

    @classmethod
    def for_user(cls, user) -> "UserSettings":
        obj, _ = cls.objects.get_or_create(user=user)
        return obj


class Preset(models.Model):
    """Named parameter snippet usable as `--name` in prompts (like /prefer option set)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="presets")
    name = models.CharField(
        max_length=40,
        validators=[RegexValidator(r"^[A-Za-z][\w-]*$", "Nur Buchstaben, Ziffern, - und _; Anfang mit Buchstabe")],
    )
    params = models.CharField(max_length=1000)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="unique_preset_per_user")]

    def __str__(self) -> str:
        return f"--{self.name}"
