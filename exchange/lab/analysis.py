"""Fast in-memory batch analysis for sessions.

This module deliberately avoids Django and the database. It runs the same
``ExchangeEngine`` that powers the rest of the project, so a 200,000-row
session is matched by the same per-resource heaps as a 100-row toy file.  An
optional ``event_cb`` lets the session builder record a compact replay line
without doing a second pass over the orders.
"""

from __future__ import annotations

import time
from collections import defaultdict

from library.engine import BUY, SELL, ExchangeEngine, Order as EngineOrder

from .generator import LabCancelled, LabOrder
from .timing import wall_clock_ms


def _percentiles(values: list[float]) -> dict:
    if not values:
        return {"avg": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0}
    ordered = sorted(values)
    length = len(ordered)

    def pick(fraction: float) -> float:
        index = min(length - 1, max(0, int(round((length - 1) * fraction))))
        return ordered[index]

    return {
        "avg": sum(ordered) / length,
        "p50": pick(0.50),
        "p95": pick(0.95),
        "p99": pick(0.99),
        "max": ordered[-1],
    }


def _latency_histogram(values: list[float], bins: int = 20) -> dict:
    if not values:
        return {"labels": [], "counts": [], "min": 0, "max": 0}
    low = min(values)
    high = max(values)
    if high <= low:
        high = low + 0.001
    width = (high - low) / bins
    counts = [0] * bins
    for value in values:
        index = min(bins - 1, max(0, int((value - low) / width)))
        counts[index] += 1
    labels = [
        f"{low + index * width:.2f}–{low + (index + 1) * width:.2f}"
        for index in range(bins)
    ]
    return {
        "labels": labels,
        "counts": counts,
        "min": round(low, 4),
        "max": round(high, 4),
        "bin_ms": round(width, 4),
    }


def _bucket_template() -> dict:
    return {
        "open": None,
        "high": None,
        "low": None,
        "close": None,
        "volume": 0,
        "buy": 0,
        "sell": 0,
        "levels": defaultdict(int),
    }


def _update_bucket(bucket: dict, price: float, quantity: int, side: str, at_ms: int) -> None:
    bucket["volume"] += quantity
    bucket["buy" if side == BUY else "sell"] += quantity
    if bucket["open"] is None:
        bucket["open"] = price
        bucket["high"] = price
        bucket["low"] = price
    else:
        bucket["high"] = max(bucket["high"], price)
        bucket["low"] = min(bucket["low"], price)
    bucket["close"] = price
    bucket["levels"][price] += quantity
    bucket["last_at_ms"] = at_ms


def analyze_orders(
    orders: list[LabOrder],
    meta: dict,
    *,
    bucket_count: int = 120,
    price_bins: int = 28,
    progress_cb=None,
    cancel_event=None,
    event_cb=None,
) -> dict:
    if not orders:
        raise ValueError("No orders to analyse.")

    started = time.perf_counter()
    orders.sort(key=lambda item: (item.timestamp, item.row_number))
    start_ms = orders[0].timestamp_ms
    end_ms = orders[-1].timestamp_ms
    duration_ms = max(1, end_ms - start_ms)
    bucket_ms = max(250, duration_ms / max(1, bucket_count))
    max_bucket = max(0, int(duration_ms // bucket_ms))

    engine = ExchangeEngine()
    latency_values: list[float] = []
    trades: list[dict] = []
    filled_order_ids: set[int] = set()
    filled_by_resource: dict[str, set[int]] = defaultdict(set)
    heap_ops = 0
    iterations = 0

    order_counts: dict[str, int] = defaultdict(int)
    order_quantities: dict[str, int] = defaultdict(int)
    buy_orders = 0
    sell_orders = 0
    total_quantity = 0

    buckets: dict[str, dict[int, dict]] = defaultdict(dict)
    resource_stats: dict[str, dict] = defaultdict(
        lambda: {
            "orders": 0,
            "filled_orders": 0,
            "quantity": 0,
            "trades": 0,
            "volume": 0,
            "amount": 0.0,
            "last_price": None,
        }
    )

    total = len(orders)
    step = max(1, total // 100)

    for index, order in enumerate(orders, start=1):
        if cancel_event is not None and cancel_event.is_set():
            raise LabCancelled()

        resource = order.resource
        order_counts[resource] += 1
        order_quantities[resource] += order.quantity
        total_quantity += order.quantity
        if order.side == BUY:
            buy_orders += 1
        else:
            sell_orders += 1

        engine_order = EngineOrder(
            order_id=index,
            customer_code=order.customer_code,
            resource=resource,
            side=order.side,
            quantity=order.quantity,
            price=order.price,
            timestamp=order.timestamp,
        )
        match_started = time.perf_counter()
        result = engine.submit(engine_order, build_snapshot=False)
        latency_values.append((time.perf_counter() - match_started) * 1000)
        heap_ops += result.stats.pushes + result.stats.pops
        iterations += result.stats.iterations

        if result.fills:
            filled_order_ids.add(index)
            filled_by_resource[resource].add(index)

        for fill in result.fills:
            filled_order_ids.add(fill.buy_order_id)
            filled_order_ids.add(fill.sell_order_id)
            filled_by_resource[resource].add(fill.buy_order_id)
            filled_by_resource[resource].add(fill.sell_order_id)
            trade = {
                "trade_id": len(trades) + 1,
                "simulated_at": fill.executed_at.isoformat(timespec="milliseconds"),
                "resource": resource,
                "buy_order_id": fill.buy_order_id,
                "buy_customer": fill.buy_customer,
                "sell_order_id": fill.sell_order_id,
                "sell_customer": fill.sell_customer,
                "quantity": fill.quantity,
                "price": round(fill.price, 2),
                "amount": round(fill.price * fill.quantity, 2),
                "reference": f"LAB-{len(trades) + 1:08d}",
                "status": "COMPLETED",
            }
            trades.append(trade)
            stats = resource_stats[resource]
            stats["trades"] += 1
            stats["volume"] += fill.quantity
            stats["amount"] += trade["amount"]
            stats["last_price"] = fill.price

            executed_ms = wall_clock_ms(fill.executed_at)
            bucket_index = min(
                max_bucket, max(0, int((executed_ms - start_ms) // bucket_ms))
            )
            bucket = buckets[resource].setdefault(bucket_index, _bucket_template())
            _update_bucket(
                bucket,
                fill.price,
                fill.quantity,
                order.side,
                executed_ms,
            )

        # A replay consumer can record exactly what happened to this order:
        # its fills, its final remaining quantity, and the heap statistics.
        # The session builder uses this to write one compact timeline line.
        if event_cb is not None:
            event_cb(index, order, result)

        if index % step == 0 or index == total:
            if progress_cb:
                progress_cb(
                    index / total,
                    {"orders": index, "trades": len(trades), "resource": resource},
                )

    matching_seconds = time.perf_counter() - started
    latency = _percentiles(latency_values)
    volume = sum(trade["quantity"] for trade in trades)
    amount = sum(trade["amount"] for trade in trades)

    books = engine.summary()
    for resource, counts in books.items():
        stats = resource_stats[resource]
        stats.setdefault("book_orders", counts["bids"] + counts["asks"])
    for resource in order_counts:
        stats = resource_stats[resource]
        stats.setdefault("book_orders", 0)
        stats["orders"] = order_counts[resource]
        stats["quantity"] = order_quantities[resource]
        stats["filled_orders"] = len(filled_by_resource.get(resource, set()))

    market = {}
    for resource, resource_buckets in buckets.items():
        if not resource_buckets:
            market[resource] = {
                "bucket_ms": bucket_ms,
                "start_ms": start_ms,
                "price_min": 0,
                "price_max": 0,
                "price_bins": price_bins,
                "buckets": [],
            }
            continue

        prices = [
            price
            for bucket in resource_buckets.values()
            for price in bucket["levels"].keys()
        ]
        if not prices:
            continue
        price_min = min(prices)
        price_max = max(prices)
        if price_max <= price_min:
            price_max = price_min + 0.01
        step_price = (price_max - price_min) / max(1, price_bins)

        serialised_buckets = []
        for bucket_index in range(0, max_bucket + 1):
            bucket = resource_buckets.get(bucket_index)
            heat = [0] * price_bins
            if bucket:
                for price, quantity in bucket["levels"].items():
                    bin_index = min(
                        price_bins - 1,
                        max(0, int((price - price_min) / step_price)),
                    )
                    heat[bin_index] += quantity
            serialised_buckets.append(
                {
                    "i": bucket_index,
                    "t_s": round(bucket_index * bucket_ms / 1000, 3),
                    "open": bucket["open"] if bucket else None,
                    "high": bucket["high"] if bucket else None,
                    "low": bucket["low"] if bucket else None,
                    "close": bucket["close"] if bucket else None,
                    "volume": bucket["volume"] if bucket else 0,
                    "buy": bucket["buy"] if bucket else 0,
                    "sell": bucket["sell"] if bucket else 0,
                    "heat": heat,
                }
            )

        market[resource] = {
            "bucket_ms": bucket_ms,
            "start_ms": start_ms,
            "price_min": round(price_min, 4),
            "price_max": round(price_max, 4),
            "price_bins": price_bins,
            "buckets": serialised_buckets,
        }

    resource_rows = []
    for resource in sorted(resource_stats):
        stats = resource_stats[resource]
        resource_rows.append(
            {
                "name": resource,
                "orders": stats["orders"],
                "filled_orders": stats["filled_orders"],
                "quantity": stats["quantity"],
                "executed": stats["volume"] * 2,
                "trades": stats["trades"],
                "volume": stats["volume"],
                "amount": round(stats["amount"], 2),
                "last_price": stats["last_price"],
                "book_orders": stats.get("book_orders", 0),
            }
        )

    trade_sample = trades[-100:]
    largest = sorted(trades, key=lambda item: item["amount"], reverse=True)[:20]
    seen = {trade["trade_id"] for trade in trade_sample}
    for trade in largest:
        if trade["trade_id"] not in seen:
            trade_sample.append(trade)
            seen.add(trade["trade_id"])

    summary = {
        "orders": total,
        "trades": len(trades),
        "volume": volume,
        "trade_amount": round(amount, 2),
        "avg_trade_price": round(amount / volume, 4) if volume else 0,
        "avg_trade_size": round(volume / len(trades), 2) if trades else 0,
        "buy_orders": buy_orders,
        "sell_orders": sell_orders,
        "filled_orders": len(filled_order_ids),
        "resting_orders": engine.book_orders,
        "fill_rate": round(len(filled_order_ids) / total * 100, 2) if total else 0,
        "quantity_fill_rate": (
            round(volume * 2 / total_quantity * 100, 2) if total_quantity else 0
        ),
        "duration_seconds": round(duration_ms / 1000, 3),
        "matching_seconds": round(matching_seconds, 3),
        "orders_per_second": round(total / matching_seconds, 2)
        if matching_seconds
        else 0,
        "trades_per_second": round(len(trades) / matching_seconds, 2)
        if matching_seconds
        else 0,
    }

    return {
        "summary": summary,
        "matching": {
            "match_ms_avg": round(latency["avg"], 4),
            "match_ms_p50": round(latency["p50"], 4),
            "match_ms_p95": round(latency["p95"], 4),
            "match_ms_p99": round(latency["p99"], 4),
            "match_ms_max": round(latency["max"], 4),
            "heap_ops": heap_ops,
            "iterations": iterations,
            "book_orders": engine.book_orders,
        },
        "resources": resource_rows,
        "market": market,
        "latency_histogram": _latency_histogram(latency_values),
        "trade_sample": trade_sample,
        "trades": trades,
        "events": meta.get("events", []),
        "params": meta.get("params", {}),
        "source": {
            "file_name": meta.get("file_name") or meta.get("params", {}).get("preset", "generated"),
            "resources": meta.get("resources", []),
        },
    }
