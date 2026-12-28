from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Branch, Institution, Provider, ProviderService, ProviderWorkingHour, Service, WorkingHour
from app.schemas import (
    BranchCreate,
    InstitutionCreate,
    InstitutionPolicyUpdate,
    ServiceCreate,
    WorkingHourInput,
)

DEFAULT_WORKING_HOURS = (
    (0, time(9), time(17)),
    (1, time(9), time(17)),
    (2, time(9), time(17)),
    (3, time(9), time(17)),
    (5, time(9), time(13)),
    (6, time(9), time(17)),
)


def validate_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unknown timezone. Supply a valid IANA timezone.",
        ) from error
    return name


def _validate_working_hours(hours: list[WorkingHourInput]) -> None:
    if len({item.weekday for item in hours}) != len(hours):
        raise HTTPException(status_code=422, detail="A weekday may only be specified once.")


def _default_hours() -> list[WorkingHour]:
    return [
        WorkingHour(
            weekday=weekday,
            opens_at=opens,
            closes_at=closes,
            enabled=True,
            slot_interval_minutes=15,
        )
        for weekday, opens, closes in DEFAULT_WORKING_HOURS
    ] + [
        WorkingHour(weekday=weekday, enabled=False)
        for weekday in range(7)
        if weekday not in {day for day, _, _ in DEFAULT_WORKING_HOURS}
    ]


def create_institution(db: Session, payload: InstitutionCreate) -> Institution:
    validate_timezone(payload.timezone)
    institution = Institution(**payload.model_dump())
    db.add(institution)
    db.flush()
    db.commit()
    db.refresh(institution)
    return institution


def list_institutions(db: Session) -> list[Institution]:
    return list(db.scalars(select(Institution).order_by(Institution.name)))


def update_booking_policy(
    db: Session, institution_id: int, payload: InstitutionPolicyUpdate
) -> Institution:
    institution = db.get(Institution, institution_id)
    if institution is None:
        raise HTTPException(status_code=404, detail="Institution not found.")
    institution.allow_overbooking = payload.allow_overbooking
    institution.max_overbook_per_slot = payload.max_overbook_per_slot
    institution.overbooking_risk_threshold = payload.overbooking_risk_threshold
    db.commit()
    db.refresh(institution)
    return institution


def create_branch(
    db: Session, institution_id: int, payload: BranchCreate
) -> Branch:
    institution = db.get(Institution, institution_id)
    if institution is None:
        raise HTTPException(status_code=404, detail="Institution not found.")
    _validate_working_hours(payload.working_hours)
    timezone = validate_timezone(payload.timezone or institution.timezone)
    branch = Branch(
        institution_id=institution_id,
        name=payload.name,
        address=payload.address,
        timezone=timezone,
        working_hours=[
            WorkingHour(**item.model_dump()) for item in payload.working_hours
        ]
        if payload.working_hours
        else _default_hours(),
    )
    db.add(branch)
    db.commit()
    db.refresh(branch)
    return branch


def list_branches(db: Session, institution_id: int) -> list[Branch]:
    return list(
        db.scalars(
            select(Branch)
            .where(Branch.institution_id == institution_id, Branch.active.is_(True))
            .order_by(Branch.name)
        )
    )


def update_branch_hours(
    db: Session, branch_id: int, hours: list[WorkingHourInput]
) -> list[WorkingHour]:
    branch = db.get(Branch, branch_id)
    if branch is None:
        raise HTTPException(status_code=404, detail="Branch not found.")
    _validate_working_hours(hours)
    if {item.weekday for item in hours} != set(range(7)):
        raise HTTPException(
            status_code=422,
            detail="Provide an entry for every weekday, including closed days.",
        )
    for item in hours:
        current = db.scalar(
            select(WorkingHour).where(
                WorkingHour.branch_id == branch_id,
                WorkingHour.weekday == item.weekday,
            )
        )
        if current is None:
            current = WorkingHour(branch_id=branch_id, weekday=item.weekday)
            db.add(current)
        current.opens_at = item.opens_at
        current.closes_at = item.closes_at
        current.enabled = item.enabled
        current.slot_interval_minutes = item.slot_interval_minutes
    db.commit()
    return list(
        db.scalars(
            select(WorkingHour)
            .where(WorkingHour.branch_id == branch_id)
            .order_by(WorkingHour.weekday)
        )
    )


def create_service(
    db: Session, institution_id: int, payload: ServiceCreate
) -> Service:
    if db.get(Institution, institution_id) is None:
        raise HTTPException(status_code=404, detail="Institution not found.")
    service = Service(institution_id=institution_id, **payload.model_dump())
    db.add(service)
    db.commit()
    db.refresh(service)
    return service


def list_services(db: Session, institution_id: int) -> list[Service]:
    return list(
        db.scalars(
            select(Service)
            .where(Service.institution_id == institution_id, Service.active.is_(True))
            .order_by(Service.name)
        )
    )


def set_service_active(db: Session, service_id: int, active: bool) -> Service:
    service = db.get(Service, service_id)
    if service is None:
        raise HTTPException(status_code=404, detail="Service not found.")
    service.active = active
    db.commit()
    db.refresh(service)
    return service


def create_provider(
    db: Session, institution_id: int, payload
) -> Provider:
    branch = db.get(Branch, payload.branch_id)
    if branch is None or branch.institution_id != institution_id or not branch.active:
        raise HTTPException(status_code=404, detail="Active branch not found.")
    _validate_working_hours(payload.working_hours)
    service_ids = set(payload.service_ids)
    services = list(
        db.scalars(
            select(Service).where(
                Service.institution_id == institution_id,
                Service.active.is_(True),
                Service.id.in_(service_ids),
            )
        )
    )
    if len(services) != len(service_ids):
        raise HTTPException(status_code=422, detail="One or more service IDs are invalid.")
    provider = Provider(
        institution_id=institution_id,
        branch_id=payload.branch_id,
        name=payload.name,
        specialty=payload.specialty,
    )
    db.add(provider)
    db.flush()
    db.add_all(
        [ProviderService(provider_id=provider.id, service_id=service.id) for service in services]
    )
    schedule = payload.working_hours or [
        WorkingHourInput(
            weekday=weekday,
            opens_at=opens,
            closes_at=closes,
            enabled=True,
        )
        for weekday, opens, closes in DEFAULT_WORKING_HOURS
    ] + [
        WorkingHourInput(weekday=weekday, enabled=False)
        for weekday in range(7)
        if weekday not in {day for day, _, _ in DEFAULT_WORKING_HOURS}
    ]
    db.add_all(
        [
            ProviderWorkingHour(provider_id=provider.id, **item.model_dump())
            for item in schedule
        ]
    )
    db.commit()
    db.refresh(provider)
    return provider


def list_providers(
    db: Session, institution_id: int, branch_id: int | None = None
) -> list[Provider]:
    statement = select(Provider).where(
        Provider.institution_id == institution_id,
        Provider.active.is_(True),
    )
    if branch_id is not None:
        statement = statement.where(Provider.branch_id == branch_id)
    return list(db.scalars(statement.order_by(Provider.name)))


def set_provider_active(db: Session, provider_id: int, active: bool) -> Provider:
    provider = db.get(Provider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider not found.")
    provider.active = active
    db.commit()
    db.refresh(provider)
    return provider


def update_provider_hours(
    db: Session, provider_id: int, hours: list[WorkingHourInput]
) -> list[ProviderWorkingHour]:
    provider = db.get(Provider, provider_id)
    if provider is None:
        raise HTTPException(status_code=404, detail="Provider not found.")
    _validate_working_hours(hours)
    if {item.weekday for item in hours} != set(range(7)):
        raise HTTPException(
            status_code=422,
            detail="Provide an entry for every weekday, including closed days.",
        )
    existing = {
        item.weekday: item
        for item in db.scalars(
            select(ProviderWorkingHour).where(
                ProviderWorkingHour.provider_id == provider_id
            )
        )
    }
    for item in hours:
        current = existing.get(item.weekday)
        if current is None:
            current = ProviderWorkingHour(
                provider_id=provider_id, weekday=item.weekday
            )
            db.add(current)
        current.opens_at = item.opens_at
        current.closes_at = item.closes_at
        current.enabled = item.enabled
    db.commit()
    return list(
        db.scalars(
            select(ProviderWorkingHour)
            .where(ProviderWorkingHour.provider_id == provider_id)
            .order_by(ProviderWorkingHour.weekday)
        )
    )
