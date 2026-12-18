"""Ведомость пропусков в Excel — в той же раскладке, что и таблицы старосты.

color — рабочая: клетки окрашены по причине, комментарии в примечаниях, воскресенья тёмные, внизу легенда.
final — итоговая: только часы, субботы чуть серые; «Н/у» посчитан, «Ув» и «Всего» — формулами.
У каждой свои отметки. Часы «не знаю» есть только во «Всего».
"""
import calendar
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as col

from reasons import BY_KEY, REASONS, excused

MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август",
          "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]
MONTHS_GEN = MONTHS  # в оригинале «за Декабрь 2026 года» — оставляем так же

DAY0 = 3          # столбец C — 1-е число
AH, AI, AJ = 34, 35, 36   # теоретическое обучение: Ув, Н/у, Всего
LAST = 42         # AP
WIDTHS = {"A": 9.66, "B": 37.44, "AH": 5.33, "AI": 5.89, "AJ": 7.11, "AK": 5.89, "AL": 6.55,
          "AM": 6.11, "AN": 6.66, "AO": 8.11, "AP": 7.11}

thin = Side(style="thin")
BOX = Border(left=thin, right=thin, top=thin, bottom=thin)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
MIDDLE = Alignment(vertical="center")


def font(size=12):
    return Font(name="Times New Roman", size=size)


def fill(rgb: str) -> PatternFill:
    return PatternFill("solid", fgColor="FF" + rgb)


SUNDAY = fill("262626")
SATURDAY = fill("F2F2F2")


def build(kind: str, year: int, month: int, group: str, students: list[dict]) -> bytes:
    color = kind == "color"
    days = calendar.monthrange(year, month)[1]
    wb = Workbook()
    ws = wb.active
    ws.title = MONTHS[month - 1]

    ws.merge_cells("A1:AG1")
    ws["A1"] = f"Ведомость учета часов, пропущенных учащимися группы №{group} за {MONTHS_GEN[month - 1]} {year} года"
    ws["A1"].font = font(14)
    ws["A1"].alignment = CENTER
    ws.row_dimensions[1].height = 18.75

    for rng, text, size in (("A3:A4", "№", 12), ("B3:B4", "ФИО", 12), ("C3:AG3", MONTHS[month - 1], 12),
                            ("AH3:AJ3", "Теоретическое обучение", 10), ("AK3:AM3", "ПО", 11), ("AN3:AP3", "Всего", 12)):
        ws.merge_cells(rng)
        c = ws[rng.split(":")[0]]
        c.value, c.font, c.alignment = text, font(size), CENTER
    ws.row_dimensions[3].height = 21
    weekday = {d: date(year, month, d).weekday() for d in range(1, days + 1)}
    for d in range(1, 32):
        c = ws.cell(4, DAY0 + d - 1, d if d <= days else None)
        c.font, c.alignment = font(), CENTER
        if not color and d <= days and weekday[d] == 5:
            c.fill = SATURDAY
    for i, text in enumerate(["Ув", "Н/у", "Всего"] * 3):
        c = ws.cell(4, AH + i, text)
        c.font, c.alignment = font(), CENTER

    r = 4
    for n, s in enumerate(students, 1):
        r = 4 + n
        ws.cell(r, 1, n).alignment = Alignment(horizontal="center", vertical="center")
        ws.cell(r, 2, s["name"]).alignment = MIDDLE
        unexcused = unknown = 0
        for d in range(1, 32):
            c = ws.cell(r, DAY0 + d - 1)
            c.alignment = Alignment(horizontal="center", vertical="center")
            if d > days:
                continue
            m = s["marks"].get(d) or s["marks"].get(str(d))
            if m:
                c.value = m["h"]
                if excused(m["r"]) is False:
                    unexcused += m["h"]
                elif excused(m["r"]) is None:
                    unknown += m["h"]
                if color:
                    c.fill = fill(BY_KEY.get(m["r"], BY_KEY["unknown"])["xl"])
                    if m.get("c"):
                        note = Comment(f"{BY_KEY.get(m['r'], BY_KEY['unknown'])['label']}: {m['c']}", "Староста")
                        note.width, note.height = 180, 60
                        c.comment = note
            elif color and weekday[d] == 6:
                c.fill = SUNDAY
            elif not color and weekday[d] == 5:
                c.fill = SATURDAY
        # «не знаю» входит только во «Всего»: ни в «Ув», ни в «Н/у»
        ws.cell(r, AH, f"=AJ{r}-AI{r}" + (f"-{unknown}" if unknown else ""))
        if unexcused:
            ws.cell(r, AI, unexcused)
        ws.cell(r, AJ, f"=SUM(C{r}:AG{r})")

    total = r + 1
    ws.cell(total, 2, "Итого")
    ws.merge_cells(start_row=total, start_column=DAY0, end_row=total, end_column=DAY0 + 30)
    for c_ in (AH, AI, AJ):
        letter = col(c_)
        ws.cell(total, c_, f"=SUM({letter}5:{letter}{total - 1})")

    for row in ws.iter_rows(min_row=3, max_row=total, min_col=1, max_col=LAST):
        for c in row:
            c.border = BOX
            if c.row >= 5:
                c.font = font()
    for row in (3, 4):
        for c in ws[row]:
            c.border = BOX

    if color:  # легенда, как в рабочей таблице
        order = ["unknown", "skip", "sick", "military", "building", "statement"]
        for i, key in enumerate(order):
            reason = BY_KEY[key]
            c = ws.cell(total + 1 + i, 2, reason["legend"])
            c.fill, c.font = fill(reason["xl"]), font()
        ws.cell(total + 1, 4, "Комментарии — в примечаниях к клеткам (красный уголок)").font = Font(name="Times New Roman", size=10, italic=True)

    for letter, width in WIDTHS.items():
        ws.column_dimensions[letter].width = width
    for d in range(31):
        ws.column_dimensions[col(DAY0 + d)].width = 3.66
    ws.column_dimensions["C"].width = 3.66

    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.23

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


__all__ = ["build", "REASONS"]
