"""Ведомость «Приход-расход ГП» по складам, сериям и регистраторам."""

import re
from datetime import datetime
from math import isclose
from pathlib import Path

import pandas as pd

from app.importers.common import ReportFormatError, clean, find_row, norm_name, read_raw, to_date, to_float

_HEADERS = ("Номенклатура", "Серия", "Начальный остаток", "Приход", "Расход", "Конечный остаток")
_PERIOD = re.compile(r"Период:\s*(\d{2}\.\d{2}\.\d{4})\s*[-–—]\s*(\d{2}\.\d{2}\.\d{4})")
_DOCUMENT = re.compile(r" от (\d{2}\.\d{2}\.\d{4} \d{1,2}:\d{2}:\d{2})$")


def parse_gp_movements(path: Path | str) -> pd.DataFrame:
    raw = read_raw(path)
    head = find_row(raw, lambda row: all(h in row for h in _HEADERS), "Номенклатура, Серия, Приход, Расход")
    header = [clean(v) for v in raw.iloc[head]]
    cols = [header.index(h) for h in _HEADERS]
    period = _PERIOD.search(" ".join(clean(v) or "" for v in raw.iloc[:head].to_numpy().flat))
    start, end = (to_date(v) for v in period.groups()) if period else (None, None)
    if not start or not end or end < start:
        raise ReportFormatError("Не найден период ведомости")
    if clean(raw.iat[head + 1, 0]) != "Регистратор":
        raise ReportFormatError("Включите детализацию по регистратору")

    warehouse = name = series = None
    rows = []
    totals = None

    def check_totals():
        if totals is not None and not all(
            isclose(a, b, abs_tol=1e-6) for a, b in zip(totals, actual, strict=True)
        ):
            raise ReportFormatError(f"Движения по строкам не сходятся с итогом: {warehouse}, серия {series}")

    for values in raw.iloc[head + 2 :].itertuples(index=False, name=None):
        label = clean(values[0])
        name_value, series_value, opening, incoming, outgoing, closing = (values[i] for i in cols)
        if label == "Итого":
            break
        if clean(name_value):
            check_totals()
            name = norm_name(clean(name_value))
            series = (clean(series_value) or "").split(",", 1)[0].strip()
            if not warehouse or not series:
                raise ReportFormatError("В ведомости отсутствует склад или серия номенклатуры")
            start_qty = to_float(opening)
            totals = [to_float(incoming), to_float(outgoing), to_float(closing)]
            actual = [0.0, 0.0, start_qty]
            rows.append((name, series, warehouse, None, None, start_qty, 0.0, 0.0))
        elif label:
            document = _DOCUMENT.search(label)
            if document and name:
                when = datetime.strptime(document[1], "%d.%m.%Y %H:%M:%S")
                qty_in, qty_out = to_float(incoming), to_float(outgoing)
                actual[0] += qty_in
                actual[1] += qty_out
                actual[2] += qty_in - qty_out
                rows.append((name, series, warehouse, when, label, 0.0, qty_in, qty_out))
            elif label.startswith("Склад "):
                check_totals()
                totals = None
                warehouse, name, series = label, None, None
            else:
                raise ReportFormatError(f"Не распознана строка ведомости: {label}")

    check_totals()
    result = pd.DataFrame(
        rows,
        columns=["name_key", "series", "warehouse", "when", "document", "opening", "incoming", "outgoing"],
    )
    result.attrs.update(start=start, end=end)
    return result
