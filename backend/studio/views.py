import mimetypes
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponse


@login_required
def protected_media(request, path: str):
    """Serve a user's own media only. In production nginx sends the bytes (X-Accel-Redirect)."""
    if not path.startswith(f"u{request.user.pk}/") or ".." in Path(path).parts:
        raise Http404
    if settings.MEDIA_ACCEL_PREFIX:
        response = HttpResponse()
        response["X-Accel-Redirect"] = f"{settings.MEDIA_ACCEL_PREFIX.rstrip('/')}/{path}"
        response["Content-Type"] = mimetypes.guess_type(path)[0] or "application/octet-stream"
    else:
        file = Path(settings.MEDIA_ROOT) / path
        if not file.is_file():
            raise Http404
        response = FileResponse(file.open("rb"))
    response["Cache-Control"] = "private, max-age=31536000, immutable"
    if request.GET.get("download"):
        response["Content-Disposition"] = f'attachment; filename="igen-{Path(path).parent.name}.webp"'
    return response
