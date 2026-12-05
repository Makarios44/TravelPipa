from django.contrib import admin

from .models import Delivery, Task, Usage


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("created_at", "agent", "status", "weekly", "created_by")
    list_filter = ("agent", "status", "weekly")


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    list_display = ("created_at", "agent", "title", "kind", "status", "decided_by")
    list_filter = ("agent", "status", "kind")
    search_fields = ("title", "body")


@admin.register(Usage)
class UsageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "agent", "model", "input_tokens", "output_tokens", "cost_usd", "ok")
    list_filter = ("agent", "ok")
