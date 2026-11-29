"""Turn a Job's structured prompt input into the final MJ prompt (shared by API preview and worker)."""

from __future__ import annotations

from accounts.models import Preset, UserSettings
from midjourney import prompt as mjprompt
from midjourney.banned import find_banned

from .models import Job, JobAsset


def merged_params(user, params: dict) -> dict:
    """User defaults overlaid by explicitly given params (None/'' in params = use default)."""
    defaults = UserSettings.for_user(user).defaults or {}
    merged = dict(defaults)
    for key, value in (params or {}).items():
        if value is None:
            continue
        merged[key] = value
    return {k: v for k, v in merged.items() if v is not None and v != "" and v is not False}


def presets_for(user) -> dict[str, str]:
    return dict(Preset.objects.filter(user=user).values_list("name", "params"))


def build_for(user, text: str, params: dict, urls_by_role: dict[str, list[str]]) -> str:
    settings = UserSettings.for_user(user)
    data = mjprompt.PromptInput(
        text=text,
        image_urls=urls_by_role.get(JobAsset.Role.IMAGE, []),
        sref_urls=urls_by_role.get(JobAsset.Role.SREF, []),
        oref_url=(urls_by_role.get(JobAsset.Role.OREF) or [None])[0],
        params=params,
        suffix=settings.suffix,
    )
    return mjprompt.build(data, presets_for(user))


def placeholder_urls(role_counts: dict[str, int]) -> dict[str, list[str]]:
    return {role: [f"<{role}{i}>" for i in range(1, n + 1)] for role, n in role_counts.items()}


def final_prompt(job: Job, urls_by_role: dict[str, list[str]]) -> str:
    return build_for(job.user, job.prompt_text, job.params, urls_by_role)


def warnings_for(text: str) -> list[str]:
    return [f"„{w}“ wird von Midjourney oft abgelehnt" for w in find_banned(text)]
