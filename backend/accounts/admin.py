from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.db.models import Count

from .models import Preset, UserSettings


class UserSettingsInline(admin.StackedInline):
    model = UserSettings
    can_delete = False
    fields = ("can_turbo", "translate_default", "improve_default", "suffix", "defaults")


class PresetInline(admin.TabularInline):
    model = Preset
    extra = 0


admin.site.unregister(User)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    inlines = [UserSettingsInline, PresetInline]
    list_display = ("username", "is_active", "is_staff", "job_count", "last_login")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_jobs=Count("jobs"))

    @admin.display(description="Jobs", ordering="_jobs")
    def job_count(self, obj):
        return obj._jobs
