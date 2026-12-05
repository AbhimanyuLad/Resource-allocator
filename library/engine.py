"""Pure-Python price-time matching engine for Resource Exchange.

Data structures
---------------
Every resource owns an :class:`OrderBook`. A book keeps two binary heaps
using Python's :mod:`heapq` (a min-heap):

* **asks** (sells): ``(price, timestamp, sequence, order)`` -- lowest ask wins.
* **bids** (buys):  ``(-price, timestamp, sequence, order)`` -- highest bid wins.

Equal prices are resolved by timestamp, then by arrival sequence. The
sequence is unique, so heap comparisons never fall through to the order
objects themselves.

Complexity: peeking at the best price is O(1), pushing/popping is O(log n),
and matching ``k`` resting orders is O(k log n). The staging queue in the
browser is also a min-heap, keyed by timestamp.
"""

from __future__ import annotations

import heapq
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

Side = Literal["BUY", "SELL"]
BUY: Side = "BUY"
SELL: Side = "SELL"

STATUS_PENDING = "PENDING"
STATUS_PARTIALLY_FILLED = "PARTIALLY_FILLED"
STATUS_FILLED = "FILLED"
STATUS_CANCELLED = "CANCELLED"
STATUS_REJECTED = "REJECTED"

def money(value: float) -> float:
    """Round a price to two decimal places, half-up.

    The tiny epsilon corrects values such as 100.005 that are represented
    slightly below the exact half in binary floating point.
    """
    return round(float(value) + 1e-9, 2)


@dataclass
class Order:
    """A single buy or sell order on one resource's book."""

    order_id: int
    customer_code: str
    resource: str
    side: Side
    quantity: int
    price: float
    timestamp: datetime
    sequence: int = 0
    remaining: int = field(init=False)

    def __post_init__(self) -> None:
        self.customer_code = str(self.customer_code).strip()
        self.resource = str(self.resource).strip()

        if not self.customer_code:
            raise ValueError("customer_code is required")
        if not self.resource:
            raise ValueError("resource is required")
        if self.side not in (BUY, SELL):
            raise ValueError("side must be BUY or SELL")
        if isinstance(self.quantity, bool):
            raise ValueError("quantity must be a positive integer")
        try:
            quantity = int(self.quantity)
            if float(self.quantity) != quantity:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ValueError("quantity must be a positive integer") from exc
        if quantity <= 0:
            raise ValueError("quantity must be a positive integer")
        self.quantity = quantity
        if float(self.price) <= 0:
            raise ValueError("price must be greater than zero")
        self.price = money(float(self.price))
        if self.price <= 0:
            raise ValueError("price must be greater than zero")
        if not isinstance(self.timestamp, datetime):
            raise ValueError("timestamp must be a datetime")
        self.remaining = self.quantity

    @property
    def heap_key(self) -> tuple[float, datetime, int, int]:
        price_key = -self.price if self.side == BUY else self.price
        return (price_key, self.timestamp, self.sequence, self.order_id)

    @property
    def is_buy(self) -> bool:
        return self.side == BUY


@dataclass(frozen=True)
class Fill:
    buy_order_id: int
    sell_order_id: int
    quantity: int
    price: float
    executed_at: datetime
    buy_customer: str = ""
    sell_customer: str = ""


@dataclass(frozen=True)
class BookLevel:
    price: float
    quantity: int
    orders: int


@dataclass(frozen=True)
class BookSnapshot:
    resource: str
    bids: list[BookLevel]
    asks: list[BookLevel]
    best_bid: float | None
    best_ask: float | None
    spread: float | None
    last_trade: float | None
    book_orders: int


@dataclass
class MatchStats:
    iterations: int = 0
    pushes: int = 0
    pops: int = 0
    book_orders: int = 0
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict:
        return {
            "iterations": self.iterations,
            "pushes": self.pushes,
            "pops": self.pops,
            "book_orders": self.book_orders,
            "elapsed_ms": round(self.elapsed_ms, 4),
        }


@dataclass
class MatchResult:
    order: Order
    status: str
    fills: list[Fill]
    snapshot: BookSnapshot | None
    stats: MatchStats


class OrderBook:
    """The buy and sell heaps for a single resource."""

    def __init__(self, resource: str) -> None:
        self.resource = resource
        self.bids: list[tuple[tuple, Order]] = []
        self.asks: list[tuple[tuple, Order]] = []
        self.last_trade_price: float | None = None

    @property
    def size(self) -> int:
        return len(self.bids) + len(self.asks)

    def heap_for(self, side: Side) -> list[tuple[tuple, Order]]:
        return self.bids if side == BUY else self.asks

    @staticmethod
    def entry(order: Order) -> tuple[tuple, Order]:
        return (order.heap_key, order)

    def submit(self, order: Order, *, build_snapshot: bool = True) -> MatchResult:
        """Match an incoming order and rest whatever cannot be filled.

        ``build_snapshot=False`` skips the O(n log n) book snapshot. The
        session processor uses it because it only needs fills, final order
        states, and aggregate statistics; the browser rebuilds the book from
        the replay timeline.
        """
        if order.resource != self.resource:
            raise ValueError(
                f"order resource {order.resource!r} does not match book "
                f"{self.resource!r}"
            )

        started = time.perf_counter()
        stats = MatchStats()
        fills: list[Fill] = []
        opposite = self.asks if order.side == BUY else self.bids

        while order.remaining > 0 and opposite:
            stats.iterations += 1
            resting = opposite[0][1]
            buy, sell = (
                (order, resting) if order.side == BUY else (resting, order)
            )

            if sell.price > buy.price:
                break

            quantity = min(buy.remaining, sell.remaining)
            trade_price = money((buy.price + sell.price) / 2)
            fills.append(
                Fill(
                    buy_order_id=buy.order_id,
                    sell_order_id=sell.order_id,
                    quantity=quantity,
                    price=trade_price,
                    executed_at=order.timestamp,
                    buy_customer=buy.customer_code,
                    sell_customer=sell.customer_code,
                )
            )

            buy.remaining -= quantity
            sell.remaining -= quantity

            if resting.remaining == 0:
                heapq.heappop(opposite)
                stats.pops += 1

        if order.remaining > 0:
            heapq.heappush(self.heap_for(order.side), self.entry(order))
            stats.pushes += 1

        if fills:
            self.last_trade_price = fills[-1].price

        if order.remaining == 0:
            status = STATUS_FILLED
        elif order.remaining < order.quantity:
            status = STATUS_PARTIALLY_FILLED
        else:
            status = STATUS_PENDING

        stats.book_orders = self.size
        stats.elapsed_ms = (time.perf_counter() - started) * 1000
        return MatchResult(
            order=order,
            status=status,
            fills=fills,
            snapshot=self.snapshot() if build_snapshot else None,
            stats=stats,
        )

    def snapshot(self, depth: int = 12) -> BookSnapshot:
        bids = self._levels(BUY, depth)
        asks = self._levels(SELL, depth)
        best_bid = self.bids[0][1].price if self.bids else None
        best_ask = self.asks[0][1].price if self.asks else None
        spread = (
            money(best_ask - best_bid)
            if best_bid is not None and best_ask is not None
            else None
        )
        return BookSnapshot(
            resource=self.resource,
            bids=bids,
            asks=asks,
            best_bid=best_bid,
            best_ask=best_ask,
            spread=spread,
            last_trade=self.last_trade_price,
            book_orders=self.size,
        )

    def _levels(self, side: Side, depth: int) -> list[BookLevel]:
        buckets: dict[float, dict] = {}
        for _, order in self.heap_for(side):
            if order.remaining <= 0:
                continue
            bucket = buckets.get(order.price)
            if bucket is None:
                bucket = {"price": order.price, "quantity": 0, "orders": 0}
                buckets[order.price] = bucket
            bucket["quantity"] += order.remaining
            bucket["orders"] += 1

        levels = [BookLevel(**bucket) for bucket in buckets.values()]
        levels.sort(key=lambda level: level.price, reverse=(side == BUY))
        return levels[:depth]

    def heap_view(self, side: Side, limit: int = 15) -> list[Order]:
        """Return the raw heap array (root first) for the tree visual."""
        return [order for _, order in self.heap_for(side)[:limit]]

    def reset(self) -> None:
        self.bids.clear()
        self.asks.clear()
        self.last_trade_price = None


class ExchangeEngine:
    """Routes orders to the correct per-resource book."""

    def __init__(self) -> None:
        self.books: dict[str, OrderBook] = {}
        self._sequence = 0

    def book(self, resource: str) -> OrderBook:
        book = self.books.get(resource)
        if book is None:
            book = OrderBook(resource)
            self.books[resource] = book
        return book

    def submit(self, order: Order, *, build_snapshot: bool = True) -> MatchResult:
        order.sequence = self._sequence
        self._sequence += 1
        return self.book(order.resource).submit(
            order, build_snapshot=build_snapshot
        )

    def snapshot(self, resource: str, depth: int = 12) -> BookSnapshot:
        book = self.books.get(resource)
        if book is None:
            book = OrderBook(resource)
        return book.snapshot(depth)

    def heap_view(
        self, resource: str, side: Side, limit: int = 15
    ) -> list[Order]:
        book = self.books.get(resource)
        if book is None:
            return []
        return book.heap_view(side, limit)

    @property
    def book_orders(self) -> int:
        return sum(book.size for book in self.books.values())

    def summary(self) -> dict[str, dict[str, int]]:
        return {
            name: {"bids": len(book.bids), "asks": len(book.asks)}
            for name, book in self.books.items()
        }

    def reset(self) -> None:
        self.books.clear()
        self._sequence = 0
