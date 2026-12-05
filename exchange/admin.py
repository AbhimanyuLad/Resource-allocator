from django.contrib import admin

from .models import Order, Resource, Session, TelemetrySample, Trade


@admin.register(Resource)
class ResourceAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "unit", "is_active", "created_at")
    list_filter = ("is_active", "category")
    search_fields = ("name", "category", "description")


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "display_name",
        "status",
        "stage",
        "order_count",
        "trade_count",
        "progress",
        "started_at",
        "finished_at",
    )
    list_filter = ("status", "source_kind")
    search_fields = ("name", "file_name")
    readonly_fields = ("started_at", "finished_at")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "session",
        "sequence",
        "customer_code",
        "resource",
        "side",
        "quantity",
        "executed_quantity",
        "remaining_quantity",
        "price",
        "status",
        "simulated_at",
    )
    list_filter = ("side", "status", "resource")
    search_fields = ("customer_code", "resource__name")
    list_select_related = ("session", "resource")


@admin.register(Trade)
class TradeAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "session",
        "resource",
        "buy_order",
        "sell_order",
        "quantity",
        "trade_price",
        "transaction_amount",
        "simulated_at",
    )
    list_filter = ("resource", "transaction_status")
    search_fields = ("transaction_reference",)
    list_select_related = ("session", "resource", "buy_order", "sell_order")


@admin.register(TelemetrySample)
class TelemetrySampleAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "sampled_at", "orders", "trades", "rss_mb")
    list_filter = ("session",)
