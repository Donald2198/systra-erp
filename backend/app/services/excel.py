"""Exportación genérica de reportes y listados a Excel con formato profesional."""
import io
from datetime import date, datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill("solid", fgColor="1E3A8A")
HEADER_FONT = Font(color="FFFFFF", bold=True)


def to_xlsx(title: str, columns: list[tuple[str, str]], rows: list[dict], company: str = "", subtitle: str = "",
            sheet: str = "Reporte") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet[:31]
    ws.append([company or "SyStra ERP"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([title])
    ws["A2"].font = Font(bold=True, size=12, color="1E3A8A")
    ws.append([subtitle])
    ws.append([])
    ws.append([c[1] for c in columns])
    for i in range(1, len(columns) + 1):
        cell = ws.cell(row=5, column=i)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for r in rows:
        vals = []
        for key, _ in columns:
            v = r.get(key)
            if isinstance(v, Decimal):
                v = float(v)
            vals.append(v)
        ws.append(vals)
        if r.get("_bold"):
            for i in range(1, len(columns) + 1):
                ws.cell(row=ws.max_row, column=i).font = Font(bold=True)
    for i, (key, label) in enumerate(columns, 1):
        width = max([len(str(label))] + [len(str(r.get(key) or "")) for r in rows[:500]]) + 2
        ws.column_dimensions[get_column_letter(i)].width = min(max(width, 10), 60)
        for row in ws.iter_rows(min_row=6, min_col=i, max_col=i):
            for c in row:
                if isinstance(c.value, float):
                    c.number_format = "#,##0.00"
                elif isinstance(c.value, (date, datetime)):
                    c.number_format = "dd/mm/yyyy"
    ws.freeze_panes = "A6"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
