from django.contrib import admin
from django.urls import path

from studio.views import protected_media

from .api import api

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api.urls),
    path("media/<path:path>", protected_media, name="media"),
]
