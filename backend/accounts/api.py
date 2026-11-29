from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from ninja import Router, Schema
from ninja.errors import HttpError

from midjourney.prompt import validate_params

from .models import Preset, UserSettings

router = Router(tags=["konto"])


class LoginIn(Schema):
    username: str
    password: str


class MeOut(Schema):
    username: str
    can_turbo: bool


def _me(user) -> MeOut:
    return MeOut(username=user.get_username(), can_turbo=UserSettings.for_user(user).can_turbo)


@router.get("/auth/csrf", auth=None)
def csrf(request):
    return {"csrftoken": get_token(request)}


@router.post("/auth/login", auth=None, response=MeOut)
def do_login(request, data: LoginIn):
    user = authenticate(request, username=data.username, password=data.password)
    if user is None:
        raise HttpError(401, "Benutzername oder Passwort falsch")
    login(request, user)
    return _me(user)


@router.post("/auth/logout")
def do_logout(request):
    logout(request)
    return {"ok": True}


@router.get("/auth/me", response=MeOut)
def me(request):
    return _me(request.user)


class SettingsIO(Schema):
    defaults: dict = {}
    suffix: str = ""
    translate_default: bool = False
    improve_default: bool = False


class SettingsOut(SettingsIO):
    can_turbo: bool


def _settings_out(s: UserSettings) -> SettingsOut:
    return SettingsOut(
        defaults=s.defaults, suffix=s.suffix, translate_default=s.translate_default,
        improve_default=s.improve_default, can_turbo=s.can_turbo,
    )


@router.get("/settings", response=SettingsOut)
def get_settings(request):
    return _settings_out(UserSettings.for_user(request.user))


@router.put("/settings", response=SettingsOut)
def put_settings(request, data: SettingsIO):
    errors = validate_params(data.defaults)
    if errors:
        raise HttpError(422, "; ".join(errors))
    s = UserSettings.for_user(request.user)
    if data.defaults.get("mode") == "turbo" and not s.can_turbo:
        raise HttpError(403, "Turbo ist für dich nicht freigeschaltet")
    s.defaults, s.suffix = data.defaults, data.suffix.strip()
    s.translate_default, s.improve_default = data.translate_default, data.improve_default
    s.save()
    return _settings_out(s)


class PresetIn(Schema):
    name: str
    params: str


class PresetOut(PresetIn):
    id: int


@router.get("/presets", response=list[PresetOut])
def list_presets(request):
    return Preset.objects.filter(user=request.user)


def _save_preset(preset: Preset, data: PresetIn) -> Preset:
    from django.core.exceptions import ValidationError
    from django.db import IntegrityError

    preset.name, preset.params = data.name.strip().lstrip("-"), data.params.strip()
    try:
        preset.full_clean(exclude=["user"])
        preset.save()
    except ValidationError as exc:
        raise HttpError(422, "; ".join(m for msgs in exc.message_dict.values() for m in msgs))
    except IntegrityError:
        raise HttpError(409, "Ein Preset mit diesem Namen existiert bereits")
    return preset


@router.post("/presets", response=PresetOut)
def create_preset(request, data: PresetIn):
    return _save_preset(Preset(user=request.user), data)


@router.put("/presets/{preset_id}", response=PresetOut)
def update_preset(request, preset_id: int, data: PresetIn):
    preset = Preset.objects.filter(user=request.user, pk=preset_id).first()
    if not preset:
        raise HttpError(404, "Nicht gefunden")
    return _save_preset(preset, data)


@router.delete("/presets/{preset_id}")
def delete_preset(request, preset_id: int):
    Preset.objects.filter(user=request.user, pk=preset_id).delete()
    return {"ok": True}
