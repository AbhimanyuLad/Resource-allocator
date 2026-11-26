"""Excel exports for live runs and Data Lab jobs."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import xlsxwriter
from django.db.models import Sum
from django.http import FileResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill

from .models import Run, Trade

XLSX_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)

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


def live_trade_rows(run_id: int):
    """Yield serialisable trade rows for a live run, avoiding N+1 queries."""
    queryset = (
        Trade.objects.filter(run_id=run_id)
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


def write_live_trades_response(run: Run) -> FileResponse:
    workbook = Workbook(write_only=True)
    summary_ws = workbook.create_sheet("Summary")
    trades_ws = workbook.create_sheet("Trades")

    trade_count = Trade.objects.filter(run=run).count()
    trade_volume = (
        Trade.objects.filter(run=run).aggregate(total=Sum("quantity"))["total"] or 0
    )
    _summary_rows(
        summary_ws,
        f"Resource Exchange — Run #{run.pk}",
        {
            "file": run.file_name,
            "status": run.status,
            "total_rows": run.total_rows,
            "processed_rows": run.processed_rows,
            "trades": trade_count,
            "volume": trade_volume,
            "exported_at": timezone.now().isoformat(),
        },
    )
    _header_row(trades_ws, TRADE_HEADERS)
    for trade in live_trade_rows(run.pk):
        _append_trade(trades_ws, trade)

    filename = _safe_filename(f"resource-exchange-run-{run.pk}-trades.xlsx")
    return _response(workbook, filename)


def _write_lab_workbook(workbook, trades: list[dict], summary: dict) -> None:
    summary_ws = workbook.add_worksheet("Summary")
    trades_ws = workbook.add_worksheet("Trades")
    header_format = workbook.add_format(
        {"bold": True, "bg_color": "#111A25", "font_color": "#E7EEF7"}
    )
    title_format = workbook.add_format({"bold": True, "font_size": 14})

    summary_ws.set_column(0, 0, 24)
    summary_ws.set_column(1, 1, 50)
    summary_ws.write(0, 0, "Resource Exchange — Data Lab trades", title_format)
    row = 2
    for key, value in summary.items():
        if isinstance(value, dict):
            for child_key, child_value in value.items():
                summary_ws.write_string(row, 0, f"{key}.{child_key}")
                summary_ws.write(row, 1, child_value)
                row += 1
        else:
            summary_ws.write_string(row, 0, str(key))
            summary_ws.write(row, 1, value)
            row += 1

    trades_ws.set_column(0, 0, 10)
    trades_ws.set_column(1, 1, 24)
    trades_ws.set_column(2, 2, 12)
    trades_ws.set_column(3, 4, 14)
    trades_ws.set_column(5, 6, 14)
    trades_ws.set_column(7, 9, 12)
    trades_ws.set_column(10, 10, 38)
    trades_ws.set_column(11, 11, 14)
    trades_ws.write_row(0, 0, TRADE_HEADERS, header_format)
    for index, trade in enumerate(trades, start=1):
        trades_ws.write_number(
            index, 0, int(trade.get("trade_id") or trade.get("id") or index)
        )
        trades_ws.write_string(index, 1, str(trade.get("simulated_at") or ""))
        trades_ws.write_string(index, 2, str(trade.get("resource") or ""))
        trades_ws.write_number(index, 3, int(trade.get("buy_order_id") or 0))
        trades_ws.write_string(index, 4, str(trade.get("buy_customer") or ""))
        trades_ws.write_number(index, 5, int(trade.get("sell_order_id") or 0))
        trades_ws.write_string(index, 6, str(trade.get("sell_customer") or ""))
        trades_ws.write_number(index, 7, int(trade.get("quantity") or 0))
        trades_ws.write_number(index, 8, float(trade.get("price") or 0))
        trades_ws.write_number(index, 9, float(trade.get("amount") or 0))
        trades_ws.write_string(index, 10, str(trade.get("reference") or ""))
        trades_ws.write_string(index, 11, str(trade.get("status") or "COMPLETED"))


def write_lab_trades_response(
    trades: list[dict], summary: dict, filename_prefix: str = "resource-exchange-lab"
) -> FileResponse:
    """Build a Data Lab trade export in memory (used by tests / small jobs)."""
    buffer = BytesIO()
    workbook = xlsxwriter.Workbook(buffer)
    try:
        _write_lab_workbook(workbook, trades, summary)
    finally:
        workbook.close()
    buffer.seek(0)

    filename = _safe_filename(f"{filename_prefix}-trades.xlsx")
    return _response_from_buffer(buffer, filename)


def write_lab_trades_file(
    trades: list[dict], summary: dict, path: str | Path
) -> Path:
    """Write a large Data Lab trade export to a job temp file.

    ``constant_memory=True`` keeps XlsxWriter's memory bounded while the
    export streams to disk. The job directory is removed when the job is
    evicted, so the file has a natural lifetime.
    """
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    workbook = xlsxwriter.Workbook(str(output), {"constant_memory": True})
    try:
        _write_lab_workbook(workbook, trades, summary)
    finally:
        workbook.close()
    return output


def _response_from_buffer(buffer: BytesIO, filename: str) -> FileResponse:
    buffer.seek(0)
    response = FileResponse(buffer, content_type=XLSX_TYPE, as_attachment=True)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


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
        report.get("run") or None,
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

    filename = _safe_filename("resource-exchange-report.xlsx")
    return _response(workbook, filename)
