from django.contrib import admin
from django.utils.html import format_html
from .models import WorkshopProfile, UserProfile, ServiceRequest, Bid, ChatMessage, Notification

# Branding: AntiGravity Control Center
admin.site.site_header = "AntiGravity Control Center"
admin.site.site_title = "AntiGravity Admin Portal"
admin.site.index_title = "Welcome to AntiGravity Management"

@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = ('vehicle_name', 'status', 'customer', 'created_at', 'image_preview')
    list_filter = ('status', 'assigned_workshop', 'created_at')
    search_fields = ('vehicle_name', 'customer__email', 'customer__username')
    readonly_fields = ('image_preview_large',)

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="width: 50px; height: 50px; border-radius: 8px; object-fit: cover;" />', obj.image.url)
        return "No Image"
    image_preview.short_description = 'Preview'

    def image_preview_large(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="max-width: 300px; border-radius: 12px;" />', obj.image.url)
        return "No Image"
    image_preview_large.short_description = 'Vehicle Photo'

@admin.register(WorkshopProfile)
class WorkshopProfileAdmin(admin.ModelAdmin):
    list_display = ('shop_name', 'owner_name', 'phone', 'is_verified', 'created_at')
    list_filter = ('is_verified',)
    search_fields = ('shop_name', 'owner_name', 'cnic')

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'phone', 'profile_pic_preview')
    
    def profile_pic_preview(self, obj):
        if obj.profile_pic:
            return format_html('<img src="{}" style="width: 40px; height: 40px; border-radius: 50%;" />', obj.profile_pic.url)
        return "No Photo"

admin.site.register(Bid)
admin.site.register(ChatMessage)
admin.site.register(Notification)
