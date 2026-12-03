"""Отчёт 1С «Выпуск ГП» по периодам, номенклатуре и этапам."""

import re
from calendar import monthrange
from math import isclose
from pathlib import Path

import pandas as pd

from app.importers.common import ReportFormatError, clean, find_row, read_raw, to_date, to_float

HEADERS = ("Период", "Номенклатура", "Распоряжение", "Количество")
STAGE_NUMBER = re.compile(r"(КЛ\d{2}-[\d.]+)\s+от\s+")


def parse_gp_output(path: Path | str) -> pd.DataFrame:
    raw = read_raw(path)
    head = find_row(
        raw,
        lambda row: all(h in row for h in HEADERS[1:]) and ("Период" in row or "Дата выпуска" in row),
        "Период (или Дата выпуска), Номенклатура, Распоряжение, Количество",
    )
    header = [clean(v) for v in raw.iloc[head]]
    date_header = "Дата выпуска" if "Дата выпуска" in header else "Период"
    cols = [header.index(h) for h in (date_header, *HEADERS[1:])]
    rows = []
    total = None
    for cells in raw.iloc[head + 1 :].itertuples(index=False, name=None):
        period, name, order, qty = (cells[i] for i in cols)
        name, order = clean(name), clean(order)
        if (clean(period) or "").lower() == "итого":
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
