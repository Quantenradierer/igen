"""Build and validate the final Midjourney prompt string from structured input."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Parameters MJ understands; a preset must not shadow one of these.
MJ_PARAMS = {
    "ar", "aspect", "v", "version", "niji", "stylize", "s", "chaos", "c", "weird", "w",
    "quality", "q", "style", "raw", "sref", "sw", "sv", "oref", "ow", "cref", "cw", "p",
    "personalize", "profile", "no", "tile", "exp", "seed", "sameseed", "fast", "relax", "turbo",
    "draft", "r", "repeat", "iw", "zoom", "stop", "video", "motion", "loop", "end", "public", "stealth",
}

MODES = ("fast", "turbo", "relax")
QUALITIES = (0.25, 0.5, 1, 2, 4)

# key: (min, max, flag)
_INT_PARAMS = {
    "stylize": (0, 1000, "--stylize"),
    "chaos": (0, 100, "--chaos"),
    "weird": (0, 3000, "--weird"),
    "exp": (0, 100, "--exp"),
    "sw": (0, 1000, "--sw"),
    "ow": (1, 1000, "--ow"),
    "seed": (0, 4294967295, "--seed"),
    "stop": (10, 100, "--stop"),
}


@dataclass
class PromptInput:
    text: str
    image_urls: list[str] = field(default_factory=list)
    sref_urls: list[str] = field(default_factory=list)
    oref_url: str | None = None
    params: dict = field(default_factory=dict)
    suffix: str = ""


class PromptError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def validate_params(params: dict) -> list[str]:
    errors = []
    for key, (lo, hi, _) in _INT_PARAMS.items():
        value = params.get(key)
        if value in (None, ""):
            continue
        try:
            number = int(value)
        except (TypeError, ValueError):
            errors.append(f"{key}: muss eine ganze Zahl sein")
            continue
        if not lo <= number <= hi:
            errors.append(f"{key}: erlaubt sind {lo}–{hi}")
    ar = params.get("ar")
    if ar and not re.fullmatch(r"\d{1,3}:\d{1,3}", str(ar)):
        errors.append("ar: Format z. B. 16:9")
    quality = params.get("quality")
    if quality not in (None, "") and float(quality) not in QUALITIES:
        errors.append("quality: erlaubt sind 0.25, 0.5, 1, 2, 4")
    iw = params.get("iw")
    if iw not in (None, "") and not 0 <= float(iw) <= 3:
        errors.append("iw: erlaubt sind 0–3")
    mode = params.get("mode")
    if mode and mode not in MODES:
        errors.append("mode: fast, turbo oder relax")
    return errors


def expand_presets(text: str, presets: dict[str, str]) -> str:
    """Replace `--name` tokens with the preset's parameter string (like /prefer option set)."""

    def repl(match: re.Match) -> str:
        name = match.group(1)
        if name.lower() in MJ_PARAMS or name not in presets:
            return match.group(0)
        return presets[name]

    return re.sub(r"--([A-Za-z][\w-]*)", repl, text)


def params_to_args(params: dict) -> list[str]:
    args: list[str] = []
    version = str(params.get("version") or "").strip()
    if version:
        args.append(f"--niji {version.split()[-1]}" if version.startswith("niji") else f"--v {version}")
    if params.get("ar"):
        args.append(f"--ar {params['ar']}")
    for key, (_, _, flag) in _INT_PARAMS.items():
        if key in ("sw", "ow"):
            continue  # emitted next to sref / oref
        if params.get(key) not in (None, ""):
            args.append(f"{flag} {int(params[key])}")
    if params.get("quality") not in (None, ""):
        args.append(f"--q {_num(params['quality'])}")
    if params.get("iw") not in (None, ""):
        args.append(f"--iw {_num(params['iw'])}")
    if params.get("style_raw"):
        args.append("--style raw")
    personalize = params.get("personalize")
    if personalize is True or personalize == "":
        args.append("--p")
    elif personalize:
        args.append(f"--p {personalize}")
    if params.get("no"):
        args.append(f"--no {params['no']}")
    if params.get("tile"):
        args.append("--tile")
    if params.get("draft"):
        args.append("--draft")
    if params.get("raw"):
        args.append(str(params["raw"]).strip())
    return args


def build(data: PromptInput, presets: dict[str, str] | None = None) -> str:
    """Compose the exact string sent to /imagine. Raises PromptError on invalid params."""
    errors = validate_params(data.params)
    text = " ".join(data.text.split())
    if not text and not data.image_urls:
        errors.append("Prompt ist leer")
    if errors:
        raise PromptError(errors)

    parts: list[str] = [*data.image_urls, text]
    parts += params_to_args(data.params)
    sref = [*data.sref_urls, *str(data.params.get("sref_codes") or "").split()]
    if sref:
        parts.append("--sref " + " ".join(sref))
        if data.params.get("sw") not in (None, ""):
            parts.append(f"--sw {int(data.params['sw'])}")
    if data.oref_url:
        parts.append(f"--oref {data.oref_url}")
        if data.params.get("ow") not in (None, ""):
            parts.append(f"--ow {int(data.params['ow'])}")
    if data.suffix.strip():
        parts.append(data.suffix.strip())
    if data.params.get("mode"):
        parts.append(f"--{data.params['mode']}")

    prompt = " ".join(p for p in parts if p)
    return expand_presets(prompt, presets or {}) if presets else prompt


def validate_zoom(prompt: str) -> list[str]:
    match = re.search(r"--zoom\s+([\d.]+)", prompt)
    if match and not 1.0 <= float(match.group(1)) <= 2.0:
        return ["--zoom: erlaubt sind 1.0–2.0"]
    return []


def _num(value) -> str:
    number = float(value)
    return str(int(number)) if number.is_integer() else str(number)
