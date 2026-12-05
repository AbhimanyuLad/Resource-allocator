"""Synthetic order generation for the /tool page and generated sessions.

The generator is deliberately pure Python so it can run in a worker thread
without touching Django models. It produces a normalised list of orders and a
metadata dictionary that explains exactly how the sample was built.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, time as dt_time, timedelta
from pathlib import Path

import xlsxwriter

from .presets import DEFAULT_PARAMS, PRESETS
from .timing import wall_clock_ms

BUY = "BUY"
SELL = "SELL"
ARRIVALS = ("uniform", "poisson", "u_shape", "bursty")

PROFILE_BEHAVIOUR = {
    "market_maker": {
        "size_multiplier": 0.45,
        "size_sigma": 0.65,
        "aggression_multiplier": 0.18,
        "max_depth": 8,
    },
    "retail": {
        "size_multiplier": 1.0,
        "size_sigma": 0.95,
        "aggression_multiplier": 1.0,
        "max_depth": 16,
    },
    "institution": {
        "size_multiplier": 5.5,
        "size_sigma": 0.6,
        "aggression_multiplier": 1.55,
        "max_depth": 28,
    },
}

PROFILE_PARTICIPANTS = {
    "market_maker": [f"MM-{index:02d}" for index in range(1, 13)],
    "retail": [f"RET-{index:03d}" for index in range(1, 41)],
    "institution": [f"INST-{index:02d}" for index in range(1, 9)],
}


class LabCancelled(Exception):
    """Raised when a running job is cancelled."""


@dataclass(frozen=True)
class ResourceSpec:
    name: str
    base_price: float


@dataclass(slots=True)
class LabOrder:
    row_number: int
    timestamp: datetime
    timestamp_ms: int
    customer_code: str
    resource: str
    side: str
    quantity: int
    price: float

    def as_row(self) -> list:
        return [
            self.timestamp,
            self.customer_code,
            self.resource,
            self.side,
            self.quantity,
            self.price,
        ]


@dataclass
class GenerationParams:
    orders: int = 150000
    duration_seconds: int = 300
    start: datetime = field(default_factory=lambda: datetime.combine(date.today(), dt_time(9, 15)))
    seed: int = 7
    resources: list[ResourceSpec] = field(default_factory=list)
    arrival: str = "bursty"
    volatility_bps: float = 6.0
    buy_bias: float = 0.5
    participant_mix: dict[str, float] = field(default_factory=dict)
    size_median: float = 18.0
    size_sigma: float = 0.9
    aggressive_ratio: float = 0.35
    tick_size: float = 0.05
    round_number_bias: float = 0.18
    correlation: float = 0.35
    preset: str = "balanced"

    def to_dict(self) -> dict:
        return {
            "orders": self.orders,
            "duration_seconds": self.duration_seconds,
            "start": self.start.isoformat(timespec="seconds"),
            "seed": self.seed,
            "resources": [
                {"name": resource.name, "base_price": resource.base_price}
                for resource in self.resources
            ],
            "arrival": self.arrival,
            "volatility_bps": self.volatility_bps,
            "buy_bias": self.buy_bias,
            "participant_mix": self.participant_mix,
            "size_median": self.size_median,
            "size_sigma": self.size_sigma,
            "aggressive_ratio": self.aggressive_ratio,
            "tick_size": self.tick_size,
            "round_number_bias": self.round_number_bias,
            "correlation": self.correlation,
            "preset": self.preset,
        }


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _parse_start(value) -> datetime:
    if value is None or value == "":
        return datetime.combine(date.today(), dt_time(9, 15))
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1]
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError("start must be an ISO date/time") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.replace(tzinfo=None)
    return parsed.replace(microsecond=0)


def _parse_resources(value) -> list[ResourceSpec]:
    if not value:
        from .presets import DEFAULT_RESOURCES

        value = DEFAULT_RESOURCES
    if not isinstance(value, list):
        raise ValueError("resources must be a list")

    resources: list[ResourceSpec] = []
    seen = set()
    for item in value:
        if isinstance(item, str):
            name, base_price = item, 100.0
        elif isinstance(item, dict):
            name = item.get("name") or item.get("resource") or ""
            base_price = item.get("base_price", 100.0)
        else:
            raise ValueError("each resource must be a name or an object")
        name = str(name).strip().upper()
        if not name:
            raise ValueError("resource names cannot be empty")
        if name in seen:
            raise ValueError(f"duplicate resource: {name}")
        try:
            base_price = float(base_price)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid base price for {name}") from exc
        if base_price <= 0:
            raise ValueError(f"base price for {name} must be positive")
        seen.add(name)
        resources.append(ResourceSpec(name, base_price))

    if not resources:
        raise ValueError("at least one resource is required")
    if len(resources) > 8:
        raise ValueError("at most 8 resources are supported")
    return resources


def parse_params(data: dict, max_orders: int = 250000) -> GenerationParams:
    if not isinstance(data, dict):
        raise ValueError("parameters must be an object")

    preset_name = str(data.get("preset") or "balanced")
    if preset_name not in PRESETS:
        raise ValueError(f"unknown preset: {preset_name}")
    merged = {**DEFAULT_PARAMS, **PRESETS[preset_name]["params"], **data}

    try:
        orders = int(merged.get("orders", DEFAULT_PARAMS["orders"]))
    except (TypeError, ValueError) as exc:
        raise ValueError("orders must be an integer") from exc
    if orders < 1 or orders > max_orders:
        raise ValueError(f"orders must be between 1 and {max_orders:,}")

    try:
        duration_seconds = int(merged.get("duration_seconds", 300))
    except (TypeError, ValueError) as exc:
        raise ValueError("duration_seconds must be an integer") from exc
    if duration_seconds < 1 or duration_seconds > 86400:
        raise ValueError("duration must be between 1 second and 24 hours")

    try:
        seed = int(merged.get("seed", 7))
    except (TypeError, ValueError) as exc:
        raise ValueError("seed must be an integer") from exc

    arrival = str(merged.get("arrival", "bursty")).strip().lower()
    if arrival not in ARRIVALS:
        raise ValueError(f"arrival must be one of: {', '.join(ARRIVALS)}")

    def number(name: str, default: float, low: float, high: float) -> float:
        try:
            value = float(merged.get(name, default))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} must be a number") from exc
        if value < low or value > high:
            raise ValueError(f"{name} must be between {low} and {high}")
        return value

    participant_mix = merged.get("participant_mix") or DEFAULT_PARAMS["participant_mix"]
    if not isinstance(participant_mix, dict):
        raise ValueError("participant_mix must be an object")
    mix = {}
    for key in ("market_maker", "retail", "institution"):
        try:
            value = max(0.0, float(participant_mix.get(key, 0)))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid participant mix for {key}") from exc
        mix[key] = value
    total_mix = sum(mix.values())
    if total_mix <= 0:
        raise ValueError("participant mix must add up to more than zero")
    mix = {key: value / total_mix for key, value in mix.items()}

    start = _parse_start(merged.get("start"))
    resources = _parse_resources(merged.get("resources"))

    return GenerationParams(
        orders=orders,
        duration_seconds=duration_seconds,
        start=start,
        seed=seed,
        resources=resources,
        arrival=arrival,
        volatility_bps=number("volatility_bps", 6.0, 0.0, 500.0),
        buy_bias=number("buy_bias", 0.5, 0.0, 1.0),
        participant_mix=mix,
        size_median=number("size_median", 18.0, 1.0, 10000.0),
        size_sigma=number("size_sigma", 0.9, 0.0, 3.0),
        aggressive_ratio=number("aggressive_ratio", 0.35, 0.0, 1.0),
        tick_size=number("tick_size", 0.05, 0.0001, 1000.0),
        round_number_bias=number("round_number_bias", 0.18, 0.0, 1.0),
        correlation=number("correlation", 0.35, 0.0, 1.0),
        preset=preset_name,
    )


def _generate_times(
    count: int,
    duration: float,
    arrival: str,
    rng: random.Random,
    bursts: list[dict],
) -> list[float]:
    if count <= 0:
        return []
    if arrival == "uniform":
        times = [rng.random() * duration for _ in range(count)]
    elif arrival == "poisson":
        gaps = [rng.expovariate(1.0) for _ in range(count)]
        total = sum(gaps) or 1.0
        times = []
        elapsed = 0.0
        for gap in gaps:
            elapsed += gap
            times.append((elapsed / total) * duration)
    elif arrival == "u_shape":
        times = [rng.betavariate(0.55, 0.55) * duration for _ in range(count)]
    else:  # bursty
        burst_fraction = min(0.48, 0.20 + 0.05 * len(bursts)) if bursts else 0.0
        weights = [max(0.0, 1.0) for _ in bursts]
        times = []
        for _ in range(count):
            if bursts and rng.random() < burst_fraction:
                index = rng.choices(range(len(bursts)), weights=weights, k=1)[0]
                burst = bursts[index]
                times.append(
                    _clamp(
                        rng.gauss(burst["center"], burst["width"]),
                        0.0,
                        duration,
                    )
                )
            else:
                times.append(rng.betavariate(0.55, 0.55) * duration)

    jitter = min(0.05, duration / max(1, count) * 0.2)
    times = [_clamp(value + rng.random() * jitter, 0.0, duration) for value in times]
    times.sort()
    return times


def _make_bursts(duration: float, rng: random.Random, arrival: str) -> list[dict]:
    if duration < 10:
        return []
    if arrival == "bursty":
        count = max(1, min(8, int(duration // 45) + 1))
    elif arrival == "u_shape":
        count = 1
    else:
        count = 0
    bursts = []
    for _ in range(count):
        center = rng.uniform(0.08, 0.92) * duration
        width = rng.uniform(max(1.0, duration * 0.012), max(2.0, duration * 0.05))
        side_bias = rng.choice([None, None, BUY, SELL])
        bursts.append(
            {
                "center": center,
                "width": width,
                "side_bias": side_bias,
                "aggression_boost": rng.uniform(0.08, 0.24),
                "start": max(0.0, center - width * 1.5),
                "end": min(duration, center + width * 1.5),
            }
        )
    return bursts


def _regime_multiplier(time_s: float, regimes: list[dict]) -> float:
    for regime in regimes:
        if regime["start"] <= time_s < regime["end"]:
            return regime["multiplier"]
    return 1.0


def generate_orders(
    params: GenerationParams,
    progress_cb=None,
    cancel_event=None,
) -> tuple[list[LabOrder], dict]:
    rng = random.Random(params.seed)
    start = params.start
    duration = float(params.duration_seconds)
    actual_orders = min(params.orders, 250000)

    resources = {resource.name: resource for resource in params.resources}
    mids = {name: resource.base_price for name, resource in resources.items()}

    bursts = _make_bursts(duration, rng, params.arrival)
    regimes = []
    cursor = 0.0
    while cursor < duration:
        length = rng.uniform(max(8.0, duration / 10), max(12.0, duration / 3))
        regimes.append(
            {
                "start": cursor,
                "end": min(duration, cursor + length),
                "multiplier": rng.uniform(0.55, 2.4),
            }
        )
        cursor += length
    if not regimes:
        regimes = [{"start": 0.0, "end": duration, "multiplier": 1.0}]

    jumps = []
    for _ in range(rng.randint(0, 2)):
        jumps.append(
            {
                "time": rng.uniform(0.1, 0.9) * duration,
                "resource": rng.choice(params.resources).name,
                "return_pct": rng.choice([-1.0, 1.0]) * rng.uniform(0.002, 0.012),
            }
        )
    jumps.sort(key=lambda item: item["time"])

    seed_orders: list[LabOrder] = []
    seed_per_side = min(6, max(1, actual_orders // max(1, len(resources) * 18)))
    seed_index = 0
    for resource in params.resources:
        for depth in range(1, seed_per_side + 1):
            for side in (BUY, SELL):
                quantity = rng.randint(4, max(5, int(params.size_median)))
                price = resource.base_price + (
                    -depth * params.tick_size if side == BUY else depth * params.tick_size
                )
                price = round(max(params.tick_size, price), 4)
                seed_orders.append(
                    LabOrder(
                        row_number=0,
                        timestamp=start + timedelta(microseconds=seed_index),
                        timestamp_ms=wall_clock_ms(
                            start + timedelta(microseconds=seed_index)
                        ),
                        customer_code=rng.choice(PROFILE_PARTICIPANTS["market_maker"]),
                        resource=resource.name,
                        side=side,
                        quantity=quantity,
                        price=price,
                    )
                )
                seed_index += 1
    seed_orders = seed_orders[:actual_orders]

    remaining = actual_orders - len(seed_orders)
    times = _generate_times(remaining, duration, params.arrival, rng, bursts)

    profile_names = list(params.participant_mix.keys())
    profile_weights = [params.participant_mix[name] for name in profile_names]

    def choose_profile() -> str:
        return rng.choices(profile_names, weights=profile_weights, k=1)[0]

    def side_for(time_s: float, profile: str, recent_return: float) -> str:
        probability = params.buy_bias
        probability += 0.08 if profile == "institution" else 0.0
        if recent_return:
            probability += _clamp(math.tanh(recent_return * 180.0) * 0.12, -0.12, 0.12)
        for burst in bursts:
            if burst["start"] <= time_s <= burst["end"] and burst["side_bias"]:
                probability += 0.16 if burst["side_bias"] == BUY else -0.16
        return BUY if rng.random() < _clamp(probability, 0.02, 0.98) else SELL

    random_orders: list[LabOrder] = []
    previous_time = 0.0
    previous_mid = dict(mids)
    jump_cursor = 0
    tick = params.tick_size

    for index, time_s in enumerate(times):
        dt = max(0.0, time_s - previous_time)
        previous_time = time_s

        while jump_cursor < len(jumps) and jumps[jump_cursor]["time"] <= time_s:
            jump = jumps[jump_cursor]
            if jump["resource"] in mids:
                mids[jump["resource"]] *= 1.0 + jump["return_pct"]
            jump_cursor += 1

        resource = rng.choice(params.resources)
        name = resource.name
        common = rng.gauss(0.0, 1.0)
        specific = rng.gauss(0.0, 1.0)
        shock = math.sqrt(max(0.0, 1.0 - params.correlation)) * specific + math.sqrt(
            params.correlation
        ) * common
        regime = _regime_multiplier(time_s, regimes)
        minutes = dt / 60.0
        sigma = (
            params.volatility_bps
            / 10000.0
            * math.sqrt(minutes)
            * regime
        )
        mids[name] = _clamp(
            mids[name] * (1.0 + sigma * shock)
            + (resource.base_price - mids[name]) * min(0.25, minutes * 0.02),
            resource.base_price * 0.65,
            resource.base_price * 1.45,
        )
        recent_return = (mids[name] - previous_mid[name]) / max(previous_mid[name], 1e-9)
        previous_mid[name] = mids[name]

        profile = choose_profile()
        behaviour = PROFILE_BEHAVIOUR[profile]
        side = side_for(time_s, profile, recent_return)

        aggressive_probability = _clamp(
            params.aggressive_ratio * behaviour["aggression_multiplier"], 0.01, 0.95
        )
        for burst in bursts:
            if burst["start"] <= time_s <= burst["end"]:
                aggressive_probability = _clamp(
                    aggressive_probability + burst["aggression_boost"], 0.01, 0.97
                )
                break

        if rng.random() < aggressive_probability:
            depth = rng.randint(2, behaviour["max_depth"] * 2)
        else:
            depth = rng.randint(1, behaviour["max_depth"])

        offset = depth * tick
        price = mids[name] + (offset if side == BUY else -offset)
        if rng.random() < params.round_number_bias:
            round_step = max(tick, tick * 10.0)
            price = round(price / round_step) * round_step
        price = round(price / tick) * tick
        price = round(max(tick, price), 4)

        median_size = max(1.0, params.size_median * behaviour["size_multiplier"])
        sigma_size = params.size_sigma * behaviour["size_sigma"]
        try:
            quantity = int(rng.lognormvariate(math.log(median_size), max(0.05, sigma_size)))
        except (ValueError, OverflowError):
            quantity = int(median_size)
        lot = 5 if profile == "institution" else 1
        quantity = max(lot, int(round(quantity / lot)) * lot)
        if profile == "institution" and rng.random() < 0.015:
            quantity *= rng.randint(2, 5)
        quantity = int(_clamp(quantity, 1, 20000))

        timestamp = start + timedelta(seconds=time_s)
        random_orders.append(
            LabOrder(
                row_number=0,
                timestamp=timestamp,
                timestamp_ms=wall_clock_ms(timestamp),
                customer_code=rng.choice(PROFILE_PARTICIPANTS[profile]),
                resource=name,
                side=side,
                quantity=quantity,
                price=price,
            )
        )

        if progress_cb and index % max(1, remaining // 100) == 0:
            progress_cb(
                index / max(1, remaining),
                {"orders": len(seed_orders) + index},
            )
        if cancel_event is not None and cancel_event.is_set():
            raise LabCancelled()

    all_orders = seed_orders + random_orders
    all_orders.sort(key=lambda order: (order.timestamp, order.row_number))
    for row_number, order in enumerate(all_orders, start=1):
        order.row_number = row_number

    events = []
    for burst in bursts:
        events.append(
            {
                "kind": "liquidity_burst",
                "start": (start + timedelta(seconds=burst["start"])).isoformat(),
                "end": (start + timedelta(seconds=burst["end"])).isoformat(),
                "detail": (
                    f"{burst['side_bias'].title() + ' side bias · ' if burst['side_bias'] else ''}"
                    f"aggression +{burst['aggression_boost'] * 100:.0f}%"
                ),
            }
        )
    for regime in regimes:
        if abs(regime["multiplier"] - 1.0) < 0.15:
            continue
        events.append(
            {
                "kind": "volatility_regime",
                "start": (start + timedelta(seconds=regime["start"])).isoformat(),
                "end": (start + timedelta(seconds=regime["end"])).isoformat(),
                "detail": f"volatility ×{regime['multiplier']:.2f}",
            }
        )
    for jump in jumps:
        events.append(
            {
                "kind": "price_jump",
                "start": (start + timedelta(seconds=jump["time"])).isoformat(),
                "end": (start + timedelta(seconds=jump["time"])).isoformat(),
                "detail": (
                    f"{jump['resource']} {'+' if jump['return_pct'] >= 0 else ''}"
                    f"{jump['return_pct'] * 100:.2f}%"
                ),
            }
        )

    meta = {
        "params": params.to_dict(),
        "resources": [resource.name for resource in params.resources],
        "participants": {
            key: len(value) for key, value in PROFILE_PARTICIPANTS.items()
        },
        "seed_orders": len(seed_orders),
        "events": events,
        "bursts": [
            {
                "start": burst["start"],
                "end": burst["end"],
                "side_bias": burst["side_bias"],
            }
            for burst in bursts
        ],
        "regimes": regimes,
        "jumps": jumps,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    return all_orders, meta


def write_orders_workbook(
    path: str | Path,
    orders: list[LabOrder],
    meta: dict,
    progress_cb=None,
    cancel_event=None,
) -> None:
    headers = ["timestamp", "customer_code", "resource", "side", "quantity", "price"]
    total = len(orders)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)

    workbook = xlsxwriter.Workbook(str(output), {"constant_memory": True})
    try:
        orders_ws = workbook.add_worksheet("Orders")
        header_format = workbook.add_format(
            {"bold": True, "bg_color": "#111A25", "font_color": "#E7EEF7"}
        )
        date_format = workbook.add_format(
            {"num_format": "yyyy-mm-dd hh:mm:ss.000"}
        )
        price_format = workbook.add_format({"num_format": "0.00"})

        orders_ws.set_column(0, 0, 24)
        orders_ws.set_column(1, 1, 16)
        orders_ws.set_column(2, 2, 12)
        orders_ws.set_column(3, 3, 8)
        orders_ws.set_column(4, 5, 10)
        orders_ws.write_row(0, 0, headers, header_format)

        for index, order in enumerate(orders, start=1):
            orders_ws.write_datetime(index, 0, order.timestamp, date_format)
            orders_ws.write_string(index, 1, order.customer_code)
            orders_ws.write_string(index, 2, order.resource)
            orders_ws.write_string(index, 3, order.side)
            orders_ws.write_number(index, 4, order.quantity)
            orders_ws.write_number(index, 5, order.price, price_format)
            if progress_cb and index % max(1, total // 50) == 0:
                progress_cb(index / max(1, total))
            if cancel_event is not None and cancel_event.is_set():
                raise LabCancelled()

        readme_ws = workbook.add_worksheet("Read Me")
        readme_ws.set_column(0, 0, 30)
        readme_ws.set_column(1, 1, 92)
        title_format = workbook.add_format({"bold": True, "font_size": 14})
        section_format = workbook.add_format(
            {"bold": True, "font_color": "#0B7F9E"}
        )
        readme_ws.write(
            0, 0, "Resource Exchange — synthetic order workbook", title_format
        )

        params = meta.get("params", {})
        rows = [
            ("Generated", meta.get("generated_at", "")),
            ("Seed", params.get("seed", "")),
            ("Orders", total),
            ("Duration (seconds)", params.get("duration_seconds", "")),
            ("Start", params.get("start", "")),
            ("Arrival model", params.get("arrival", "")),
            ("Preset", params.get("preset", "")),
            ("Resources", ", ".join(meta.get("resources", []))),
            (
                "Participant codes",
                "MM-* market maker · RET-* retail · INST-* institution",
            ),
        ]
        row = 2
        for label, value in rows:
            readme_ws.write_string(row, 0, label)
            readme_ws.write(row, 1, value)
            row += 1

        row += 1
        readme_ws.write_string(row, 0, "Simulated events", section_format)
        row += 1
        for event in meta.get("events", []):
            readme_ws.write_string(row, 0, event["kind"])
            readme_ws.write_string(
                row,
                1,
                f"{event['start']} → {event['end']} · {event['detail']}",
            )
            row += 1

        row += 1
        readme_ws.write_string(row, 0, "Order columns", section_format)
        row += 1
        for label, description in [
            ("timestamp", "simulated timestamp"),
            ("customer_code", "participant identifier"),
            ("resource", "resource name"),
            ("side", "BUY or SELL"),
            ("quantity", "positive whole number"),
            ("price", "positive price"),
        ]:
            readme_ws.write_string(row, 0, label)
            readme_ws.write_string(row, 1, description)
            row += 1

        row += 1
        readme_ws.write_string(row, 0, "Note", section_format)
        readme_ws.write_string(
            row,
            1,
            "Synthetic data. Upload this workbook as a session or open it "
            "from the order tool.",
        )
    finally:
        workbook.close()
