"""Oylik va yillik hisobot: davrni aniqlash, hisoblash va Excel (.xlsx) fayl.

Taklif qoidasi: oy tugashiga OFFER_DAYS_LEFT kun qolgandan oyning oxirgi kunigacha
oylik hisobot taklif qilinadi; dekabrda unga yillik hisobot ham qo'shiladi.
"""
import calendar
import io
from datetime import date, datetime, time, timedelta, timezone

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.styles import Alignment, Border, PatternFill, Side
from openpyxl.styles import Font as _Font
from openpyxl.utils import get_column_letter
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from models import Customer, Expense, SaleItem, SaleReceipt, StoreTenant

TZ = timezone(timedelta(hours=5))  # O'zbekiston (yozgi/qishki vaqt yo'q)
OFFER_DAYS_LEFT = 2
MIN_YEAR = 2020
MONTHS = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ---------------------------------------------------------------------------
# Davr
# ---------------------------------------------------------------------------
def days_left(today: date) -> int:
    return calendar.monthrange(today.year, today.month)[1] - today.day


def period_title(kind: str, year: int, month: int | None = None) -> str:
    return f"{year} yil" if kind == "year" else f"{MONTHS[month - 1]} {year}"


def _offer(kind: str, today: date) -> dict:
    month = today.month if kind == "month" else None
    return {"kind": kind, "year": today.year, "month": month, "title": period_title(kind, today.year, month), "days_left": days_left(today)}


def offers(today: date) -> list[dict]:
    """Bugun taklif qilinadigan hisobotlar (oy oxiridan boshqa kunlarda bo'sh)."""
    if days_left(today) > OFFER_DAYS_LEFT:
        return []
    return [_offer("month", today)] + ([_offer("year", today)] if today.month == 12 else [])


def default_period(kind: str, today: date) -> tuple[int, int | None]:
    """Botdagi /oylik va /yillik uchun: oy (yil) oxirida joriy davr, boshqa kunlarda oxirgi tugagan davr."""
    ending = any(o["kind"] == kind for o in offers(today))
    if kind == "year":
        return (today.year if ending else today.year - 1), None
    if ending:
        return today.year, today.month
    last = today.replace(day=1) - timedelta(days=1)
    return last.year, last.month


def bounds(kind: str, year: int, month: int | None) -> tuple[date, date]:
    if kind == "year":
        return date(year, 1, 1), date(year + 1, 1, 1)
    return date(year, month, 1), date(year + (month == 12), month % 12 + 1, 1)


def _utc(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=TZ).astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# Hisoblash
# ---------------------------------------------------------------------------
def _totals(db: Session, store_id: str, start: date, end: date) -> dict:
    in_period = (SaleReceipt.store_id == store_id, SaleReceipt.created_at >= _utc(start), SaleReceipt.created_at < _utc(end))
    alive = SaleReceipt.refunded_at.is_(None)
    count, revenue, profit, refunds = db.execute(
        select(
            func.coalesce(func.sum(case((alive, 1), else_=0)), 0),
            func.coalesce(func.sum(case((alive, SaleReceipt.total_uzs), else_=0)), 0),
            func.coalesce(func.sum(case((alive, SaleReceipt.profit_uzs), else_=0)), 0),
            func.coalesce(func.sum(SaleReceipt.refunded_uzs), 0),
        ).where(*in_period)
    ).one()
    expenses = db.scalar(
        select(func.coalesce(func.sum(Expense.amount_uzs), 0))
        .where(Expense.store_id == store_id, Expense.spent_on >= start, Expense.spent_on < end)
    )
    count, revenue, profit, refunds, expenses = (int(v or 0) for v in (count, revenue, profit, refunds, expenses))
    return {
        "receipts": count, "revenue": revenue, "profit": profit, "expenses": expenses, "net": profit - expenses,
        "avg": round(revenue / count) if count else 0, "refunds": refunds,
    }


def build(db: Session, store: StoreTenant, kind: str, year: int, month: int | None, today: date) -> dict:
    start, end = bounds(kind, year, month)
    prev_start = bounds(kind, year - 1, None)[0] if kind == "year" else (start - timedelta(days=1)).replace(day=1)
    # Tugamagan davr o'tgan davrning xuddi shuncha kuni bilan solishtiriladi (29 kunni 30 kun bilan emas)
    prev_end = start
    if today < end:
        if kind == "year":
            prev_end = min(start, date(year - 1, today.month, min(today.day, 28) if today.month == 2 else today.day) + timedelta(days=1))
        else:
            prev_end = min(start, prev_start + timedelta(days=today.day))
    sold = (
        SaleReceipt.store_id == store.id, SaleReceipt.created_at >= _utc(start), SaleReceipt.created_at < _utc(end),
        SaleReceipt.refunded_at.is_(None),
    )

    # Kunlar (oylik) yoki oylar (yillik) kesimi; hali kelmagan kunlar qo'shilmaydi
    if kind == "year":
        keys = [date(year, m, 1) for m in range(1, 13) if date(year, m, 1) <= today]
    else:
        keys = [d for d in (start + timedelta(days=i) for i in range((end - start).days)) if d <= today]
    series = {k: [0, 0, 0, 0] for k in keys}  # chek, tushum, foyda, xarajat
    methods: dict[str, list[int]] = {}
    sellers: dict[str, list[int]] = {}
    for created, total, profit, method, seller in db.execute(
        select(SaleReceipt.created_at, SaleReceipt.total_uzs, SaleReceipt.profit_uzs, SaleReceipt.payment_method, SaleReceipt.seller_name)
        .where(*sold)
    ):
        d = (created if created.tzinfo else created.replace(tzinfo=timezone.utc)).astimezone(TZ).date()
        cell = series.setdefault(d.replace(day=1) if kind == "year" else d, [0, 0, 0, 0])
        cell[0] += 1
        cell[1] += total
        cell[2] += profit
        for group, name in ((methods, method), (sellers, seller or "Do'kon egasi")):
            g = group.setdefault(name, [0, 0])
            g[0] += 1
            g[1] += total

    categories: dict[str, int] = {}
    for spent_on, category, amount in db.execute(
        select(Expense.spent_on, Expense.category, Expense.amount_uzs)
        .where(Expense.store_id == store.id, Expense.spent_on >= start, Expense.spent_on < end)
    ):
        series.setdefault(spent_on.replace(day=1) if kind == "year" else spent_on, [0, 0, 0, 0])[3] += amount
        categories[category] = categories.get(category, 0) + amount

    left = SaleItem.qty - SaleItem.refunded_qty
    products = db.execute(
        select(func.max(SaleItem.name), func.sum(left), func.sum(SaleItem.line_total_uzs * left / SaleItem.qty))
        .join(SaleReceipt, SaleReceipt.id == SaleItem.receipt_id)
        .where(*sold)
        .group_by(SaleItem.sku)
        .having(func.sum(left) > 0)
        .order_by(func.sum(left).desc(), func.max(SaleItem.name))
    ).all()

    by_sum = lambda g: sorted(((k, *v) for k, v in g.items()), key=lambda x: -x[2])  # noqa: E731
    return {
        "kind": kind, "year": year, "month": month, "title": period_title(kind, year, month), "store": store.name,
        "today": today, "complete": today >= end,
        "current": _totals(db, store.id, start, end), "previous": _totals(db, store.id, prev_start, prev_end),
        "previous_label": ("O'tgan yil" if kind == "year" else "O'tgan oy")
        + ("" if prev_end == start else f" ({prev_start.strftime('%d.%m')}–{(prev_end - timedelta(days=1)).strftime('%d.%m')})"),
        "series": sorted(series.items()), "methods": by_sum(methods), "sellers": by_sum(sellers),
        "expenses": sorted(categories.items(), key=lambda x: -x[1]),
        "products": [(n, int(q), int(s)) for n, q, s in products],
        "debt_now": int(db.scalar(select(func.coalesce(func.sum(Customer.debt_uzs), 0)).where(Customer.store_id == store.id)) or 0),
    }


def status_text(r: dict) -> str:
    return "Yakuniy" if r["complete"] else f"Dastlabki: {r['today'].strftime('%d.%m.%Y')} holatiga, davr hali tugamagan"


def _uzs(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " so'm"


def _pct(part: int, whole: int) -> str:
    return f"{part * 100 / whole:.1f}%"


def summary(r: dict) -> list[str]:
    """Qisqa xulosa: faqat hisoblangan raqamlardan, taxminsiz."""
    c, p, year = r["current"], r["previous"], r["kind"] == "year"
    out = []
    if not c["receipts"]:
        out.append("Bu davrda savdo bo'lmadi.")
    else:
        line = f"Tushum {_uzs(c['revenue'])}, {c['receipts']} ta chek."
        if p["revenue"]:
            diff = c["revenue"] - p["revenue"]
            more = "ko'p" if diff > 0 else "kam"
            than = r["previous_label"].replace("O'tgan yil", "O'tgan yilga").replace("O'tgan oy", "O'tgan oyga") + " nisbatan "
            line += f" {than}" + (f"{_pct(abs(diff), p['revenue'])} {more}." if diff else "o'zgarmagan.")
        out.append(line)
    if c["net"] < 0:
        out.append(f"Davr zarar bilan: xarajatlar foydadan {_uzs(-c['net'])} ko'p.")
    elif c["revenue"]:
        out.append(f"Xarajatlardan keyin toza foyda {_uzs(c['net'])}, bu tushumning {_pct(c['net'], c['revenue'])} qismi.")
    if len(r["series"]) > 1 and c["revenue"]:
        k, v = max(r["series"], key=lambda x: x[1][1])
        name = f"{MONTHS[k.month - 1]} oyi" if year else k.strftime("%d.%m.%Y")
        out.append(f"Eng yaxshi {'oy' if year else 'kun'}: {name}, tushum {_uzs(v[1])}.")
    if r["products"]:
        out.append(f"Eng ko'p sotilgan tovar: {r['products'][0][0]}, {r['products'][0][1]} dona.")
    if r["expenses"]:
        name, amount = r["expenses"][0]
        out.append(f"Eng katta xarajat: {name}, {_uzs(amount)} (barcha xarajatlarning {_pct(amount, c['expenses'])} qismi).")
    credit = next((m[2] for m in r["methods"] if m[0] == "Nasiya"), 0)
    if credit:
        out.append(f"Tushumning {_pct(credit, c['revenue'])} qismi nasiyaga sotilgan. Mijozlarning hozirgi jami qarzi {_uzs(r['debt_now'])}.")
    elif r["debt_now"]:
        out.append(f"Mijozlarning hozirgi jami qarzi {_uzs(r['debt_now'])}.")
    return out


# ---------------------------------------------------------------------------
# Excel. Yig'indilar formula emas, tayyor son: Telegram va telefon ko'ruvchilari formulani hisoblamaydi
# ---------------------------------------------------------------------------
_HEAD = PatternFill("solid", fgColor="4F46E5")
_TILE = PatternFill("solid", fgColor="EEF2FF")
_MONEY = "#,##0"


def Font(**kw):
    return _Font(name="Calibri", **{"size": 11, **kw})


def _put(ws, row: int, col: int, value, bold: bool = False):
    c = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str):
        c.data_type = "s"  # "=" bilan boshlangan nom formula sifatida bajarilmasin
    elif isinstance(value, int):
        c.number_format = _MONEY
    if bold:
        c.font = Font(bold=True)
    return c


def _table(ws, row: int, header: list[str], rows: list, total: list | None = None) -> int:
    """Jadval chizadi, keyingi bo'sh qator raqamini qaytaradi."""
    for i, h in enumerate(header, 1):
        c = _put(ws, row, i, h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), _HEAD
        c.alignment = Alignment(horizontal="left" if i == 1 else "right", vertical="center", wrap_text=True)
    for values in rows:
        row += 1
        for i, v in enumerate(values, 1):
            _put(ws, row, i, v)
    if total:
        row += 1
        for i, v in enumerate(total, 1):
            _put(ws, row, i, v, bold=True)
    return row + 1


def _widths(ws, *widths: int) -> None:
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _dashboard(ws, r: dict, change) -> None:
    """Birinchi varaq: ko'rsatkich kartalari va qisqa xulosa (grafiklar pastda qo'shiladi)."""
    c = r["current"]
    ws.sheet_view.showGridLines = False
    _widths(ws, *[13] * 12)
    ws.page_setup.orientation, ws.page_setup.paperSize = "portrait", ws.PAPERSIZE_A4
    _put(ws, 1, 1, f"{r['store']}: {'yillik' if r['kind'] == 'year' else 'oylik'} hisobot, {r['title']}").font = Font(bold=True, size=18)
    _put(ws, 2, 1, status_text(r)).font = Font(color="475569")
    _put(ws, 3, 1, f"O'zgarish: {r['previous_label']} bilan solishtirilgan" if r["previous"]["receipts"] else "O'tgan davrda savdo yo'q, solishtirib bo'lmaydi").font = Font(color="475569")

    def tile(row: int, slot: int, label: str, value, note: str) -> None:
        for i, (v, font) in enumerate((
            (label, Font(color="475569")), (value, Font(bold=True, size=16, color="0F172A")), (note, Font(size=10, color="475569")),
        )):
            for col in range(slot * 3 + 1, slot * 3 + 4):
                ws.cell(row=row + i, column=col).fill = _TILE
                ws.cell(row=row + i, column=col).border = Border(
                    right=Side(style="thick", color="FFFFFF") if col == slot * 3 + 3 else None)
            ws.merge_cells(start_row=row + i, end_row=row + i, start_column=slot * 3 + 1, end_column=slot * 3 + 3)
            cell = _put(ws, row + i, slot * 3 + 1, v)
            cell.font, cell.alignment = font, Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[row + 1].height = 26

    share = lambda n: _pct(n, c["revenue"]) if c["revenue"] else "—"  # noqa: E731
    for i, (key, label) in enumerate((("revenue", "Tushum, so'm"), ("profit", "Sof foyda, so'm"), ("expenses", "Xarajatlar, so'm"), ("net", "Toza foyda, so'm"))):
        tile(5, i, label, c[key], f"O'zgarish: {change(key)}")
    tile(9, 0, "Cheklar soni", c["receipts"], f"O'zgarish: {change('receipts')}")
    tile(9, 1, "O'rtacha chek, so'm", c["avg"], f"O'zgarish: {change('avg')}")
    tile(9, 2, "Toza foyda ulushi", share(c["net"]), "Tushumga nisbatan")
    tile(9, 3, "Mijozlar qarzi, so'm", r["debt_now"], f"{r['today'].strftime('%d.%m.%Y')} holatiga")

    _put(ws, 13, 1, "Qisqa xulosa").font = Font(bold=True, size=14)
    for row, line in enumerate(summary(r), 14):
        ws.merge_cells(start_row=row, end_row=row, start_column=1, end_column=12)
        _put(ws, row, 1, f"• {line}").alignment = Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[row].height = 18 if len(line) < 120 else 34


def _bars(board, anchor: str, width: float, title: str, src, head: int, n: int, cols: tuple, colors: tuple, flat: bool = False) -> None:
    """Ustunli (flat: yotiq) grafik; ma'lumot boshqa varaqdagi jadvaldan olinadi."""
    chart = BarChart()
    chart.type = "bar" if flat else "col"
    chart.title, chart.width, chart.height = title, width, 7.8
    for col, color in zip(cols, colors):
        chart.add_data(Reference(src, min_col=col, min_row=head, max_row=head + n), titles_from_data=True)
        chart.series[-1].graphicalProperties.solidFill = color
        chart.series[-1].graphicalProperties.line.noFill = True
        chart.series[-1].invertIfNegative = False
    chart.set_categories(Reference(src, min_col=1, min_row=head + 1, max_row=head + n))
    chart.gapWidth = 60
    chart.roundedCorners = False
    chart.title.overlay = False
    chart.x_axis.delete = False
    chart.y_axis.numFmt = _MONEY
    chart.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="E2E8F0"))
    if flat:  # eng kattasi tepada, qiymat ustun yonida yoziladi
        chart.x_axis.scaling.orientation = "maxMin"
        chart.y_axis.delete, chart.y_axis.majorGridlines, chart.legend = True, None, None
        chart.dataLabels = DataLabelList(showVal=True, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False, numFmt=_MONEY)
    else:
        chart.y_axis.delete = False
        chart.legend.position, chart.legend.overlay = "b", False
    board.add_chart(chart, anchor)


def to_xlsx(r: dict) -> bytes:
    cur, prev = r["current"], r["previous"]
    year = r["kind"] == "year"
    wb = Workbook()

    board = wb.active
    board.title = "Dashboard"
    ws = wb.create_sheet("Umumiy")
    _put(ws, 1, 1, f"{'Yillik' if year else 'Oylik'} hisobot: {r['title']}").font = Font(bold=True, size=16)
    _put(ws, 2, 1, r["store"], bold=True)
    _put(ws, 3, 1, status_text(r))

    def change(key: str):
        return f"{(cur[key] - prev[key]) * 100 / abs(prev[key]):+.1f}%" if prev[key] else "—"

    labels = [
        ("receipts", "Cheklar soni"), ("revenue", "Tushum, so'm"), ("profit", "Sof foyda (tannarx ayirilgan), so'm"),
        ("expenses", "Xarajatlar, so'm"), ("net", "Toza foyda (xarajatdan keyin), so'm"), ("avg", "O'rtacha chek, so'm"),
        ("refunds", "Qaytarilgan tovarlar summasi, so'm"),
    ]
    row = _table(
        ws, 5, ["Ko'rsatkich", "Shu davr", r["previous_label"], "O'zgarish"],
        [(label, cur[k], prev[k], change(k)) for k, label in labels],
    )
    for line in range(6, row):
        ws.cell(row=line, column=4).alignment = Alignment(horizontal="right")
    for c in ws[10]:  # Toza foyda qatori
        c.font = Font(bold=True)
    methods_at = row + 1
    row = _table(ws, row + 1, ["To'lov turi", "Cheklar", "Summa, so'm"], r["methods"] or [("Savdo bo'lmagan", 0, 0)])
    row = _table(ws, row + 1, ["Sotuvchi", "Cheklar", "Summa, so'm"], r["sellers"] or [("Savdo bo'lmagan", 0, 0)])
    expenses_at = row + 1
    row = _table(ws, row + 1, ["Xarajat toifasi", "Summa, so'm"], r["expenses"] or [("Xarajat yozilmagan", 0)])
    row = _table(ws, row + 1, ["Mijozlar nasiyasi", "Summa, so'm"], [(f"Jami qarz ({r['today'].strftime('%d.%m.%Y')} holatiga)", r["debt_now"])])
    _put(ws, row + 1, 1, "Eslatma: xodimlar oyligi va avansi «Xarajatlar» bo'limiga yozilgan bo'lsagina toza foydadan ayiriladi.").font = Font(italic=True, color="64748B")
    _widths(ws, 44, 18, 26, 14)

    ws = wb.create_sheet("Oylar" if year else "Kunlar")
    rows = [
        (MONTHS[k.month - 1] if year else k.strftime("%d.%m"), n, rev, prof, exp, prof - exp)
        for k, (n, rev, prof, exp) in r["series"]
    ]
    _table(
        ws, 1, ["Oy" if year else "Kun", "Cheklar", "Tushum", "Sof foyda", "Xarajat", "Toza foyda"], rows,
        ["Jami"] + [sum(x[i] for x in rows) for i in range(1, 6)],
    )
    ws.freeze_panes = "A2"
    _widths(ws, 16, 12, 18, 18, 18, 18)
    days = ws

    ws = wb.create_sheet("Tovarlar")
    _table(
        ws, 1, ["Tovar", "Sotildi, dona", "Summa (chegirmasiz), so'm"], r["products"] or [("Savdo bo'lmagan", 0, 0)],
        ["Jami", sum(p[1] for p in r["products"]), sum(p[2] for p in r["products"])],
    )
    ws.freeze_panes = "A2"
    _widths(ws, 44, 16, 26)

    _dashboard(board, r, change)
    top = board.max_row + 2
    if cur["receipts"] or cur["expenses"]:
        _bars(board, f"A{top}", 30.4, "Tushum va sof foyda, so'm", days, 1, len(rows), (3, 4), ("4F46E5", "059669"))
        top += 17
    side = "A"
    for title, sheet, at, n, col in (
        ("Eng ko'p sotilgan 5 tovar, dona", ws, 1, min(5, len(r["products"])), 2),
        ("To'lov turlari, so'm", wb["Umumiy"], methods_at, len(r["methods"]), 3),
        ("Xarajatlar, so'm", wb["Umumiy"], expenses_at, min(8, len(r["expenses"])), 2),
    ):
        if n:
            _bars(board, f"{side}{top}", 15.2, title, sheet, at, n, (col,), ("4F46E5",), flat=True)
            side, top = ("G", top) if side == "A" else ("A", top + 17)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def filename(r: dict) -> str:
    return f"hisobot-yillik-{r['year']}.xlsx" if r["kind"] == "year" else f"hisobot-oylik-{r['year']}-{r['month']:02d}.xlsx"
