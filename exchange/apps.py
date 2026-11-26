from django.apps import AppConfig


class ExchangeConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "exchange"
    verbose_name = "Resource Exchange"

    def ready(self) -> None:
        from django.conf import settings

        if getattr(settings, "EXCHANGE_ENABLE_TRACEMALLOC", False):
            import tracemalloc

            if not tracemalloc.is_tracing():
                tracemalloc.start()
