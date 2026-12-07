"""Подстановка ручных норм в справочник линий для текущего расчёта."""

from dataclasses import replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LineSettings
from app.reference.lines import LINE_BY_CODE, LineSpec


def load_line_specs(session: Session) -> dict[str, LineSpec]:
    lines = LINE_BY_CODE.copy()
    for settings in session.scalars(select(LineSettings)):
        if settings.line_code in lines:
            lines[settings.line_code] = replace(
                lines[settings.line_code],
                capacity=settings.capacity,
                setters=settings.setters,
                workers=settings.workers,
                min_batch_override=settings.min_batch_override,
            )
    return lines
