"""Server-side order-workbook parser for session uploads."""

from __future__ import annotations

import re
from datetime import date, datetime, time as dt_time
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel

from .generator import BUY, SELL, LabCancelled, LabOrder
from .timing import wall_clock_ms

ALIASES = {
    "timestamp": {
        "timestamp",
        "time",
        "datetime",
        "date",
        "order_time",
        "sim_time",
        "order_timestamp",
        "executed_at",
        "created_at",
        "order_date",
        "trade_date",
        "trade_time",
        "session_time",
        "simulation_time",
        "date_time",
    },
    "customer_code": {
        "customer_code",
        "customer",
        "customer_id",
        "customer_name",
        "user_id",
        "user",
        "account",
        "client",
        "client_code",
        "client_id",
        "trader",
        "trader_id",
        "participant",
        "participant_code",
    },
    "resource": {
        "resource",
        "resource_name",
        "resource_type",
        "symbol",
        "instrument",
        "asset",
        "commodity",
        "commodity_name",
        "market",
        "product",
        "item",
    },
    "side": {
        "side",
        "type",
        "action",
        "order_type",
        "order_side",
        "buy_sell",
        "buy_or_sell",
        "bid_ask",
        "direction",
    },
    "quantity": {
        "quantity",
        "qty",
        "amount",
        "volume",
        "size",
        "units",
        "order_quantity",
    },
    "price": {
        "price",
        "unit_price",
        "order_price",
        "trade_price",
        "rate",
        "value",
        "limit_price",
    },
}
REQUIRED = ("timestamp", "side", "quantity", "price")


class LabParseError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


def _normalise(value) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _session_date(value) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if value:
        text = str(value).strip()
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                pass
    return date.today()


def _parse_timestamp(value, session_day: date) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, date):
        return datetime.combine(value, dt_time.min)

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value <= 0:
            return None
        try:
            converted = from_excel(value)
        except Exception:
            return None
        if isinstance(converted, datetime):
            return converted
        if isinstance(converted, dt_time):
            return datetime.combine(session_day, converted)
        return None

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        time_match = re.match(
            r"^(\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d{1,3}))?)?\s*(AM|PM)?$",
            text,
            re.IGNORECASE,
        )
        if time_match:
            hours = int(time_match.group(1))
            minutes = int(time_match.group(2))
            seconds = int(time_match.group(3) or 0)
            millis = int((time_match.group(4) or "0").ljust(3, "0"))
            meridiem = (time_match.group(5) or "").upper()
            if meridiem:
                if hours == 12:
                    hours = 0
                if meridiem == "PM":
                    hours += 12
            if hours > 23 or minutes > 59 or seconds > 59:
                return None
            return datetime.combine(
                session_day,
                dt_time(hours, minutes, seconds, millis * 1000),
            )

        text = text.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
            return parsed.replace(tzinfo=None)
        except ValueError:
            pass

        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%d-%m-%Y %H:%M:%S",
            "%d-%m-%Y %H:%M",
            "%d/%m/%Y %H:%M:%S",
            "%d/%m/%Y %H:%M",
            "%Y/%m/%d %H:%M:%S",
            "%Y/%m/%d %H:%M",
            "%Y-%m-%d",
            "%d-%m-%Y",
            "%d/%m/%Y",
        ):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                pass
    return None


def _parse_side(value) -> str | None:
    text = str(value or "").strip().upper()
    if text in {"BUY", "B", "BID", "BIDDING"}:
        return BUY
    if text in {"SELL", "S", "ASK", "OFFER", "OFFERING"}:
        return SELL
    return None


def _parse_price(value) -> float | None:
    if isinstance(value, str):
        value = re.sub(r"[^0-9.+-]", "", value)
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return price if price > 0 else None


def _parse_quantity(value) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
        if float(value) != number:
            return None
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def parse_workbook(
    path: str | Path,
    *,
    file_name: str = "orders.xlsx",
    max_orders: int = 250000,
    default_resource: str = "DEFAULT",
    session_date=None,
    progress_cb=None,
    cancel_event=None,
) -> tuple[list[LabOrder], dict]:
    session_day = session_date if isinstance(session_date, date) else _session_date(session_date)
    fallback_resource = str(default_resource or "DEFAULT").strip().upper() or "DEFAULT"

    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise LabParseError(["Could not read the workbook. Upload a valid .xlsx file."]) from exc

    try:
        sheet = workbook.active
        sheet_name = sheet.title
        iterator = sheet.iter_rows(values_only=True)
        header = next(iterator, None)
        if header is None:
            raise LabParseError(["The first sheet is empty."])

        columns = {}
        for index, cell in enumerate(header):
            name = _normalise(cell)
            for field, aliases in ALIASES.items():
                if name in aliases and field not in columns:
                    columns[field] = index
        missing = [field for field in REQUIRED if field not in columns]
        if missing:
            raise LabParseError(
                [f"Missing column(s): {', '.join(missing)}"]
            )

        errors: list[str] = []
        orders: list[LabOrder] = []
        total_rows = 0
        max_row = getattr(sheet, "max_row", None) or 1
        denominator = max(1, max_row - 1)

        for row_number, cells in enumerate(iterator, start=2):
            total_rows += 1
            if cells is None or all(
                value is None or str(value).strip() == "" for value in cells
            ):
                continue
            if total_rows % 1000 == 0 and progress_cb:
                progress_cb(min(0.99, row_number / denominator))
            if cancel_event is not None and cancel_event.is_set():
                raise LabCancelled()

            def value(field):
                column = columns.get(field)
                return cells[column] if column is not None and column < len(cells) else None

            timestamp = _parse_timestamp(value("timestamp"), session_day)
            if timestamp is None:
                errors.append(f"Row {row_number}: timestamp is missing or invalid")
            side = _parse_side(value("side"))
            if side is None:
                errors.append(f"Row {row_number}: side must be BUY or SELL")
            quantity = _parse_quantity(value("quantity"))
            if quantity is None:
                errors.append(f"Row {row_number}: quantity must be a positive whole number")
            price = _parse_price(value("price"))
            if price is None:
                errors.append(f"Row {row_number}: price must be greater than zero")
            resource = str(value("resource") or fallback_resource).strip().upper()
            if not resource:
                errors.append(f"Row {row_number}: resource is required")
            elif len(resource) > 255:
                errors.append(
                    f"Row {row_number}: resource is longer than 255 characters"
                )
            customer = str(value("customer_code") or f"C-{row_number}").strip()
            if len(customer) > 255:
                errors.append(
                    f"Row {row_number}: customer_code is longer than 255 characters"
                )

            if timestamp is None or side is None or quantity is None or price is None:
                if len(errors) > 300:
                    raise LabParseError(errors[:300])
                continue

            orders.append(
                LabOrder(
                    row_number=row_number,
                    timestamp=timestamp,
                    timestamp_ms=wall_clock_ms(timestamp),
                    customer_code=customer,
                    resource=resource,
                    side=side,
                    quantity=quantity,
                    price=round(price, 4),
                )
            )
            if len(orders) > max_orders:
                raise LabParseError(
                    [
                        f"Workbook contains more than {max_orders:,} orders. "
                        "Split the dataset or raise EXCHANGE_LAB_MAX_ORDERS."
                    ]
                )

        if errors:
            raise LabParseError(errors[:100])
        if not orders:
            raise LabParseError(["No order rows found below the header."])

        orders.sort(key=lambda order: (order.timestamp, order.row_number))
        resources = sorted({order.resource for order in orders})
        meta = {
            "file_name": Path(file_name).name,
            "sheet_name": sheet_name,
            "total_rows": total_rows,
            "valid_rows": len(orders),
            "resources": resources,
            "start": orders[0].timestamp.isoformat(timespec="seconds"),
            "end": orders[-1].timestamp.isoformat(timespec="seconds"),
            "columns": columns,
        }
        return orders, meta
    finally:
        workbook.close()
