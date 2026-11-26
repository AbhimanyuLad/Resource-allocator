from django.contrib import admin

from .models import Order, Resource, Run, Trade


@admin.register(Resource)
class ResourceAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "unit", "is_active", "created_at")
    list_filter = ("is_active", "category")
    search_fields = ("name", "category", "description")


@admin.register(Run)
class RunAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "file_name",
        "status",
        "processed_rows",
        "total_rows",
        "started_at",
        "finished_at",
    )
    list_filter = ("status",)
    search_fields = ("file_name",)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "run",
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
    list_select_related = ("run", "resource")


@admin.register(Trade)
class TradeAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "run",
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
    list_select_related = ("run", "resource", "buy_order", "sell_order")
