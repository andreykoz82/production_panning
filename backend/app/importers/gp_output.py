"""Отчёт 1С «Выпуск ГП» по периодам, номенклатуре и этапам."""

import re
from calendar import monthrange
from math import isclose
from pathlib import Path

import pandas as pd

from app.importers.common import ReportFormatError, clean, find_row, read_raw, to_date, to_float

HEADERS = ("Номенклатура", "Распоряжение", "Количество")
DATE_HEADERS = ("Дата производства", "Дата выпуска", "Период")
STAGE_NUMBER = re.compile(r"(КЛ\d{2}-[\d.]+)\s+от\s+")


def parse_gp_output(path: Path | str) -> pd.DataFrame:
    raw = read_raw(path)
    head = find_row(
        raw,
        lambda row: all(h in row for h in HEADERS),
        "Номенклатура, Распоряжение, Количество",
    )
    header = [clean(v) for v in raw.iloc[head]]
    # В сгруппированном отчёте заголовок даты находится на второй строке шапки.
    next_header = [clean(v) for v in raw.iloc[head + 1]] if head + 1 < len(raw) else []
    split_header = any(h in next_header for h in DATE_HEADERS)
    if split_header:
        header = [
            lower if lower in DATE_HEADERS else upper or lower
            for upper, lower in zip(header, next_header, strict=True)
        ]
        head += 1
    date_header = next((h for h in DATE_HEADERS if h in header), None)
    if date_header is None:
        raise ReportFormatError("В отчёте «Выпуск ГП» отсутствует колонка даты производства")
    cols = [header.index(h) for h in (date_header, *HEADERS)]
    rows = []
    total = None
    for cells in raw.iloc[head + 1 :].itertuples(index=False, name=None):
        period, name, order, qty = (cells[i] for i in cols)
        name, order = clean(name), clean(order)
        if any((value or "").lower() == "итого" for value in (clean(period), name)):
            total = to_float(qty)
            break
        if not name and not clean(period) and not order and not clean(qty):
            continue
        day = to_date(period)
        if not day or not name:
            raise ReportFormatError("В строке выпуска ГП отсутствует период или номенклатура")
        stage = STAGE_NUMBER.search(order or "")
        rows.append((day, name, stage[1] if stage else None, to_float(qty)))

    if total is not None and not isclose(sum(row[3] for row in rows), total, abs_tol=1e-6):
        raise ReportFormatError("Сумма строк отчёта «Выпуск ГП» не сходится с итогом")
    result = pd.DataFrame(rows, columns=["production_date", "name", "number", "qty_done"])
    if rows:
        days = result["production_date"]
        result.attrs["monthly"] = date_header == "Период" and all(
            day.day == monthrange(day.year, day.month)[1] for day in days
        )
        result.attrs["period"] = [days.min().isoformat(), days.max().isoformat()]
    return result
