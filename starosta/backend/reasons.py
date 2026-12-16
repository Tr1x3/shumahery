"""Причины пропусков. Цвета — как в рабочей таблице старосты."""

REASONS = [
    # key, подпись в приложении, цвет в Excel, цвет в приложении, уважительная, строка легенды
    {"key": "skip", "label": "Прогул", "xl": "C00000", "ui": "#e5484d", "excused": False, "legend": "красный - прогул"},
    {"key": "sick", "label": "Больничный / справка", "xl": "5B9BD5", "ui": "#5b9bd5", "excused": True, "legend": "синий - больничный или справка"},
    {"key": "statement", "label": "Заявление", "xl": "70AD47", "ui": "#6fb24a", "excused": True, "legend": "зеленый - заявление"},
    {"key": "military", "label": "Военкомат", "xl": "FFC000", "ui": "#f2b705", "excused": True, "legend": "желтый - военкомат"},
    {"key": "building", "label": "Первый корпус", "xl": "A5A5A5", "ui": "#a5a5a5", "excused": True, "legend": "серый - первый корпус"},
    # «Не знаю» пока причина не выяснена: в итоговой таблице считается неуважительной
    {"key": "unknown", "label": "Не знаю", "xl": "7030A0", "ui": "#9b5de5", "excused": False, "legend": "фиолетовый - не знаю"},
]
BY_KEY = {r["key"]: r for r in REASONS}
DEFAULT = "unknown"


def excused(key: str) -> bool:
    return BY_KEY.get(key, BY_KEY[DEFAULT])["excused"]
