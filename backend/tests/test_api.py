import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.db import Base, get_session
from app.main import app


@pytest.fixture()
def client():
    # одна in-memory БД на все запросы
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with TestSession() as s:
            yield s

    app.dependency_overrides[get_session] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_catalogue_latest_snapshot_and_complete_card(client):
    from datetime import date

    assert client.get("/api/reference/items").json() == {"snapshot": None, "items": []}
    assert client.get("/api/reference/items/999").status_code == 404
    with next(app.dependency_overrides[get_session]()) as session:
        old = models.ImportSnapshot(source="folder")
        latest = models.ImportSnapshot(source="upload", files={"items": "actual_items.xlsx"})
        session.add_all([old, latest])
        session.flush()

        def item(snapshot_id, **extra):
            return models.Item(
                snapshot_id=snapshot_id,
                name="Product",
                abc="A",
                mass_g=50,
                line_group="BBL",
                in_scope=True,
                spec="Spec",
                **extra,
            )

        session.add(item(old.id))
        current = item(
            latest.id,
            gtin="04600000000001",
            purpose="Purpose",
            printed_material="Box",
            min_series=1000,
            max_series=10000,
            stm=True,
        )
        excluded = models.Item(
            snapshot_id=latest.id, name="Excluded", abc="C", mass_g=10, in_scope=False
        )
        session.add_all([current, excluded])
        session.add_all(
            [
                models.SpecLine(
                    snapshot_id=sid, spec="Spec", version=1, component="Material",
                    qty_per_1000=qty, is_effective=True,
                )
                for sid, qty in [(old.id, 99), (latest.id, 1050)]
            ]
        )
        session.add_all(
            [
                models.SalesPlanRow(
                    snapshot_id=sid, item="Product", name="Product",
                    month=date(2027, 1, 1), qty=qty, amount=0, source="Plan",
                )
                for sid, qty in [(old.id, 99), (latest.id, 5000)]
            ]
        )
        session.add(
            models.ImportIssue(
                snapshot_id=latest.id, item="Product", severity="warning",
                area="specs", message="Check specification",
            )
        )
        session.commit()
        item_id, excluded_id, snapshot_id = current.id, excluded.id, latest.id

    catalogue = client.get("/api/reference/items").raise_for_status().json()
    assert catalogue["snapshot"]["id"] == snapshot_id
    assert [row["name"] for row in catalogue["items"]] == ["Excluded", "Product"]
    row = catalogue["items"][1]
    assert (row["gtin"], row["mass_g"], row["printed_material"]) == ("04600000000001", 50, "Box")
    assert (row["min_series"], row["max_series"], row["stm"]) == (1000, 10000, True)
    detail = client.get(f"/api/reference/items/{item_id}").raise_for_status().json()
    assert detail["item"] == row
    assert [r["qty_per_1000"] for r in detail["specification"]] == [1050]
    assert [r["qty"] for r in detail["sales"]] == [5000]
    assert len(detail["issues"]) == 1
    assert detail["stock"] == detail["lots"] == detail["orders"] == detail["releases"] == []
    empty = client.get(f"/api/reference/items/{excluded_id}").raise_for_status().json()
    assert not empty["specification"] and not empty["item"]["in_scope"]


def test_catalogue_imported_data(client, data_dir):
    snapshot = client.post("/api/imports/from-folder").raise_for_status().json()
    catalogue = client.get("/api/reference/items").raise_for_status().json()
    assert catalogue["snapshot"]["id"] == snapshot["id"]
    assert len(catalogue["items"]) == snapshot["summary"]["items_total"]
    item = next(row for row in catalogue["items"] if row["spec"])
    detail = client.get(f"/api/reference/items/{item['id']}").raise_for_status().json()
    assert detail["item"] == item
    assert detail["specification"]
    assert all(row["spec"] == item["spec"] for row in detail["specification"])


def test_lines(client):
    lines = client.get("/api/reference/lines").json()
    assert len(lines) == 17
    bbl = next(line for line in lines if line["code"] == "BBL-1")
    assert bbl["per_hour"] == pytest.approx(2160.38, abs=0.01)


def test_line_settings_update_calendar_and_schedule(client):
    from contextlib import contextmanager

    from app.reference.lines import GROUP_BBL

    with contextmanager(app.dependency_overrides[get_session])() as session:
        session.add(models.ScheduleTask(
            number="НОРМА-1", item="ГП", line_group=GROUP_BBL, qty=1000,
            line_code="BBL-1", line_source="manual", line_locked=True,
        ))
        session.commit()

    settings = {"capacity": 8000, "setters": 2, "workers": 4, "min_batch_override": 1200}
    line = client.put("/api/reference/lines/BBL-1", json=settings).raise_for_status().json()
    assert (line["per_hour"], line["min_batch"], line["customized"]) == (1000, 1200, True)
    calendar = client.get("/api/calendars", params={"month": "2026-12"}).raise_for_status().json()
    grid_line = next(row for row in calendar["lines"] if row["line_code"] == "BBL-1")
    assert (grid_line["setters"], grid_line["workers"]) == (2, 4)
    gantt = client.get("/api/schedule").raise_for_status().json()
    assert next(row for row in gantt["lines"] if row["code"] == "BBL-1")["per_hour"] == 1000
    task = next(task for task in gantt["tasks"] if task["number"] == "НОРМА-1")
    assert task["hours"] == 1 + int(task["changeover"])

    assert client.put("/api/reference/lines/Rotoplex-1", json=settings).status_code == 422
    reset = client.delete("/api/reference/lines/BBL-1").raise_for_status().json()
    assert reset["capacity"] == 17283 and not reset["customized"]


def test_line_settings_update_stage2_minimum_batch(client, data_dir):
    from app.reference.lines import GROUP_BBL, lines_in_group

    snapshot = client.post("/api/imports/from-folder").raise_for_status().json()
    for spec in lines_in_group(GROUP_BBL):
        body = {"capacity": spec.capacity, "setters": spec.setters, "workers": spec.workers, "min_batch_override": 100_000}
        client.put(f"/api/reference/lines/{spec.code}", json=body).raise_for_status()
    run = client.post(
        "/api/planning/stage2", json={"snapshot_id": snapshot["id"], "horizon_months": 2, "calc_date": "2026-12-07"}
    ).raise_for_status().json()
    batches = [row["min_batch"] for row in run["lines"] if row["line_group"] == GROUP_BBL]
    assert batches and min(batches) == 100_000


def test_import_from_folder_and_read_back(client, data_dir):
    snap = client.post("/api/imports/from-folder").json()
    assert snap["summary"]["items_in_scope"] > 100
    assert client.get("/api/imports").json()[0]["id"] == snap["id"]

    issues = client.get(f"/api/imports/{snap['id']}/issues").json()
    order = {"error": 0, "warning": 1, "info": 2}
    assert [order[i["severity"]] for i in issues] == sorted(order[i["severity"]] for i in issues)
    items = client.get(f"/api/imports/{snap['id']}/items").json()
    assert len(items) == snap["summary"]["items_total"]


def test_upload(client, data_dir):
    files = [
        ("files", (p.name, p.read_bytes(), "application/octet-stream"))
        for p in sorted(data_dir.glob("*.xlsx"))
    ]
    snap = client.post("/api/imports/upload", files=files).json()
    assert snap["source"] == "upload"
    assert snap["files"]["gp_movements"] == "Приход-расход ГП.xlsx"
    assert snap["summary"]["orders_stage2"] > 0


def test_unknown_snapshot(client):
    assert client.get("/api/imports/999").status_code == 404


def test_stage2_run_and_export(client, data_dir):
    client.post("/api/imports/from-folder")
    run = client.post("/api/planning/stage2", json={"horizon_months": 3, "calc_date": "2026-11-17"}).json()
    assert run["summary"]["items"] > 100
    assert len(run["lines"]) == run["summary"]["items"] + run["summary"]["stm_items"]
    assert run["summary"]["stm_items"] == sum(1 for r in run["lines"] if r["stm"])
    assert client.get("/api/planning/runs").json()[0]["id"] == run["id"]
    xlsx = client.get(f"/api/planning/runs/{run['id']}/export")
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"


def test_stage2_without_snapshot(client):
    assert client.post("/api/planning/stage2", json={"horizon_months": 3}).status_code == 404


def test_calendars_and_gantt(client, data_dir):
    client.post("/api/imports/from-folder")
    client.post("/api/planning/stage2", json={"horizon_months": 3})
    grid = client.get("/api/calendars", params={"month": "2026-11"}).json()
    assert len(grid["days"]) == 30 and any(line["line_code"] == "BBL-1" for line in grid["lines"])

    sync = client.post("/api/schedule/sync").json()
    assert sync["added"] == sync["total"] == sync["tasks"] > 0
    tl = client.get("/api/schedule").json()
    task = next(
        t for t in tl["tasks"] if t["line_code"] and t["line_group"] == "Линия ББЛ" and t["status"] != "Начат"
    )
    assert tl["off"] and "load" not in tl
    # остаток к выпуску; начатые в 1С этапы стоят на линии из 1С и идут первыми
    assert all(t["qty"] == t["qty_plan"] - t["qty_done"] for t in tl["tasks"])
    started = [t for t in tl["tasks"] if t["status"] == "Начат"]
    assert started and all(t["line_locked"] for t in started)
    assert all(t["line_1c"] for t in tl["tasks"])
    bbl = sorted(
        (t for t in tl["tasks"] if t["line_code"] == "BBL-1" and t["start"]), key=lambda t: t["start"]
    )
    statuses = [t["status"] for t in bbl]
    assert statuses == sorted(statuses, key=lambda s: s != "Начат")

    # выбор линии закрепляет линию, время считается автоматически
    other = "BBL-1" if task["line_code"] != "BBL-1" else "BBL-2"
    r = client.patch(f"/api/schedule/tasks/{task['id']}", json={"line_code": other, "pin_line": True})
    assert r.status_code == 200
    moved = next(t for t in client.get("/api/schedule").json()["tasks"] if t["id"] == task["id"])
    assert moved["line_code"] == other and moved["line_locked"]
    # на линию другой группы — нельзя
    bad = client.patch(f"/api/schedule/tasks/{task['id']}", json={"line_code": "IMA C51", "pin_line": True})
    assert bad.status_code == 422
    # начатый этап не двигается
    run = started[0]
    assert client.patch(f"/api/schedule/tasks/{run['id']}", json={"pin_line": False}).status_code == 422
    assert (
        client.put("/api/schedule/queues", json={"queues": {run["line_code"]: [run["id"]]}}).status_code
        == 422
    )

    # ручная очередь линии: переставляем два незапущенных заказа местами
    tasks = client.get("/api/schedule").json()["tasks"]
    line = next(
        code
        for code in {t["line_code"] for t in tasks}
        if sum(1 for t in tasks if t["line_code"] == code and t["status"] != "Начат") >= 2
    )
    queue = sorted(
        (t for t in tasks if t["line_code"] == line and t["status"] != "Начат"), key=lambda t: t["start"]
    )
    new_order = [queue[1]["id"], queue[0]["id"]] + [t["id"] for t in queue[2:]]
    assert client.put("/api/schedule/queues", json={"queues": {line: new_order}}).status_code == 200
    tasks = client.get("/api/schedule").json()["tasks"]
    on_line = sorted((t for t in tasks if t["line_code"] == line), key=lambda t: t["start"])
    assert [t["id"] for t in on_line if t["status"] != "Начат"][:2] == new_order[:2]
    assert [t["status"] == "Начат" for t in on_line] == sorted(
        (t["status"] == "Начат" for t in on_line), reverse=True
    )  # начатые — впереди
    assert all(t["seq"] == i for i, t in enumerate(t for t in on_line if t["status"] != "Начат"))
    assert client.delete(f"/api/schedule/queues/{line}").status_code == 200
    tasks = client.get("/api/schedule").json()["tasks"]
    assert all(t["seq"] is None for t in tasks)

    # календарь: шаблон 24/7 и правка дня
    assert (
        client.put(
            "/api/calendars/template",
            json={"line_code": "BBL-1", "month": "2026-11", "mode": "24/7", "shifts": 3},
        ).status_code
        == 200
    )
    change = {"changes": [{"line_code": "BBL-2", "day": "2026-11-21", "shifts": 2, "reason": "аврал"}]}
    assert client.put("/api/calendars/days", json=change).status_code == 200
    grid = client.get("/api/calendars", params={"month": "2026-11"}).json()
    bbl2 = next(line for line in grid["lines"] if line["line_code"] == "BBL-2")
    day = next(d for d in bbl2["days"] if d["day"] == "2026-11-21")
    assert day["shifts"] == 2 and day["manual"] and day["reason"] == "аврал"
    assert (
        client.delete("/api/calendars/month", params={"month": "2026-11", "line_code": "BBL-2"}).status_code
        == 200
    )


def test_sync_without_snapshot(client):
    assert client.post("/api/schedule/sync").status_code == 404


def test_warehouse_roles(client, data_dir):
    from app.reference.warehouses import DEFAULT_ROLES

    client.post("/api/imports/from-folder")
    data = client.get("/api/warehouses").json()
    roles = {w["warehouse"]: w for w in data["warehouses"]}
    # роли по умолчанию — из справочника, для складов из отчёта и для известных, которых сейчас нет
    for name, w in roles.items():
        assert w["role"] == DEFAULT_ROLES.get(name, "ignore")
    mat = "Материальный склад"
    assert roles[mat]["role"] == "materials"
    run1 = client.post("/api/planning/stage2", json={"horizon_months": 3}).json()
    assert mat in run1["summary"]["warehouses"]["materials"]

    assert client.put("/api/warehouses", json={"warehouse": mat, "role": "ignore"}).status_code == 200
    w = next(x for x in client.get("/api/warehouses").json()["warehouses"] if x["warehouse"] == mat)
    assert w["role"] == "ignore" and w["manual"]
    run2 = client.post("/api/planning/stage2", json={"horizon_months": 3}).json()
    assert mat not in run2["summary"]["warehouses"].get("materials", [])

    client.put("/api/warehouses", json={"warehouse": mat, "role": None})
    w = next(x for x in client.get("/api/warehouses").json()["warehouses"] if x["warehouse"] == mat)
    assert w["role"] == "materials" and not w["manual"]
    assert client.put("/api/warehouses", json={"warehouse": "X", "role": "nonsense"}).status_code == 422


def test_capacity_summary(client):
    from datetime import date, timedelta

    from app.planning.calendar import workdays_in_month

    nxt = (date.today().replace(day=1) + timedelta(days=32)).replace(day=1)
    data = client.get("/api/calendars/capacity", params={"month": f"{nxt:%Y-%m}", "months": 2}).json()
    assert data["months"][0] == nxt.isoformat() and len(data["months"]) == 2
    bbl = next(g for g in data["groups"] if g["group"] == "Линия ББЛ")
    assert bbl["unit"] == "шт" and len(bbl["lines"]) == 3
    # по умолчанию 5/2, одна смена (8 ч) на трёх линиях; 17 283 шт за смену на линию
    days = workdays_in_month(nxt)
    assert bbl["months"][0]["hours"] == days * 8 * 3 and bbl["months"][0]["output"] == days * 3 * 17283
    assert bbl["total"] == sum(m["output"] for m in bbl["months"])
    assert any(g["unit"] == "кг" for g in data["groups"])


def test_calendar_templates_are_independent_by_month(client):
    from contextlib import contextmanager
    from datetime import date

    from app.reference.lines import GROUP_BBL, LINE_BY_CODE
    from app.services.schedule import capacity

    with contextmanager(app.dependency_overrides[get_session])() as session:
        session.add(models.LineTemplate(line_code="BBL-1", mode="5/2", shifts=2))
        session.commit()

    def line(month):
        response = client.get("/api/calendars", params={"month": month}).raise_for_status()
        return next(row for row in response.json()["lines"] if row["line_code"] == "BBL-1")

    edit = {"line_code": "BBL-1", "mode": "24/7", "shifts": 3}
    assert client.put("/api/calendars/template", json=edit).status_code == 422
    before = line("2026-12")
    client.put("/api/calendars/template", json={**edit, "month": "2027-01"}).raise_for_status()
    january = line("2027-01")
    assert (january["mode"], january["template_shifts"], january["hours"]) == ("24/7", 3, 31 * 24)
    assert line("2026-12") == before
    assert line("2027-02")["template_shifts"] == 2

    edit["shifts"] = 1
    client.put("/api/calendars/template", json={**edit, "month": "2026-12"}).raise_for_status()
    assert line("2027-01") == january
    assert line("2026-12")["hours"] == 31 * 8
    with contextmanager(app.dependency_overrides[get_session])() as session:
        groups = capacity(session, date(2026, 12, 1), months=2, today=date(2026, 12, 1))["groups"]
        bbl = next(group for group in groups if group["group"] == GROUP_BBL)
    for cell, month in zip(bbl["months"], ("2026-12", "2027-01"), strict=True):
        rows = client.get("/api/calendars", params={"month": month}).raise_for_status().json()["lines"]
        hours = sum(row["hours"] for row in rows if row["group"] == GROUP_BBL)
        assert cell["hours"] == hours
        assert cell["output"] == round(hours * LINE_BY_CODE["BBL-1"].per_hour)

    day = {"line_code": "BBL-1", "day": "2027-01-01", "shifts": 0}
    client.put("/api/calendars/days", json={"changes": [day]}).raise_for_status()
    assert line("2027-01")["days"][0]["shifts"] == 0
    client.delete("/api/calendars/month", params={"month": "2027-01"}).raise_for_status()
    assert line("2027-01") == january


def test_calendar_12_hour_shifts(client):
    month = "2027-01"
    code = "IMA C21.2"
    template = {"line_code": code, "month": month, "mode": "24/7", "shifts": 2, "shift_hours": 12}
    client.put("/api/calendars/template", json=template).raise_for_status()
    grid = client.get("/api/calendars", params={"month": month}).raise_for_status().json()
    line = next(row for row in grid["lines"] if row["line_code"] == code)
    assert (line["shift_hours"], line["hours"]) == (12, 31 * 24)

    def downtime(day):
        response = client.get("/api/schedule", params={"from": day, "to": day}).raise_for_status()
        return [(row["start"], row["end"]) for row in response.json()["off"] if row["line_code"] == code]

    assert downtime("2027-01-01") == [("2027-01-01T00:00:00", "2027-01-01T07:00:00")]
    assert not downtime("2027-01-02")
    manual = {"line_code": code, "day": "2027-01-02", "shifts": 3}
    assert client.put("/api/calendars/days", json={"changes": [manual]}).status_code == 422
    manual["shifts"] = 1
    client.put("/api/calendars/days", json={"changes": [manual]}).raise_for_status()
    assert downtime("2027-01-02") == [("2027-01-02T19:00:00", "2027-01-03T00:00:00")]
    assert downtime("2027-01-03") == [("2027-01-03T00:00:00", "2027-01-03T07:00:00")]


def test_calendar_production_progress(client):
    from contextlib import contextmanager
    from datetime import date, datetime

    from app.reference.lines import GROUP_BBL, LINE_BY_CODE

    with contextmanager(app.dependency_overrides[get_session])() as session:
        snapshot = models.ImportSnapshot(
            source="folder",
            files={"gp_output": "Выпуск ГП.xlsx"},
            created_at=datetime(2026, 12, 3, 6),
            summary={
                "production_period": ["2026-01-01", "2026-12-31"],
                "receipt_period": ["2026-12-01", "2026-12-03"],
            },
        )
        session.add(snapshot)
        session.flush()
        session.add_all(
            [
                models.ProductionOutput(
                    snapshot_id=snapshot.id,
                    production_date=date(2026, 12, day),
                    line_group=GROUP_BBL,
                    qty_done=qty,
                    qty_received=qty / 2,
                )
                for day, qty in [(2, 20_000), (3, 50_000)]
            ]
        )
        session.commit()

    changed = client.put(
        "/api/calendars/days", json={"changes": [{"line_code": "BBL-1", "day": "2026-12-02", "shifts": 2}]}
    )
    assert changed.status_code == 200
    calendar = client.get("/api/calendars", params={"month": "2026-12"}).json()
    line = next(row for row in calendar["lines"] if row["line_code"] == "BBL-1")
    assert line["days"][1]["shifts"] == 2
    assert (line["workers"], line["setters"]) == (3, 1)

    params = {"as_of": "2026-12-02"}
    progress = client.get("/api/calendars/progress", params=params).json()
    bbl = next(row for row in progress["groups"] if row["group"] == GROUP_BBL)
    assert progress["status"] == "complete"
    assert bbl["plan"] == 7 * LINE_BY_CODE["BBL-1"].capacity
    assert bbl["actual"] == 20_000 and bbl["additional_shifts"] == 6
    assert bbl["received"] == 10_000
    assert all(row["actual"] is None for row in progress["groups"] if row["stage"] == 1)

    same_day = client.get("/api/calendars/progress", params={"as_of": "2026-12-03"}).json()
    assert same_day["status"] == "complete" and same_day["fact_through"] == "2026-12-03"
    assert same_day["report_total"] == 70_000

    later = client.get("/api/calendars/progress", params={"as_of": "2026-12-04"}).json()
    assert later["status"] == "partial" and later["fact_through"] == "2026-12-03"
    assert all(row["additional_shifts"] is None for row in later["groups"])


def test_calendar_daily_output(client, data_dir):
    from contextlib import contextmanager
    from datetime import date, datetime, time, timedelta

    from app.importers.gp_output import parse_gp_output

    report = parse_gp_output(data_dir / "Выпуск ГП.xlsx")
    assert not report.attrs["monthly"]
    imported = client.post("/api/imports/from-folder").raise_for_status().json()
    cutoff = date(2026, 12, 2)
    with contextmanager(app.dependency_overrides[get_session])() as session:
        snapshot = session.get(models.ImportSnapshot, imported["id"])
        snapshot.created_at = datetime.combine(cutoff + timedelta(days=1), time.min)
        session.commit()

    progress = client.get("/api/calendars/progress", params={"as_of": cutoff.isoformat()}).json()
    assert progress["status"] == "complete" and progress["fact_through"] == cutoff.isoformat()
    assert progress["report_total"] == report.loc[report["production_date"] <= cutoff, "qty_done"].sum()
    assert progress["report_total"] < report["qty_done"].sum()
    same_day = client.get("/api/calendars/progress", params={"as_of": "2026-12-03"}).json()
    assert same_day["status"] == "complete" and same_day["report_total"] == report["qty_done"].sum()


def test_line_from_1c_by_default(client, data_dir):
    from app.reference.lines import LINE_BY_CODE, line_from_1c

    client.post("/api/imports/from-folder")
    client.post("/api/planning/stage2", json={"horizon_months": 3})
    client.post("/api/schedule/sync")
    tasks = client.get("/api/schedule").json()["tasks"]
    for t in tasks:  # каждый заказ — на линии из 1С
        code = line_from_1c(t["line_1c"])
        if code and LINE_BY_CODE[code].stage == 2:
            assert (t["line_code"], t["line_locked"], t["line_source"]) == (code, True, "1c"), t["number"]

    t = next(t for t in tasks if t["status"] != "Начат" and t["line_group"] == "Линия ББЛ")
    other = next(c for c in ("BBL-1", "BBL-2", "BBL-3") if c != t["line_code"])
    client.patch(f"/api/schedule/tasks/{t['id']}", json={"line_code": other, "pin_line": True})
    client.post("/api/schedule/sync")  # ручной выбор не затирается загрузкой из 1С
    moved = next(x for x in client.get("/api/schedule").json()["tasks"] if x["id"] == t["id"])
    assert (moved["line_code"], moved["line_source"]) == (other, "manual")

    client.patch(f"/api/schedule/tasks/{t['id']}", json={"pin_line": False})
    auto = next(x for x in client.get("/api/schedule").json()["tasks"] if x["id"] == t["id"])
    assert auto["line_source"] == "auto" and not auto["line_locked"]

    client.patch(f"/api/schedule/tasks/{t['id']}", json={"from_1c": True})
    back = next(x for x in client.get("/api/schedule").json()["tasks"] if x["id"] == t["id"])
    assert (back["line_code"], back["line_source"]) == (t["line_code"], "1c")


def test_shelf_life_analysis(client, data_dir):
    assert client.get("/api/shelf-life").status_code == 404  # нет снимка
    client.post("/api/imports/from-folder")
    data = client.get("/api/shelf-life", params={"threshold_pct": 70, "fulfillment_pct": 100}).json()
    s = data["summary"]
    assert s["items"] > 0 and s["lots"] > 0 and s["stock"] > 0
    assert len(data["months"]) >= 12 and data["detail"] is None
    item = data["items"][0]["item"]
    detail = client.get("/api/shelf-life", params={"item": item}).json()["detail"]
    assert detail["item"] == item and detail["points"] and detail["lots"]
    # чем ниже выполнение плана, тем больше неликвида
    low = client.get("/api/shelf-life", params={"fulfillment_pct": 50, "replenish": False}).json()["summary"]
    full = client.get("/api/shelf-life", params={"fulfillment_pct": 100, "replenish": False}).json()[
        "summary"
    ]
    assert low["illiquid_forecast"] >= full["illiquid_forecast"]
    # СТМ в анализ не входит; розлив — по переключателю
    names = [i["item"] for i in data["items"]]
    assert not any("Будь здоров" in n for n in names)
    assert all(
        a["illiquid_total"] >= b["illiquid_total"]
        for a, b in zip(data["items"], data["items"][1:], strict=False)
    )
    bottling = [i["item"] for i in data["items"] if i["bottling"]]
    assert any("Стоматофит" in n for n in bottling) and s["items_bottling"] == len(bottling)
    off = client.get("/api/shelf-life", params={"bottling": False}).json()
    assert not any(i["bottling"] for i in off["items"]) and off["summary"]["stock"] < s["stock"]


def test_gp_movement_reconciliation_in_stage2_and_shelf_life(client, data_dir, monkeypatch):
    from datetime import date

    from app.api import imports
    from app.importers.loader import import_folder

    today = date(2026, 11, 30)
    monkeypatch.setattr(imports, "import_folder", lambda folder: import_folder(folder, today=today))
    client.post("/api/imports/from-folder").raise_for_status()
    sold = 'Фп Детский травяной чай "ФармаЦветик® для иммунитета" 20х1,5 г'
    sampled = "Фп Ольха соплодия 20х1,5г"
    partial = "Эрва шерстистая трава 30г"

    with next(app.dependency_overrides[get_session]()) as session:
        session.add(models.ScheduleTask(number="КЛ00-1755.1.1", item=sold, qty=615))
        session.commit()

    run = client.post("/api/planning/stage2", json={"calc_date": today.isoformat(), "horizon_months": 3})
    run.raise_for_status()
    lines = {row["item"]: row for row in run.json()["lines"]}
    assert lines[sold]["gp_in_transit"] == 0
    assert lines[sampled]["gp_in_transit"] == 0
    assert lines[partial]["gp_in_transit"] == 700

    def lots(item):
        response = client.get(
            "/api/shelf-life", params={"item": item, "calc_date": today, "replenish": False}
        )
        response.raise_for_status()
        return response.json()["detail"]["lots"]

    assert not any(lot["source"] == "заказ" for lot in lots(sold))
    assert not any(lot["series"] == "1241126 · не оприходовано" for lot in lots(sampled))
    assert any(lot["series"] == "501126 · не оприходовано" and lot["qty"] == 700 for lot in lots(partial))


def test_import_skips_excel_lock_file(client, data_dir, tmp_path, monkeypatch):
    """Открытая в Excel книга оставляет рядом «~$…» — он не должен ломать загрузку."""
    import shutil

    from app.config import settings

    for f in data_dir.glob("*.xlsx"):
        shutil.copy(f, tmp_path / f.name)
    (tmp_path / "~$Список активных заказов 2 ступень.xlsx").write_bytes(b"\x0bAndrey\x00\x00")
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    assert client.post("/api/imports/from-folder").status_code == 200
    (tmp_path / "Остатки по складам.xlsx").write_bytes(b"not an excel file")
    r = client.post("/api/imports/from-folder")
    assert r.status_code == 422 and "Остатки по складам.xlsx" in r.json()["detail"]


def test_print_order_year_boundary(client, data_dir):
    client.post("/api/imports/from-folder").raise_for_status()
    order = client.get("/api/planning/print-order?calc_date=2026-11-25&months=3").json()
    assert order["target"] == "2027-01-01"
    assert order["months"] == ["2026-12-01", "2027-01-01", "2027-02-01"]
    assert not order["missing_months"]
    assert {r["group"] for r in order["rows"]} == {"Пачки", "Конверты", "Ярлыки", "Вкладыши"}
    assert any(r["demand"] > r["stock"] for r in order["rows"])
    for row in order["rows"]:
        assert len(row["monthly"]) == 3
        assert sum(row["monthly"]) == pytest.approx(row["demand"], abs=0.00001)


def test_print_order_finished_goods(client, data_dir):
    snapshot = client.post("/api/imports/from-folder").json()
    params = {"calc_date": snapshot["created_at"][:10]}
    url = "/api/planning/print-order"
    base = {r["key"]: r["stock"] for r in client.get(url, params=params).json()["rows"]}
    rows = client.get(url, params={**params, "include_gp": True}).json()["rows"]
    assert any(r["gp_stock"] > 0 for r in rows)
    for r in rows:
        assert r["stock"] == pytest.approx(base[r["key"]] + r["gp_stock"])
        if r["group"] == "Вкладыши":
            assert r["gp_stock"] == 0
    assert {"Пачки", "Ярлыки", "Конверты"} == {r["group"] for r in rows if r["gp_stock"] > 0}
    assert not any("будь здоров" in r["name"].lower() for r in rows)
