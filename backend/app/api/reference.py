from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app import models
from app.db import get_session
from app.models import LineSettings
from app.reference import lines as ref
from app.services.line_settings import load_line_specs
from app.services.schedule import replan

router = APIRouter(prefix="/api/reference", tags=["Справочники"])
SessionDep = Annotated[Session, Depends(get_session)]


def _record(row):
    return {c.name: getattr(row, c.name) for c in row.__table__.columns if c.name != "snapshot_id"}


@router.get("/items")
def get_catalogue(session: SessionDep):
    snapshot = session.scalar(select(models.ImportSnapshot).order_by(models.ImportSnapshot.id.desc()).limit(1))
    if snapshot is None:
        return {"snapshot": None, "items": []}
    rows = session.scalars(
        select(models.Item).where(models.Item.snapshot_id == snapshot.id).order_by(models.Item.name)
    ).all()
    return {
        "snapshot": {"id": snapshot.id, "created_at": snapshot.created_at, "files": snapshot.files},
        "items": [_record(row) for row in rows],
    }


@router.get("/items/{item_id}")
def get_catalogue_item(item_id: int, session: SessionDep):
    item = session.get(models.Item, item_id)
    if item is None:
        raise HTTPException(404, "Позиция не найдена")

    def related(model, condition, *order):
        query = select(model).where(model.snapshot_id == item.snapshot_id, condition).order_by(*order)
        return [_record(row) for row in session.scalars(query).all()]

    return {
        "item": _record(item),
        "specification": (
            related(
                models.SpecLine, models.SpecLine.spec == item.spec,
                models.SpecLine.version.desc(), models.SpecLine.id,
            )
            if item.spec else []
        ),
        "stock": related(
            models.StockRow, models.StockRow.item == item.name,
            models.StockRow.warehouse, models.StockRow.name,
        ),
        "lots": related(models.GpLot, models.GpLot.item == item.name, models.GpLot.expiry),
        "sales": related(
            models.SalesPlanRow, models.SalesPlanRow.item == item.name,
            models.SalesPlanRow.month, models.SalesPlanRow.source,
        ),
        "orders": related(
            models.ProductionOrder, models.ProductionOrder.item == item.name, models.ProductionOrder.number
        ),
        "releases": related(
            models.GpRelease, models.GpRelease.item == item.name, models.GpRelease.production_date
        ),
        "issues": related(models.ImportIssue, models.ImportIssue.item == item.name, models.ImportIssue.id),
    }


class LineOut(BaseModel):
    code: str
    stage: int
    group: str
    capacity: float
    unit: str
    per_hour: float
    min_batch: float | None
    setters: int
    workers: int
    note: str
    min_batch_override: int | None
    customized: bool


class LineSettingsIn(BaseModel):
    capacity: float = Field(ge=0.01, le=2_147_483_647, allow_inf_nan=False)
    setters: int = Field(ge=0, le=2_147_483_647)
    workers: int = Field(ge=0, le=2_147_483_647)
    min_batch_override: int | None = Field(default=None, gt=0, le=2_147_483_647)


def _line_out(line: ref.LineSpec) -> LineOut:
    return LineOut(
        **line.__dict__,
        per_hour=round(line.per_hour, 2),
        min_batch=round(line.min_batch, 2) if line.min_batch is not None else None,
        customized=line != ref.LINE_BY_CODE[line.code],
    )


@router.get("/lines", response_model=list[LineOut])
def get_lines(session: SessionDep):
    return [_line_out(line) for line in load_line_specs(session).values()]


@router.put("/lines/{code}", response_model=LineOut)
def put_line(code: str, body: LineSettingsIn, session: SessionDep):
    line = ref.LINE_BY_CODE.get(code)
    if line is None:
        raise HTTPException(404, "Линия не найдена")
    if line.stage != 2 and body.min_batch_override is not None:
        raise HTTPException(422, "Минимальная партия задаётся только для 2-й ступени")
    values = body.model_dump()
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = insert(LineSettings).values(line_code=code, **values)
    session.execute(statement.on_conflict_do_update(index_elements=["line_code"], set_=values))
    replan(session)
    return _line_out(load_line_specs(session)[code])


@router.delete("/lines/{code}", response_model=LineOut)
def reset_line(code: str, session: SessionDep):
    line = ref.LINE_BY_CODE.get(code)
    if line is None:
        raise HTTPException(404, "Линия не найдена")
    session.execute(delete(LineSettings).where(LineSettings.line_code == code))
    replan(session)
    return _line_out(line)


@router.get("/rules")
def get_rules():
    """Правила планирования, согласованные 16.11.2026."""
    return {
        "shift_hours": ref.SHIFT_HOURS,
        "max_shifts_per_day": ref.MAX_SHIFTS_PER_DAY,
        "changeover_hours": ref.CHANGEOVER_HOURS,
        "nfp_quarantine_workdays": ref.NFP_QUARANTINE_WORKDAYS,
        "gp_certification_days": ref.GP_CERTIFICATION_DAYS,
        "excluded_groups": sorted(ref.EXCLUDED_GROUPS),
    }
