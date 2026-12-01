"""Map Midjourney button custom_ids to German UI actions.

The UI renders whatever buttons MJ attached to a result message, so new or
version-specific buttons keep working; this module only adds labels and hints.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .events import iter_buttons


@dataclass(frozen=True)
class Action:
    custom_id: str
    label: str
    group: str  # pick | vary | upscale | zoom | pan | other
    remix: bool = False  # MJ opens the Remix dialog (account has Remix on)
    needs_input: bool = False  # user must provide a value (custom zoom)
    needs_mask: bool = False  # Vary Region: user paints the area to regenerate
    available: bool = True  # False = shown but not yet supported by igen
    used: bool = False  # Discord marks already-pressed buttons with style 1 (primary)


_RULES: list[tuple[re.Pattern, dict]] = [
    (re.compile(r"^MJ::JOB::upsample::(\d)::"), {"label": "U{0}", "group": "pick"}),
    (re.compile(r"^MJ::JOB::variation::(\d)::"), {"label": "V{0}", "group": "pick", "remix": True}),
    (re.compile(r"^MJ::JOB::reroll::"), {"label": "Vier neue Bilder", "group": "pick", "remix": True}),
    (re.compile(r"^MJ::JOB::upsample_.*_subtle::"), {"label": "Größer (Details bleiben)", "group": "upscale"}),
    (re.compile(r"^MJ::JOB::upsample_.*_creative::"), {"label": "Größer (mehr Details)", "group": "upscale"}),
    (re.compile(r"^MJ::JOB::low_variation::"), {"label": "Leicht abwandeln", "group": "vary", "remix": True}),
    (re.compile(r"^MJ::JOB::high_variation::"), {"label": "Stark abwandeln", "group": "vary", "remix": True}),
    (re.compile(r"^MJ::Inpaint::"), {"label": "Bereich neu malen", "group": "vary", "remix": True, "needs_mask": True}),
    (re.compile(r"^MJ::Outpaint::50::"), {"label": "Mehr Umgebung (2×)", "group": "zoom"}),
    (re.compile(r"^MJ::Outpaint::75::"), {"label": "Etwas mehr Umgebung (1,5×)", "group": "zoom"}),
    (re.compile(r"^MJ::Outpaint::100::"), {"label": "Quadratisch erweitern", "group": "zoom"}),
    (re.compile(r"^MJ::CustomZoom::"), {"label": "Umgebung frei wählen", "group": "zoom", "needs_input": True}),
    (re.compile(r"^MJ::JOB::pan_left::"), {"label": "⬅️", "group": "pan", "remix": True}),
    (re.compile(r"^MJ::JOB::pan_right::"), {"label": "➡️", "group": "pan", "remix": True}),
    (re.compile(r"^MJ::JOB::pan_up::"), {"label": "⬆️", "group": "pan", "remix": True}),
    (re.compile(r"^MJ::JOB::pan_down::"), {"label": "⬇️", "group": "pan", "remix": True}),
]

# Never offered in igen (out of scope or meaningless outside Discord).
_HIDDEN = re.compile(r"^MJ::(JOB::animate_|CancelJob::|BOOKMARK|Job::Bookmark)")


def actions_for(components: list) -> list[Action]:
    result = []
    for button in iter_buttons(components):
        custom_id = button.get("custom_id")
        if not custom_id or _HIDDEN.match(custom_id):
            continue  # link buttons have no custom_id
        used = button.get("style") in (1, 3)  # 2 = grey/unused, 1/3 = already pressed
        for pattern, spec in _RULES:
            match = pattern.match(custom_id)
            if match:
                label = spec["label"].format(*match.groups())
                result.append(Action(custom_id=custom_id, **{**spec, "label": label}, used=used))
                break
        else:
            label = button.get("label") or (button.get("emoji") or {}).get("name") or custom_id
            result.append(Action(custom_id=custom_id, label=label, group="other", available=False))
    return result


def find(components: list, custom_id: str) -> Action | None:
    return next((a for a in actions_for(components) if a.custom_id == custom_id), None)


def is_grid(components: list) -> bool:
    return any(b.get("custom_id", "").startswith("MJ::JOB::upsample::") for b in iter_buttons(components))


def pick_index(custom_id: str) -> int | None:
    """Quadrant (1-4) an action refers to, if any."""
    match = re.match(r"^MJ::JOB::(?:upsample|variation)::(\d)::", custom_id)
    return int(match.group(1)) if match else None
