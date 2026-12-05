"""Generate a timestamped sample order workbook for the session library."""

from __future__ import annotations

import random
from datetime import datetime, time, timedelta
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADERS = ["timestamp", "customer_code", "resource", "side", "quantity", "price"]


class Command(BaseCommand):
    help = "Generate a sample .xlsx order file for the session library."

    def add_arguments(self, parser):
        parser.add_argument("--rows", type=int, default=240)
        parser.add_argument(
            "--out",
            default="static/sample/sample_orders.xlsx",
            help="Output path, relative to the project root by default.",
        )
        parser.add_argument("--seed", type=int, default=7)
        parser.add_argument(
            "--date",
            default=None,
            help="Session date (YYYY-MM-DD). Defaults to today.",
        )
        parser.add_argument(
            "--resources",
            default="RICE,STEEL,COPPER",
            help="Comma-separated resource names.",
        )

    def handle(self, *args, **options):
        rows = int(options["rows"])
        if rows <= 0:
            raise CommandError("--rows must be positive")

        resources = [
            name.strip().upper()
            for name in options["resources"].split(",")
            if name.strip()
        ]
        if not resources:
            raise CommandError("Provide at least one resource")

        random.seed(int(options["seed"]))
        date_text = options["date"] or datetime.now().strftime("%Y-%m-%d")
        try:
            session_date = datetime.strptime(date_text, "%Y-%m-%d").date()
        except ValueError as exc:
            raise CommandError("--date must use YYYY-MM-DD") from exc

        bases = {
            resource: 90 + index * 25 for index, resource in enumerate(resources)
        }
        mids = dict(bases)
        current = datetime.combine(session_date, time(9, 15, 0))
        customers = [f"C-{number:03d}" for number in range(1, 26)]

        orders = []
        for _ in range(rows):
            current += timedelta(seconds=random.uniform(0.15, 1.15))
            resource = random.choice(resources)
            mids[resource] = max(1.0, mids[resource] + random.uniform(-0.55, 0.55))
            side = random.choice(["BUY", "SELL"])
            offset = random.uniform(0.05, 1.1)
            price = round(
                mids[resource] + offset if side == "BUY" else mids[resource] - offset,
                2,
            )
            price = max(price, 0.01)
            orders.append(
                (
                    current,
                    random.choice(customers),
                    resource,
                    side,
                    random.randint(5, 60),
                    price,
                )
            )

        orders.sort(key=lambda order: order[0])

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Orders"

        header_fill = PatternFill("solid", fgColor="111A25")
        header_font = Font(bold=True, color="E7EEF7")
        for column, header in enumerate(HEADERS, start=1):
            cell = sheet.cell(row=1, column=column, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left")

        for row_index, order in enumerate(orders, start=2):
            timestamp, customer, resource, side, quantity, price = order
            sheet.cell(row=row_index, column=1, value=timestamp).number_format = (
                "yyyy-mm-dd hh:mm:ss.000"
            )
            sheet.cell(row=row_index, column=2, value=customer)
            sheet.cell(row=row_index, column=3, value=resource)
            sheet.cell(row=row_index, column=4, value=side)
            sheet.cell(row=row_index, column=5, value=quantity)
            sheet.cell(row=row_index, column=6, value=price).number_format = "0.00"

        widths = [23, 16, 12, 8, 10, 10]
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.freeze_panes = "A2"

        readme = workbook.create_sheet("Read Me")
        readme_lines = [
            ("Resource Exchange — sample order file", True),
            ("", False),
            ("Upload this file in the session library, or build your own with:", False),
            ("timestamp | customer_code | resource | side | quantity | price", False),
            ("", False),
            ("timestamp: ISO-ish datetime, Excel date, or HH:MM:SS.mmm", False),
            ("side: BUY or SELL", False),
            ("quantity: positive whole number", False),
            ("price: positive number (2 decimals)", False),
            ("resource: optional if Default resource is set in the UI", False),
            ("customer_code: optional; falls back to C-<row>", False),
        ]
        for index, (text, bold) in enumerate(readme_lines, start=1):
            cell = readme.cell(row=index, column=1, value=text)
            if bold:
                cell.font = Font(bold=True, size=13)
        readme.column_dimensions["A"].width = 84

        output = Path(options["out"])
        if not output.is_absolute():
            output = Path(settings.BASE_DIR) / output
        output.parent.mkdir(parents=True, exist_ok=True)
        workbook.save(output)

        self.stdout.write(
            self.style.SUCCESS(
                f"Wrote {len(orders)} orders to {output} "
                f"({len(resources)} resources)."
            )
        )
