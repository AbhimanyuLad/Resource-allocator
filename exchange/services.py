"""Glue between the pure matching engine, the database, and the dashboard."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from library.engine import BUY, SELL, ExchangeEngine, Order as EngineOrder
from .models import Order, Resource, Run, TelemetrySample, Trade
from .telemetry import Metrics, ProcessTelemetry

logger = logging.getLogger(__name__)

TWO_PLACES = Decimal("0.01")


class ExchangeService:
    """Owns the in-memory books for the active simulation run.

    The service is intentionally a process-wide singleton: the demo runs on a
    single Daphne process and one active simulation at a time. The lock keeps
    the sync engine safe when Channels executes it in a worker thread.
    """

    _instance: "ExchangeService | None" = None
    _instance_lock = threading.Lock()

    @classmethod
    def get(cls) -> "ExchangeService":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def __init__(self) -> None:
        self.engine = ExchangeEngine()
        self.metrics = Metrics()
        self.process_telemetry = ProcessTelemetry()
        self.lock = threading.RLock()
        self.active_run: Run | None = None
        self._last_sample_monotonic = 0.0

    # ------------------------------------------------------------------
    # Run lifecycle
    # ------------------------------------------------------------------
    def start_run(self, file_name: str = "", total_rows: int = 0) -> dict:
        try:
            total_rows = int(total_rows or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError("total_rows must be an integer") from exc
        if total_rows < 0:
            raise ValueError("total_rows cannot be negative")

        with self.lock:
            self._close_active_run(Run.STATUS_RESET)
            self.engine.reset()
            self.metrics.reset()
            self._last_sample_monotonic = 0.0
            self.active_run = Run.objects.create(
                file_name=(file_name or "orders.xlsx").strip()[:255],
                total_rows=total_rows,
                status=Run.STATUS_RUNNING,
            )
            return {"type": "run_started", "run": self._run_dict(self.active_run)}

    def finish_run(self) -> dict:
        with self.lock:
            run = self.active_run
            if run is not None and run.status == Run.STATUS_RUNNING:
                run.status = Run.STATUS_COMPLETED
                run.finished_at = timezone.now()
                run.save(update_fields=["status", "finished_at"])
                self._capture_sample(run, force=True)
            return {
                "type": "run_finished",
                "run": self._run_dict(run) if run is not None else None,
            }

    def reset(self) -> dict:
        with self.lock:
            self._close_active_run(Run.STATUS_RESET)
            self.engine.reset()
            self.metrics.reset()
            return {"type": "reset", "ok": True}

    def _close_active_run(self, status: str) -> None:
        run = self.active_run
        if run is not None and run.status == Run.STATUS_RUNNING:
            run.status = status
            run.finished_at = timezone.now()
            run.save(update_fields=["status", "finished_at"])
        self.active_run = None

    # ------------------------------------------------------------------
    # Order processing
    # ------------------------------------------------------------------
    def submit_order(self, payload: dict) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("Order payload must be an object")

        row_number = self._row_number(payload.get("row"))
        raw_order = payload.get("order", payload)
        if not isinstance(raw_order, dict):
            raise ValueError("order must be an object")

        customer_code = str(raw_order.get("customer_code", "")).strip()
        resource_name = str(raw_order.get("resource", "")).strip()
        side = str(raw_order.get("side", "")).strip().upper()
        quantity = self._positive_int(raw_order.get("quantity"), "quantity")
        price = self._positive_price(raw_order.get("price"))
        simulated_at = self._parse_time(raw_order.get("timestamp"))

        if not customer_code:
            raise ValueError("customer_code is required")
        if not resource_name:
            raise ValueError("resource is required")
        if side not in (BUY, SELL):
            raise ValueError("side must be BUY or SELL")

        with self.lock:
            run = self.active_run
            if run is None or run.status != Run.STATUS_RUNNING:
                raise ValueError(
                    "No active run. Press Run to start a simulation first."
                )

            try:
                with transaction.atomic():
                    resource, _ = Resource.objects.get_or_create(name=resource_name)
                    order_row = Order.objects.create(
                        run=run,
                        customer_code=customer_code,
                        resource=resource,
                        side=side,
                        quantity=quantity,
                        remaining_quantity=quantity,
                        price=self._decimal(price),
                        status=Order.STATUS_PENDING,
                        simulated_at=simulated_at,
                    )

                    engine_order = EngineOrder(
                        order_id=order_row.pk,
                        customer_code=customer_code,
                        resource=resource_name,
                        side=side,
                        quantity=quantity,
                        price=price,
                        timestamp=simulated_at,
                    )
                    result = self.engine.submit(engine_order)

                    touched: dict[int, int] = {}
                    for fill in result.fills:
                        touched[fill.buy_order_id] = (
                            touched.get(fill.buy_order_id, 0) + fill.quantity
                        )
                        touched[fill.sell_order_id] = (
                            touched.get(fill.sell_order_id, 0) + fill.quantity
                        )

                    for order_id, filled in touched.items():
                        row = Order.objects.select_for_update().get(pk=order_id)
                        row.executed_quantity += filled
                        row.remaining_quantity = max(
                            row.quantity - row.executed_quantity, 0
                        )
                        if row.remaining_quantity == 0:
                            row.status = Order.STATUS_FILLED
                        elif row.executed_quantity > 0:
                            row.status = Order.STATUS_PARTIALLY_FILLED
                        row.save(
                            update_fields=[
                                "executed_quantity",
                                "remaining_quantity",
                                "status",
                                "updated_at",
                            ]
                        )

                    trades = [
                        self._create_trade(run, resource, fill, simulated_at)
                        for fill in result.fills
                    ]

                    order_row.refresh_from_db()
                    run.processed_rows += 1
                    run.save(update_fields=["processed_rows"])
                    self.metrics.record(result)

            except Exception:
                logger.exception("Order processing failed; clearing in-memory books")
                self.engine.reset()
                self.metrics.reset()
                run.status = Run.STATUS_FAILED
                run.finished_at = timezone.now()
                run.save(update_fields=["status", "finished_at"])
                self.active_run = None
                raise

            return {
                "type": "ack",
                "row": row_number,
                "order": self._order_dict(order_row),
                "trades": [self._trade_dict(trade) for trade in trades],
                "book": self._book_dict(result.snapshot),
                "heap": self._heap_dict(resource_name),
                "metrics": {
                    **result.stats.to_dict(),
                    "cumulative": self.metrics.to_dict(),
                    "book_orders": self.engine.book_orders,
                },
                "run": self._run_dict(run),
            }

    def _create_trade(
        self, run: Run, resource: Resource, fill, simulated_at: datetime
    ) -> Trade:
        return Trade.objects.create(
            run=run,
            resource=resource,
            buy_order_id=fill.buy_order_id,
            sell_order_id=fill.sell_order_id,
            quantity=fill.quantity,
            trade_price=self._decimal(fill.price),
            simulated_at=simulated_at,
            transaction_reference=str(uuid.uuid4()),
            transaction_status="COMPLETED",
            transaction_amount=self._decimal(
                Decimal(str(fill.price)) * Decimal(fill.quantity)
            ),
        )

    # ------------------------------------------------------------------
    # Snapshots and telemetry
    # ------------------------------------------------------------------
    def book_snapshot(self, resource: str) -> dict:
        resource = str(resource or "").strip()
        if not resource:
            raise ValueError("resource is required")
        with self.lock:
            snapshot = self.engine.snapshot(
                resource, getattr(settings, "EXCHANGE_BOOK_DEPTH", 12)
            )
            return {
                "type": "book",
                "book": self._book_dict(snapshot),
                "heap": self._heap_dict(resource),
            }

    def telemetry(self) -> dict:
        with self.lock:
            payload = self.process_telemetry.snapshot()
            payload.update(self.metrics.to_dict())
            payload["book_orders"] = self.engine.book_orders
            payload["books"] = self.engine.summary()
            payload["run"] = (
                self._run_dict(self.active_run) if self.active_run else None
            )
            if self.active_run is not None and self.active_run.status == Run.STATUS_RUNNING:
                self._capture_sample(self.active_run, payload=payload)
            return {"type": "telemetry", **payload}

    def _capture_sample(
        self, run: Run, *, force: bool = False, payload: dict | None = None
    ) -> None:
        """Persist a lightweight process/matching sample for the report."""
        now = time.monotonic()
        interval = max(1, getattr(settings, "EXCHANGE_TELEMETRY_SAMPLE_SECONDS", 1))
        if not force and now - self._last_sample_monotonic < interval:
            return

        data = dict(payload or {})
        if not data:
            data = self.process_telemetry.snapshot()
            data.update(self.metrics.to_dict())
            data["book_orders"] = self.engine.book_orders

        TelemetrySample.objects.create(
            run=run,
            rss_mb=data.get("rss_mb") or 0,
            py_current_mb=data.get("py_current_mb"),
            py_peak_mb=data.get("py_peak_mb"),
            cpu_percent=data.get("cpu_percent") or 0,
            cpu_user_s=data.get("cpu_user_s") or 0,
            cpu_system_s=data.get("cpu_system_s") or 0,
            threads=int(data.get("threads") or 0),
            orders=int(data.get("orders") or 0),
            trades=int(data.get("trades") or 0),
            volume=int(data.get("volume") or 0),
            match_ms_avg=data.get("match_ms_avg") or 0,
            match_ms_p50=data.get("match_ms_p50") or 0,
            match_ms_p95=data.get("match_ms_p95") or 0,
            match_ms_p99=data.get("match_ms_p99") or 0,
            match_ms_max=data.get("match_ms_max") or 0,
            heap_ops=int(data.get("heap_ops") or 0),
            book_orders=int(data.get("book_orders") or 0),
        )
        self._last_sample_monotonic = now

    # ------------------------------------------------------------------
    # Serialisation helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _decimal(value) -> Decimal:
        return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    @staticmethod
    def _row_number(value) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _positive_int(value, name: str) -> int:
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a positive integer")
        try:
            number = int(value)
            if float(value) != number:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} must be a positive integer") from exc
        if number <= 0:
            raise ValueError(f"{name} must be a positive integer")
        return number

    @classmethod
    def _positive_price(cls, value) -> float:
        try:
            price = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("price must be a positive number") from exc
        if price <= 0:
            raise ValueError("price must be greater than zero")
        price = float(cls._decimal(price))
        if price <= 0:
            raise ValueError("price must be greater than zero")
        return price

    @staticmethod
    def _parse_time(value) -> datetime:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            # The browser sends milliseconds since the Unix epoch.
            return datetime.fromtimestamp(
                float(value) / 1000.0, tz=dt_timezone.utc
            )
        if isinstance(value, str) and value.strip():
            text = value.strip()
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            try:
                parsed = datetime.fromisoformat(text)
            except ValueError as exc:
                raise ValueError(
                    "timestamp must be an ISO-8601 datetime"
                ) from exc
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt_timezone.utc)
            return parsed.astimezone(dt_timezone.utc)
        raise ValueError("timestamp is required")

    @staticmethod
    def _run_dict(run: Run | None) -> dict | None:
        if run is None:
            return None
        return {
            "id": run.pk,
            "file_name": run.file_name,
            "total_rows": run.total_rows,
            "processed_rows": run.processed_rows,
            "status": run.status,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": (
                run.finished_at.isoformat() if run.finished_at else None
            ),
        }

    @staticmethod
    def _order_dict(order: Order) -> dict:
        return {
            "id": order.pk,
            "run_id": order.run_id,
            "customer_code": order.customer_code,
            "resource": order.resource.name,
            "side": order.side,
            "quantity": order.quantity,
            "executed_quantity": order.executed_quantity,
            "remaining_quantity": order.remaining_quantity,
            "price": float(order.price),
            "status": order.status,
            "simulated_at": (
                order.simulated_at.isoformat() if order.simulated_at else None
            ),
        }

    @staticmethod
    def _trade_dict(trade: Trade) -> dict:
        return {
            "id": trade.pk,
            "buy_order_id": trade.buy_order_id,
            "sell_order_id": trade.sell_order_id,
            "quantity": trade.quantity,
            "price": float(trade.trade_price),
            "amount": float(trade.transaction_amount),
            "reference": trade.transaction_reference,
            "simulated_at": (
                trade.simulated_at.isoformat() if trade.simulated_at else None
            ),
        }

    @staticmethod
    def _book_dict(snapshot) -> dict:
        return {
            "resource": snapshot.resource,
            "bids": [
                {
                    "price": level.price,
                    "quantity": level.quantity,
                    "orders": level.orders,
                }
                for level in snapshot.bids
            ],
            "asks": [
                {
                    "price": level.price,
                    "quantity": level.quantity,
                    "orders": level.orders,
                }
                for level in snapshot.asks
            ],
            "best_bid": snapshot.best_bid,
            "best_ask": snapshot.best_ask,
            "spread": snapshot.spread,
            "last_trade": snapshot.last_trade,
            "book_orders": snapshot.book_orders,
        }

    def _heap_dict(self, resource: str) -> dict:
        limit = getattr(settings, "EXCHANGE_HEAP_VIEW_LIMIT", 15)
        return {
            "resource": resource,
            "limit": limit,
            "bids": [
                self._heap_node_dict(order)
                for order in self.engine.heap_view(resource, BUY, limit)
            ],
            "asks": [
                self._heap_node_dict(order)
                for order in self.engine.heap_view(resource, SELL, limit)
            ],
        }

    @staticmethod
    def _heap_node_dict(order) -> dict:
        return {
            "order_id": order.order_id,
            "customer_code": order.customer_code,
            "price": order.price,
            "remaining": order.remaining,
            "side": order.side,
        }
