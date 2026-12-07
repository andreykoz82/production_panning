"""Календари линий: сколько смен работает линия в конкретный день.

У каждой линии на месяц есть шаблон — «5/2» (смены только в рабочие дни производственного календаря РФ)
или «24/7» (каждый день), длительность и число смен в день. Поверх шаблона можно задать любой день вручную.

Смены по 8 ч начинаются в 08:00, 16:00 и 00:00. Смены по 12 ч — в 07:00 и 19:00.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app.planning.calendar import is_workday
from app.reference.lines import MAX_SHIFTS_PER_DAY, SHIFT_HOURS

MODE_5_2 = "5/2"
MODE_24_7 = "24/7"
DEFAULT_TEMPLATE = (MODE_5_2, 1, SHIFT_HOURS)

# Начало смен в часах от полуночи, в порядке добавления смен
SHIFT_STARTS = {1: [8], 2: [8, 16], 3: [0, 8, 16]}


@dataclass
class LineCalendar:
    """Шаблон линии + ручные правки по дням."""

    mode: str = DEFAULT_TEMPLATE[0]
    shifts: int = DEFAULT_TEMPLATE[1]
    overrides: dict[date, int] = field(default_factory=dict)
    month_templates: dict[date, tuple[str, int, int]] = field(default_factory=dict)

    def template_for(self, day: date) -> tuple[str, int, int]:
        return self.month_templates.get(day.replace(day=1), (self.mode, self.shifts, SHIFT_HOURS))

    def template_shifts(self, day: date) -> int:
        mode, shifts, _ = self.template_for(day)
        return shifts if mode == MODE_24_7 or is_workday(day) else 0

    def shifts_on(self, day: date) -> int:
        n = self.overrides.get(day, self.template_shifts(day))
        return max(0, min(24 // self.template_for(day)[2], n))

    def hours_on(self, day: date) -> int:
        """Часы смен, начинающихся в этот день."""
        return self.shifts_on(day) * self.template_for(day)[2]

    def working_intervals(self, day: date) -> list[tuple[datetime, datetime]]:
        """Работа между полуночами, включая конец вчерашней ночной смены."""
        n = self.shifts_on(day)
        shift_hours = self.template_for(day)[2]
        base = datetime.combine(day, datetime.min.time())
        starts = (7, 19)[:n] if shift_hours == 12 else SHIFT_STARTS.get(n, ())
        spans = [(h, min(h + shift_hours, 24)) for h in starts]
        previous = day - timedelta(days=1)
        if self.template_for(previous)[2] == 12 and self.shifts_on(previous) == 2:
            spans.insert(0, (0, 7))
        merged: list[list[int]] = []
        for a, b in spans:
            if merged and merged[-1][1] >= a:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        return [(base + timedelta(hours=a), base + timedelta(hours=b)) for a, b in merged]


def validate(mode: str, shifts: int, shift_hours: int = SHIFT_HOURS) -> None:
    if mode not in (MODE_5_2, MODE_24_7):
        raise ValueError("Режим — «5/2» или «24/7»")
    if shift_hours not in (SHIFT_HOURS, 12):
        raise ValueError("Длительность смены — 8 или 12 часов")
    maximum = min(MAX_SHIFTS_PER_DAY, 24 // shift_hours)
    if not 0 <= shifts <= maximum:
        raise ValueError(f"Для смены {shift_hours} ч допустимо от 0 до {maximum} смен в день")
