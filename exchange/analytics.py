"""Aggregate a live run into the report payload used by the dashboard."""

from __future__ import annotations

from django.db.models import Avg, Count, Max, Min, Q, Sum
from django.urls import reverse
from django.utils import timezone

from .models import Order, Run, Trade
from .services import ExchangeService


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * fraction))))
    return ordered[index]


def _sample_dict(sample) -> dict:
    return {
        "t": sample.sampled_at.isoformat(),
        "rss_mb": sample.rss_mb,
        "py_current_mb": sample.py_current_mb,
        "py_peak_mb": sample.py_peak_mb,
        "cpu_percent": sample.cpu_percent,
        "cpu_user_s": sample.cpu_user_s,
        "cpu_system_s": sample.cpu_system_s,
        "threads": sample.threads,
        "orders": sample.orders,
        "trades": sample.trades,
        "volume": sample.volume,
        "match_ms_avg": sample.match_ms_avg,
        "match_ms_p95": sample.match_ms_p95,
        "match_ms_max": sample.match_ms_max,
        "heap_ops": sample.heap_ops,
        "book_orders": sample.book_orders,
    }


def build_run_report(run_id: int) -> dict:
    run = Run.objects.get(pk=run_id)
    orders = Order.objects.filter(run=run)
    trades = Trade.objects.filter(run=run)

    order_totals = orders.aggregate(
        total=Count("id"),
        buy=Count("id", filter=Q(side=Order.SIDE_BUY)),
        sell=Count("id", filter=Q(side=Order.SIDE_SELL)),
        quantity=Sum("quantity"),
        executed=Sum("executed_quantity"),
        first_sim=Min("simulated_at"),
        last_sim=Max("simulated_at"),
    )
    trade_totals = trades.aggregate(
        count=Count("id"),
        volume=Sum("quantity"),
        amount=Sum("transaction_amount"),
        avg_price=Avg("trade_price"),
    )
    filled_orders = orders.filter(executed_quantity__gt=0).count()
    resting_orders = orders.filter(
        status__in=[Order.STATUS_PENDING, Order.STATUS_PARTIALLY_FILLED]
    ).count()

    order_by_resource = {
        row["resource__name"]: row
        for row in orders.values("resource__name").annotate(
            orders=Count("id"),
            filled=Count("id", filter=Q(executed_quantity__gt=0)),
            quantity=Sum("quantity"),
            executed=Sum("executed_quantity"),
        )
    }
    trade_by_resource = {
        row["resource__name"]: row
        for row in trades.values("resource__name").annotate(
            trades=Count("id"),
            volume=Sum("quantity"),
            amount=Sum("transaction_amount"),
        )
    }
    resources = []
    for name in sorted(set(order_by_resource) | set(trade_by_resource)):
        o = order_by_resource.get(name, {})
        t = trade_by_resource.get(name, {})
        resources.append(
            {
                "name": name,
                "orders": o.get("orders", 0),
                "filled_orders": o.get("filled", 0),
                "quantity": o.get("quantity", 0),
                "executed": o.get("executed", 0),
                "trades": t.get("trades", 0),
                "volume": t.get("volume", 0) or 0,
                "amount": float(t.get("amount") or 0),
                "book_orders": orders.filter(
                    resource__name=name,
                    status__in=[
                        Order.STATUS_PENDING,
                        Order.STATUS_PARTIALLY_FILLED,
                    ],
                ).count(),
            }
        )

    samples = list(run.samples.order_by("sampled_at"))
    last = samples[-1] if samples else None
    series = [_sample_dict(sample) for sample in samples]

    started = run.started_at
    finished = run.finished_at or timezone.now()
    wall_time = max((finished - started).total_seconds(), 0.001) if started else 0.0

    total_orders = order_totals["total"] or 0
    total_quantity = order_totals["quantity"] or 0
    executed_quantity = order_totals["executed"] or 0
    trade_count = trade_totals["count"] or 0
    trade_volume = trade_totals["volume"] or 0

    duration = 0.0
    if order_totals["first_sim"] and order_totals["last_sim"]:
        duration = max(
            (
                order_totals["last_sim"] - order_totals["first_sim"]
            ).total_seconds(),
            0.0,
        )

    process_lifetime = ExchangeService.get().process_telemetry.snapshot()

    peak_rss = max((sample.rss_mb for sample in samples), default=0)
    peak_py = max(
        (sample.py_peak_mb or 0 for sample in samples),
        default=0,
    )
    cpu_values = [sample.cpu_percent for sample in samples]

    return {
        "mode": "live",
        "title": f"Run #{run.pk} · {run.file_name or 'orders.xlsx'}",
        "run": {
            "id": run.pk,
            "file_name": run.file_name,
            "status": run.status,
            "total_rows": run.total_rows,
            "processed_rows": run.processed_rows,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        },
        "summary": {
            "orders": total_orders,
            "trades": trade_count,
            "volume": trade_volume,
            "trade_amount": float(trade_totals["amount"] or 0),
            "avg_trade_price": float(trade_totals["avg_price"] or 0),
            "buy_orders": order_totals["buy"] or 0,
            "sell_orders": order_totals["sell"] or 0,
            "filled_orders": filled_orders,
            "resting_orders": resting_orders,
            "fill_rate": round(filled_orders / total_orders * 100, 2) if total_orders else 0,
            "quantity_fill_rate": (
                round(executed_quantity / total_quantity * 100, 2)
                if total_quantity
                else 0
            ),
            "duration_seconds": round(duration, 3),
            "wall_time_seconds": round(wall_time, 3),
            "orders_per_second": (
                round(total_orders / wall_time, 2) if wall_time else 0
            ),
            "trades_per_second": (
                round(trade_count / wall_time, 2) if wall_time else 0
            ),
        },
        "matching": {
            "match_ms_avg": last.match_ms_avg if last else 0,
            "match_ms_p50": last.match_ms_p50 if last else 0,
            "match_ms_p95": last.match_ms_p95 if last else 0,
            "match_ms_p99": last.match_ms_p99 if last else 0,
            "match_ms_max": last.match_ms_max if last else 0,
            "heap_ops": last.heap_ops if last else 0,
            "book_orders": last.book_orders if last else resting_orders,
        },
        "process": {
            "rss_mb": last.rss_mb if last else 0,
            "peak_rss_mb": round(max(peak_rss, process_lifetime["rss_mb"]), 2),
            "py_current_mb": last.py_current_mb if last else None,
            "py_peak_mb": round(
                max(peak_py, process_lifetime.get("py_peak_mb") or 0), 2
            ),
            "cpu_percent": round(sum(cpu_values) / len(cpu_values), 2)
            if cpu_values
            else 0,
            "cpu_user_s": last.cpu_user_s if last else 0,
            "cpu_system_s": last.cpu_system_s if last else 0,
            "threads": last.threads if last else process_lifetime["threads"],
            "uptime_s": process_lifetime["uptime_s"],
            "samples": len(samples),
            "process_lifetime": process_lifetime,
        },
        "resources": resources,
        "series": series,
        "downloads": {
            "trades": reverse("run_trades_export", args=[run.pk]),
            "report": reverse("run_report_export", args=[run.pk]),
        },
    }
