"""PDF-отчёт водителю по всем пассажирам за период."""
from __future__ import annotations

import io
import os
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping
from xml.sax.saxutils import escape
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from fmt import direction_label, fmt_date, fmt_period, money

FONT_CANDIDATES = [
    # (обычный, жирный)
    (Path(__file__).parent / "fonts" / "DejaVuSans.ttf", Path(__file__).parent / "fonts" / "DejaVuSans-Bold.ttf"),
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
    (Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf")),
    (Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf",
     Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arialbd.ttf"),
    (Path("/Library/Fonts/Arial Unicode.ttf"), Path("/Library/Fonts/Arial Unicode.ttf")),
]

_FONT = None


def _font() -> tuple[str, str]:
    global _FONT
    if _FONT:
        return _FONT
    for regular, bold in FONT_CANDIDATES:
        if regular.exists():
            pdfmetrics.registerFont(TTFont("Body", str(regular)))
            pdfmetrics.registerFont(TTFont("Body-Bold", str(bold if bold.exists() else regular)))
            addMapping("Body", 0, 0, "Body")
            addMapping("Body", 1, 0, "Body-Bold")
            addMapping("Body", 0, 1, "Body")
            addMapping("Body", 1, 1, "Body-Bold")
            _FONT = ("Body", "Body-Bold")
            return _FONT
    raise RuntimeError("Не найден шрифт с кириллицей. Положи DejaVuSans.ttf в backend/fonts/")


def build_report(driver_name: str, date_from: str, date_to: str, result: dict, legs: list[dict]) -> bytes:
    body, bold = _font()
    h1 = ParagraphStyle("h1", fontName=bold, fontSize=17, leading=22, spaceAfter=4)
    h2 = ParagraphStyle("h2", fontName=bold, fontSize=12.5, leading=16, spaceBefore=12, spaceAfter=6)
    text = ParagraphStyle("t", fontName=body, fontSize=9.5, leading=13)
    small = ParagraphStyle("s", fontName=body, fontSize=8.5, leading=11, textColor=colors.HexColor("#555555"))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"Шумахеры — {driver_name} {date_from}–{date_to}")
    story = [
        Paragraph(f"Поездки у водителя {escape(driver_name)}", h1),
        Paragraph(fmt_period(date_from, date_to), text),
        Spacer(1, 4),
    ]
    if result["mode"] == "per_day":
        how = (f"Способ: цена дня {money(result['daily_cost_cents'])} делится на все поездки дня "
               f"(каждый пассажир в каждой поездке и водитель).")
    else:
        how = (f"Способ: топливо {result['distance']} км × {result['rate']} л/100 км × {result['price']} "
               f"= {result['litres']} л, {money(result['total_cents'])}; поровну на {result['legs']} поездок, "
               f"доля поездки — поровну между пассажирами" + (" и водителем." if result["driver_pays"] else "."))
    story.append(Paragraph(how, small))

    grid = TableStyle([
        ("FONT", (0, 0), (-1, -1), body, 9.5),
        ("FONT", (0, 0), (-1, 0), bold, 9.5),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8efe9")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b9c6bc")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ])

    # --- итоги по пассажирам
    story.append(Paragraph("Итого по пассажирам", h2))
    rows = [["Пассажир", "Поездок", "Сумма"]]
    for p in result["people"]:
        rows.append([p["name"], str(p["ride_count"]), money(p["cents"])])
    rows.append(["Водитель (своя доля)", "", money(result["driver_cents"])])
    rows.append(["Всего", str(sum(p["ride_count"] for p in result["people"])), money(result["total_cents"])])
    t = Table(rows, colWidths=[95 * mm, 30 * mm, 50 * mm])
    t.setStyle(grid)
    t.setStyle(TableStyle([("FONT", (0, -1), (-1, -1), bold, 9.5), ("ALIGN", (1, 0), (-1, -1), "RIGHT")]))
    story.append(t)

    # --- по дням
    story.append(Paragraph("По дням", h2))
    unit = {d["date"]: d for d in result.get("days", [])}
    rows = [["День", "Направление", "Пассажиры", "За 1 место" if result["mode"] == "per_day" else ""]]
    for leg in legs:
        names = escape(", ".join(p["name"] for p in leg["passengers"])) or "— никого —"
        extra = ""
        if result["mode"] == "per_day" and unit.get(leg["date"], {}).get("unit_cents") is not None:
            extra = f"{unit[leg['date']]['unit_cents'] / 100:.2f}".replace(".", ",")
        rows.append([fmt_date(leg["date"]), direction_label(leg["direction"]),
                     Paragraph(names, text), extra])
    t = Table(rows, colWidths=[28 * mm, 30 * mm, 92 * mm, 25 * mm], repeatRows=1)
    t.setStyle(grid)
    story.append(t)

    # --- по каждому пассажиру
    story.append(Paragraph("Детально по каждому", h2))
    for p in result["people"]:
        days: dict[str, list[str]] = {}
        for r in p["rides"]:
            days.setdefault(r["date"], []).append(direction_label(r["direction"]).lower())
        detail = "; ".join(f"{fmt_date(d)}: {', '.join(v)}" for d, v in days.items())
        story.append(Paragraph(f"<b>{escape(p['name'])}</b> — {p['ride_count']} поездок, {money(p['cents'])}", text))
        story.append(Paragraph(detail, small))
        story.append(Spacer(1, 4))

    doc.build(story)
    return buf.getvalue()
