"""Database models for the session-based exchange.

A **session** is one order workbook.  The server reads the workbook once,
matches every order against the same heap engine used everywhere in this
project, and stores the result in three places:

* ``Order`` and ``Trade`` rows for durable history and Excel exports.
* a compact replay timeline file (``timeline.jsonl``) on disk, which the
  browser streams and plays like a recording;
* an analysis file (``analysis.json``) with the Market Map, KPIs, and report.

The split matters.  Writing one database row per order *while* a demo is being
watched makes the demo slow.  Bulk-processing first and storing a replay file
makes playback instant and seekable.
"""

from decimal import Decimal
from pathlib import Path

from django.core.validators import MinValueValidator
from django.db import models


class Resource(models.Model):
    """A tradable resource/commodity. Every resource gets its own order book."""

    # Real workbooks often carry long participant identifiers (email
    # addresses, account keys). 255 keeps the column identical to common
    # external customer-code formats while remaining safely indexable.
    name = models.CharField(max_length=255, unique=True)
    category = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=30, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Session(models.Model):
    """One uploaded workbook, processed once and replayed many times.

    Lifecycle::

        PROCESSING -> READY
                   -> FAILED

    ``stage`` and ``progress`` exist so the session page can show what the
    background worker is doing (reading, matching, saving).  ``summary`` holds
    the compact KPI dictionary; the larger analysis (Market Map buckets,
    trade sample) lives in the session directory as JSON.
    """

    STATUS_PROCESSING = "PROCESSING"
    STATUS_READY = "READY"
    STATUS_FAILED = "FAILED"
    STATUS_CHOICES = [
        (STATUS_PROCESSING, "Processing"),
        (STATUS_READY, "Ready"),
        (STATUS_FAILED, "Failed"),
    ]

    name = models.CharField(max_length=140, blank=True)
    file_name = models.CharField(max_length=255)
    sheet_name = models.CharField(max_length=120, blank=True)
    source_kind = models.CharField(max_length=20, default="upload")

    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_PROCESSING
    )
    stage = models.CharField(max_length=20, default="queued")
    progress = models.PositiveSmallIntegerField(default=0)
    message = models.CharField(max_length=255, blank=True)

    # Row counts and the headline facts the session list needs without
    # loading the full analysis file.
    total_rows = models.PositiveIntegerField(default=0)
    order_count = models.PositiveIntegerField(default=0)
    trade_count = models.PositiveIntegerField(default=0)
    resource_count = models.PositiveIntegerField(default=0)
    duration_seconds = models.FloatField(default=0)

    summary = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    error_details = models.JSONField(default=list, blank=True)

    started_at = models.DateTimeField(auto_now_add=True)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [
            models.Index(
                fields=["status", "started_at"],
                name="exchange_session_status_idx",
            )
        ]

    def __str__(self) -> str:
        return f"Session #{self.pk} - {self.display_name} ({self.status})"

    @property
    def display_name(self) -> str:
        """A friendly title, falling back to the workbook's file stem."""
        if self.name.strip():
            return self.name.strip()
        stem = Path(self.file_name or "session").stem
        return stem.replace("_", " ").replace("-", " ").strip().title() or "Session"

    @property
    def duration_label(self) -> str:
        seconds = max(0, int(round(self.duration_seconds)))
        if seconds >= 3600:
            return f"{seconds // 3600}h {(seconds % 3600) // 60}m"
        if seconds >= 60:
            return f"{seconds // 60}m {seconds % 60}s"
        return f"{seconds}s"

    @property
    def is_ready(self) -> bool:
        return self.status == self.STATUS_READY

    @property
    def is_processing(self) -> bool:
        return self.status == self.STATUS_PROCESSING

    @property
    def is_failed(self) -> bool:
        return self.status == self.STATUS_FAILED


class Order(models.Model):
    """An order as it was submitted, plus its final fill state.

    ``sequence`` is the order's 1-based position in the replay timeline.
    Trades refer to orders by sequence in the timeline, so this field is the
    bridge between the compact JSON file and the relational history.
    """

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

    session = models.ForeignKey(
        Session,
        on_delete=models.CASCADE,
        related_name="orders",
        null=True,
        blank=True,
    )
    sequence = models.PositiveIntegerField(default=0)
    customer_code = models.CharField(max_length=255, db_index=True)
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
        ordering = ["session", "sequence"]
        indexes = [
            models.Index(
                fields=["session", "status"],
                name="exchange_order_sess_status_idx",
            ),
            models.Index(
                fields=["session", "sequence"],
                name="exchange_order_session_seq_idx",
            ),
            models.Index(
                fields=["resource", "side", "status"],
                name="exchange_order_book_idx",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.customer_code} - {self.resource.name} - "
            f"{self.side} {self.quantity} @ {self.price}"
        )


class Trade(models.Model):
    """A completed match between one buy order and one sell order."""

    session = models.ForeignKey(
        Session,
        on_delete=models.CASCADE,
        related_name="trades",
        null=True,
        blank=True,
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
        ordering = ["id"]
        indexes = [
            models.Index(fields=["session"], name="exchange_trade_session_idx"),
            models.Index(fields=["resource"], name="exchange_trade_resource_idx"),
        ]

    def __str__(self) -> str:
        return f"Trade #{self.pk} - {self.transaction_reference}"


class TelemetrySample(models.Model):
    """One processing snapshot per second, used by the session report.

    These samples describe the *server* while it builds the session, not the
    simulated market.  They let the report show RSS, CPU, matching latency, and
    heap operations without keeping the whole process history in memory.
    """

    session = models.ForeignKey(
        Session, on_delete=models.CASCADE, related_name="samples"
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
        indexes = [
            models.Index(
                fields=["session", "sampled_at"],
                name="exchange_sample_session_idx",
            )
        ]

    def __str__(self) -> str:
        return f"Sample #{self.pk} - session {self.session_id} - {self.sampled_at:%H:%M:%S}"
