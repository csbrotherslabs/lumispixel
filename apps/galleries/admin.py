from django.contrib import admin

from .deletion_guard import requires_review
from .models import Album, AlbumPhoto, Gallery


@admin.register(Gallery)
class GalleryAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and (obj is None or not requires_review([obj.pk]))

    readonly_fields = ("deleted_at",)

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj and requires_review([obj.pk]):
            return fields + ("photographer", "retention_type", "retention_until",
                             "scheduled_deletion_at", "image_count", "storage_used")
        return fields

    def delete_queryset(self, request, queryset):
        from django.core.exceptions import PermissionDenied
        if requires_review(queryset.values("pk")):
            raise PermissionDenied
        super().delete_queryset(request, queryset)

    list_display = ("name", "photographer", "client", "status", "visibility", "image_count", "updated_at")
    list_filter = ("status", "visibility")
    search_fields = ("name", "slug", "photographer__business_name", "client__first_name", "client__last_name")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Album)
class AlbumAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and (obj is None or not requires_review([obj.gallery_id]))

    def delete_queryset(self, request, queryset):
        from django.core.exceptions import PermissionDenied
        if requires_review(queryset.values("gallery_id")):
            raise PermissionDenied
        super().delete_queryset(request, queryset)

    def get_readonly_fields(self, request, obj=None):
        if obj and requires_review([obj.gallery_id]):
            return ("gallery", "cover_image")
        return super().get_readonly_fields(request, obj)

    list_display = ("name", "gallery", "visibility", "display_order", "updated_at")
    list_filter = ("visibility",)
    search_fields = ("name", "gallery__name")


admin.site.register(AlbumPhoto)
