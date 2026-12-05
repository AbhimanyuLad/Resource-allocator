"""Excel exports for sessions.

All exports stream through openpyxl's write-only workbook, so a session with
100,000+ trades does not have to fit in memory as a list of cells.
"""

from __future__ import annotations

from io import BytesIO

from django.db.models import Sum
from django.http import FileResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill

from .models import Session, Trade

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

HEADER_FILL = PatternFill("solid", fgColor="111A25")
HEADER_FONT = Font(bold=True, color="E7EEF7")

TRADE_HEADERS = [
    "trade_id",
    "simulated_time",
    "resource",
    "buy_order_id",
    "buy_customer",
    "sell_order_id",
    "sell_customer",
    "quantity",
    "price",
    "amount",
    "reference",
    "status",
]


def _header_row(ws, headers: list[str]) -> None:
    cells = []
    for header in headers:
        cell = WriteOnlyCell(ws, value=header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cells.append(cell)
    ws.append(cells)


def _safe_filename(value: str) -> str:
    return "".join(
        char if char.isalnum() or char in "-_." else "-" for char in value
    )


def _response(workbook: Workbook, filename: str) -> FileResponse:
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    response = FileResponse(buffer, content_type=XLSX_TYPE, as_attachment=True)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def session_trade_rows(session_id: int):
    """Yield serialisable trade rows without N+1 queries."""
    queryset = (
        Trade.objects.filter(session_id=session_id)
        .select_related("resource", "buy_order", "sell_order")
        .order_by("id")
    )
    for trade in queryset.iterator(chunk_size=2000):
        yield {
            "trade_id": trade.pk,
            "simulated_at": (
                trade.simulated_at.isoformat() if trade.simulated_at else ""
            ),
            "resource": trade.resource.name,
            "buy_order_id": trade.buy_order_id,
            "buy_customer": trade.buy_order.customer_code,
            "sell_order_id": trade.sell_order_id,
            "sell_customer": trade.sell_order.customer_code,
            "quantity": trade.quantity,
            "price": float(trade.trade_price),
            "amount": float(trade.transaction_amount),
            "reference": trade.transaction_reference,
            "status": trade.transaction_status,
        }


def _append_trade(ws, trade: dict) -> None:
    ws.append(
        [
            trade.get("trade_id") or trade.get("id"),
            trade.get("simulated_at") or "",
            trade.get("resource") or "",
            trade.get("buy_order_id"),
            trade.get("buy_customer") or "",
            trade.get("sell_order_id"),
            trade.get("sell_customer") or "",
            trade.get("quantity"),
            trade.get("price"),
            trade.get("amount"),
            trade.get("reference") or "",
            trade.get("status") or "COMPLETED",
        ]
    )


def _summary_rows(ws, title: str, summary: dict, extra: dict | None = None) -> None:
    ws.append([title])
    for key, value in summary.items():
        if isinstance(value, dict):
            for child_key, child_value in value.items():
                ws.append([f"{key}.{child_key}", child_value])
        else:
            ws.append([key, value])
    if extra:
        for key, value in extra.items():
            ws.append([key, value])


def write_session_trades_response(session: Session) -> FileResponse:
    workbook = Workbook(write_only=True)
    summary_ws = workbook.create_sheet("Summary")
    trades_ws = workbook.create_sheet("Trades")

    trade_count = Trade.objects.filter(session=session).count()
    trade_volume = (
        Trade.objects.filter(session=session).aggregate(total=Sum("quantity"))[
            "total"
        ]
        or 0
    )
    _summary_rows(
        summary_ws,
        f"Resource Exchange — Session #{session.pk}",
        {
            "name": session.display_name,
            "file": session.file_name,
            "status": session.status,
            "orders": session.order_count,
            "trades": trade_count,
            "volume": trade_volume,
            "simulated_duration_seconds": session.duration_seconds,
            "exported_at": timezone.now().isoformat(),
        },
    )
    _header_row(trades_ws, TRADE_HEADERS)
    for trade in session_trade_rows(session.pk):
        _append_trade(trades_ws, trade)

    filename = _safe_filename(f"resource-exchange-session-{session.pk}-trades.xlsx")
    return _response(workbook, filename)


def write_report_response(report: dict) -> FileResponse:
    workbook = Workbook(write_only=True)
    summary_ws = workbook.create_sheet("Summary")
    matching_ws = workbook.create_sheet("Matching")
    process_ws = workbook.create_sheet("Process")
    resources_ws = workbook.create_sheet("Resources")
    series_ws = workbook.create_sheet("Series")
    events_ws = workbook.create_sheet("Events")

    _summary_rows(
        summary_ws,
        report.get("title", "Resource Exchange report"),
        report.get("summary", {}),
        report.get("source") or None,
    )
    _summary_rows(matching_ws, "Matching", report.get("matching", {}))
    _summary_rows(process_ws, "Process", report.get("process", {}))

    _header_row(
        resources_ws,
        [
            "resource",
            "orders",
            "filled_orders",
            "quantity",
            "executed",
            "trades",
            "volume",
            "amount",
            "book_orders",
        ],
    )
    for resource in report.get("resources", []):
        resources_ws.append(
            [
                resource.get("name"),
                resource.get("orders"),
                resource.get("filled_orders"),
                resource.get("quantity"),
                resource.get("executed"),
                resource.get("trades"),
                resource.get("volume"),
                resource.get("amount"),
                resource.get("book_orders"),
            ]
        )

    _header_row(
        series_ws,
        [
            "time",
            "rss_mb",
            "py_current_mb",
            "py_peak_mb",
            "cpu_percent",
            "orders",
            "trades",
            "volume",
            "match_ms_avg",
            "match_ms_p95",
            "heap_ops",
            "book_orders",
        ],
    )
    for sample in report.get("series", []):
        series_ws.append(
            [
                sample.get("t"),
                sample.get("rss_mb"),
                sample.get("py_current_mb"),
                sample.get("py_peak_mb"),
                sample.get("cpu_percent"),
                sample.get("orders"),
                sample.get("trades"),
                sample.get("volume"),
                sample.get("match_ms_avg"),
                sample.get("match_ms_p95"),
                sample.get("heap_ops"),
                sample.get("book_orders"),
            ]
        )

    _header_row(events_ws, ["kind", "start", "end", "detail"])
    for event in report.get("events", []):
        events_ws.append(
            [
                event.get("kind"),
                event.get("start"),
                event.get("end"),
                event.get("detail") or event.get("note") or "",
            ]
        )

    filename = _safe_filename(
        f"resource-exchange-session-{report.get('session_id') or 'report'}-report.xlsx"
    )
    return _response(workbook, filename)
