"""Причины пропусков. Цвета — как в рабочей таблице старосты."""

REASONS = [
    # key, подпись в приложении, цвет в Excel, цвет в приложении, уважительная, строка легенды
    {"key": "skip", "label": "Прогул", "xl": "C00000", "ui": "#e5484d", "excused": False, "legend": "красный - прогул"},
    {"key": "sick", "label": "Больничный / справка", "xl": "5B9BD5", "ui": "#5b9bd5", "excused": True, "legend": "синий - больничный или справка"},
    {"key": "statement", "label": "Заявление", "xl": "70AD47", "ui": "#6fb24a", "excused": True, "legend": "зеленый - заявление"},
    {"key": "military", "label": "Военкомат", "xl": "FFC000", "ui": "#f2b705", "excused": True, "legend": "желтый - военкомат"},
    {"key": "building", "label": "Первый корпус", "xl": "A5A5A5", "ui": "#a5a5a5", "excused": True, "legend": "серый - первый корпус"},
    # «Не знаю» — причина не выяснена: не уважительная и не неуважительная, считается отдельно
    {"key": "unknown", "label": "Не знаю", "xl": "7030A0", "ui": "#9b5de5", "excused": None, "legend": "фиолетовый - не знаю"},
]
DEFAULT = "unknown"

# Два независимых отчёта. В итоговом важны только «Ув» и «Н/у», поэтому причины там проще.
FINAL_REASONS = [
    {"key": "excused", "label": "Уважительная", "ui": "#6fb24a", "excused": True},
    {"key": "unexcused", "label": "Неуважительная", "ui": "#e5484d", "excused": False},
    next(r for r in REASONS if r["key"] == DEFAULT),
]
SHEETS = {"color": REASONS, "final": FINAL_REASONS}
BY_KEY = {r["key"]: r for r in REASONS + FINAL_REASONS}


def excused(key: str) -> bool | None:
    """True — уважительная, False — неуважительная, None — не знаем."""
    return BY_KEY.get(key, BY_KEY[DEFAULT])["excused"]
