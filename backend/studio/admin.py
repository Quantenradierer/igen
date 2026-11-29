from django.contrib import admin

from .models import Asset, Image, Job, JobAsset, MjInfo


class JobAssetInline(admin.TabularInline):
    model = JobAsset
    extra = 0
    raw_id_fields = ("asset",)


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "kind", "status", "progress", "action_label", "created_at")
    list_filter = ("status", "kind", "user")
    search_fields = ("prompt_text", "prompt_final", "mj_job_id", "nonce", "interaction_id")
    raw_id_fields = ("parent",)
    inlines = [JobAssetInline]
    readonly_fields = ("created_at", "submitted_at", "finished_at")


@admin.register(Image)
class ImageAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "kind", "mj_job_id", "favorite", "deleted_at", "created_at")
    list_filter = ("kind", "favorite", "user")
    search_fields = ("prompt_final", "mj_job_id")
    raw_id_fields = ("job",)


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "source", "width", "height", "created_at")
    raw_id_fields = ("origin_image",)


admin.site.register(MjInfo)
admin.site.site_header = "igen Verwaltung"
