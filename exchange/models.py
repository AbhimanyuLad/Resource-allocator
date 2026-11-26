from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


class Resource(models.Model):
    """A tradable resource/commodity."""

    name = models.CharField(max_length=100, unique=True)
    category = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=30, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Run(models.Model):
    """One simulation run, started from one uploaded Excel file."""

    STATUS_RUNNING = "RUNNING"
    STATUS_COMPLETED = "COMPLETED"
    STATUS_RESET = "RESET"
    STATUS_FAILED = "FAILED"
    STATUS_CHOICES = [
        (STATUS_RUNNING, "Running"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_RESET, "Reset"),
        (STATUS_FAILED, "Failed"),
    ]

    file_name = models.CharField(max_length=255, blank=True)
    total_rows = models.PositiveIntegerField(default=0)
    processed_rows = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_RUNNING
    )
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return f"Run #{self.pk} - {self.status} ({self.processed_rows}/{self.total_rows})"


class Order(models.Model):
    """An order as it was submitted, plus its live fill state."""

    SIDE_BUY = "BUY"
    SIDE_SELL = "SELL"
    SIDE_CHOICES = [
        (SIDE_BUY, "Buy"),
        (SIDE_SELL, "Sell"),
    ]

    STATUS_PENDING = "PENDING"
    STATUS_PARTIALLY_FILLED = "PARTIALLY_FILLED"
    STATUS_FILLED = "FILLED"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_REJECTED = "REJECTED"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_PARTIALLY_FILLED, "Partially Filled"),
        (STATUS_FILLED, "Filled"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_REJECTED, "Rejected"),
    ]

    run = models.ForeignKey(
        Run, on_delete=models.CASCADE, related_name="orders", null=True, blank=True
    )
    customer_code = models.CharField(max_length=50, db_index=True)
    resource = models.ForeignKey(
        Resource, on_delete=models.PROTECT, related_name="orders"
    )
    side = models.CharField(max_length=4, choices=SIDE_CHOICES)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    executed_quantity = models.PositiveIntegerField(default=0)
    remaining_quantity = models.PositiveIntegerField(default=0)
    price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING
    )
    simulated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["run", "status"]),
            models.Index(fields=["resource", "side", "status"]),
        ]

    def __str__(self) -> str:
        return (
            f"{self.customer_code} - {self.resource.name} - "
            f"{self.side} {self.quantity} @ {self.price}"
        )


class Trade(models.Model):
    """A completed match between one buy order and one sell order."""

    run = models.ForeignKey(
        Run, on_delete=models.CASCADE, related_name="trades", null=True, blank=True
    )
    resource = models.ForeignKey(
        Resource, on_delete=models.PROTECT, related_name="trades"
    )
    buy_order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="buy_trades"
    )
    sell_order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="sell_trades"
    )
    quantity = models.PositiveIntegerField()
    trade_price = models.DecimalField(max_digits=14, decimal_places=2)
    simulated_at = models.DateTimeField(null=True, blank=True)
    executed_at = models.DateTimeField(auto_now_add=True)
    transaction_reference = models.CharField(max_length=100, unique=True)
    transaction_status = models.CharField(max_length=20, default="COMPLETED")
    transaction_amount = models.DecimalField(max_digits=16, decimal_places=2)

    class Meta:
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["run"]),
            models.Index(fields=["resource"]),
        ]

    def __str__(self) -> str:
        return f"Trade #{self.pk} - {self.transaction_reference}"


class TelemetrySample(models.Model):
    """A point-in-time process + matching snapshot for a live run report."""

    run = models.ForeignKey(
        Run, on_delete=models.CASCADE, related_name="samples"
    )
    sampled_at = models.DateTimeField(auto_now_add=True)

    rss_mb = models.FloatField(default=0)
    py_current_mb = models.FloatField(null=True, blank=True)
    py_peak_mb = models.FloatField(null=True, blank=True)
    cpu_percent = models.FloatField(default=0)
    cpu_user_s = models.FloatField(default=0)
    cpu_system_s = models.FloatField(default=0)
    threads = models.PositiveIntegerField(default=0)

    orders = models.PositiveIntegerField(default=0)
    trades = models.PositiveIntegerField(default=0)
    volume = models.PositiveIntegerField(default=0)
    match_ms_avg = models.FloatField(default=0)
    match_ms_p50 = models.FloatField(default=0)
    match_ms_p95 = models.FloatField(default=0)
    match_ms_p99 = models.FloatField(default=0)
    match_ms_max = models.FloatField(default=0)
    heap_ops = models.PositiveIntegerField(default=0)
    book_orders = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sampled_at"]
        indexes = [models.Index(fields=["run", "sampled_at"])]

    def __str__(self) -> str:
        return f"Sample #{self.pk} - run {self.run_id} - {self.sampled_at:%H:%M:%S}"
