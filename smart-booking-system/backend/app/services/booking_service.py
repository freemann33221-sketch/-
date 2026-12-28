import secrets
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AccountBooking,
    Booking,
    Branch,
    Customer,
    Institution,
    Provider,
    ProviderService,
    ProviderWorkingHour,
    Service,
    WorkingHour,
)
from app.schemas import BookingCreate, CustomerInput
from app.services.predictor_engine import RiskPrediction, predict_risk

ACTIVE_BOOKING_STATUSES = ("confirmed", "attended")


def normalize_phone(phone: str) -> str:
    digit_translation = str.maketrans(
        "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"
    )
    translated = phone.translate(digit_translation)
    normalized = "".join(char for char in translated if char.isdigit() or char == "+")
    if normalized.startswith("00"):
        normalized = "+" + normalized[2:]
    elif normalized.startswith("+"):
        pass
    elif normalized.startswith(settings.phone_country_code):
        normalized = "+" + normalized
    elif normalized.startswith("0"):
        normalized = f"+{settings.phone_country_code}{normalized[1:]}"
    else:
        normalized = f"+{settings.phone_country_code}{normalized}"
    return normalized


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)

def get_or_create_customer(
    db: Session, institution_id: int, details: CustomerInput
) -> Customer:
    phone = normalize_phone(details.phone)
    customer = db.scalar(
        select(Customer).where(
            Customer.institution_id == institution_id,
            Customer.phone == phone,
        )
    )
    if customer is None:
        customer = Customer(
            institution_id=institution_id,
            name=details.name,
            phone=phone,
            preferred_language=details.preferred_language,
            whatsapp_consent=details.whatsapp_consent,
        )
        db.add(customer)
        db.flush()
    else:
        customer.name = details.name
        customer.preferred_language = details.preferred_language
        customer.whatsapp_consent = details.whatsapp_consent
    return customer


def _provider_hours(
    db: Session, provider_id: int, weekday: int
) -> ProviderWorkingHour | None:
    return db.scalar(
        select(ProviderWorkingHour).where(
            ProviderWorkingHour.provider_id == provider_id,
            ProviderWorkingHour.weekday == weekday,
        )
    )


def _slot_overlaps(
    db: Session,
    *,
    institution: Institution,
    provider_id: int,
    service: Service,
    starts_at: datetime,
) -> tuple[list[Booking], bool]:
    ends_at = starts_at + timedelta(minutes=service.duration_minutes)
    existing = list(
        db.scalars(
            select(Booking)
            .where(
                Booking.institution_id == institution.id,
                Booking.provider_id == provider_id,
                Booking.status.in_(ACTIVE_BOOKING_STATUSES),
                Booking.appointment_at < ends_at,
            )
            .order_by(Booking.appointment_at)
        )
    )
    conflicts = [
        booking
        for booking in existing
        if _as_utc(booking.appointment_at)
        + timedelta(minutes=booking.service.duration_minutes)
        > starts_at
    ]
    overbook_allowed = bool(
        conflicts
        and institution.allow_overbooking
        and institution.max_overbook_per_slot > 0
        and len(conflicts) <= institution.max_overbook_per_slot
        and all(
            booking.appointment_at == starts_at
            and booking.status == "confirmed"
            and booking.risk_score >= institution.overbooking_risk_threshold
            for booking in conflicts
        )
    )
    return conflicts, overbook_allowed


def find_slots(
    db: Session, *, branch_id: int, service_id: int, provider_id: int, day: date
) -> list[dict]:
    branch = db.scalar(
        select(Branch).where(Branch.id == branch_id, Branch.active.is_(True))
    )
    service = db.scalar(
        select(Service).where(Service.id == service_id, Service.active.is_(True))
    )
    provider = db.scalar(
        select(Provider).where(
            Provider.id == provider_id,
            Provider.branch_id == branch_id,
            Provider.active.is_(True),
        )
    )
    if branch is None or service is None or provider is None:
        return []
    if service.institution_id != branch.institution_id:
        return []
    if db.scalar(
        select(ProviderService.id).where(
            ProviderService.provider_id == provider_id,
            ProviderService.service_id == service_id,
        )
    ) is None:
        return []
    try:
        zone = ZoneInfo(branch.timezone)
    except ZoneInfoNotFoundError as error:
        raise HTTPException(status_code=500, detail="Branch timezone configuration is invalid.") from error
    branch_hours = db.scalar(
        select(WorkingHour).where(
            WorkingHour.branch_id == branch_id,
            WorkingHour.weekday == day.weekday(),
            WorkingHour.enabled.is_(True),
        )
    )
    if branch_hours is None or branch_hours.opens_at is None or branch_hours.closes_at is None:
        return []
    provider_hours = _provider_hours(db, provider_id, day.weekday())
    if provider_hours is not None:
        if not provider_hours.enabled or provider_hours.opens_at is None or provider_hours.closes_at is None:
            return []
        opens_at = max(branch_hours.opens_at, provider_hours.opens_at)
        closes_at = min(branch_hours.closes_at, provider_hours.closes_at)
    else:
        opens_at, closes_at = branch_hours.opens_at, branch_hours.closes_at
    if opens_at >= closes_at:
        return []
    institution = db.get(Institution, branch.institution_id)
    if institution is None:
        return []
    now = datetime.now(zone)
    start = datetime.combine(day, opens_at, tzinfo=zone)
    end = datetime.combine(day, closes_at, tzinfo=zone)
    duration = timedelta(minutes=service.duration_minutes)
    interval = timedelta(minutes=branch_hours.slot_interval_minutes)
    available = []
    while start + duration <= end:
        if start > now:
            starts_utc = start.astimezone(timezone.utc)
            conflicts, overbook_allowed = _slot_overlaps(
                db,
                institution=institution,
                provider_id=provider_id,
                service=service,
                starts_at=starts_utc,
            )
            if not conflicts or overbook_allowed:
                available.append(
                    {
                        "appointment_at": start,
                        "available": not conflicts,
                        "overbook_available": bool(conflicts and overbook_allowed),
                    }
                )
        start += interval
    return available


def _validate_booking_relationships(
    db: Session, request: BookingCreate
) -> tuple[Institution, Branch, Service, Provider]:
    institution = db.get(Institution, request.institution_id)
    branch = db.get(Branch, request.branch_id)
    service = db.get(Service, request.service_id)
    provider = db.get(Provider, request.provider_id)
    if institution is None or branch is None or service is None or provider is None:
        raise HTTPException(status_code=404, detail="Institution, branch, service, or provider not found.")
    if (
        branch.institution_id != institution.id
        or service.institution_id != institution.id
        or provider.institution_id != institution.id
        or provider.branch_id != branch.id
        or not branch.active
        or not service.active
        or not provider.active
    ):
        raise HTTPException(status_code=422, detail="Booking selections do not belong together.")
    if db.scalar(
        select(ProviderService.id).where(
            ProviderService.provider_id == provider.id,
            ProviderService.service_id == service.id,
        )
    ) is None:
        raise HTTPException(status_code=422, detail="Provider does not offer this service.")
    return institution, branch, service, provider


def create_booking(
    db: Session, payload: BookingCreate, *, account_id: int | None = None
) -> Booking:
    institution, branch, service, provider = _validate_booking_relationships(db, payload)
    try:
        zone = ZoneInfo(branch.timezone)
    except ZoneInfoNotFoundError as error:
        raise HTTPException(status_code=500, detail="Branch timezone configuration is invalid.") from error
    local_appointment = payload.appointment_at.astimezone(zone)
    if local_appointment <= datetime.now(zone):
        raise HTTPException(status_code=422, detail="Appointment must be in the future.")

    # Lock the branch during the availability check to reduce double-booking races.
    db.scalar(select(Branch).where(Branch.id == branch.id).with_for_update())
    customer = get_or_create_customer(db, institution.id, payload.customer)
    prediction: RiskPrediction = predict_risk(
        db,
        institution.id,
        customer,
        local_appointment,
    )
    candidates = find_slots(
        db,
        branch_id=branch.id,
        service_id=service.id,
        provider_id=provider.id,
        day=local_appointment.date(),
    )
    appointment_utc = payload.appointment_at.astimezone(timezone.utc)
    candidate = next(
        (
            slot
            for slot in candidates
        if _as_utc(slot["appointment_at"]) == appointment_utc
        ),
        None,
    )
    if candidate is None:
        db.rollback()
        raise HTTPException(status_code=409, detail="Appointment slot is no longer available.")
    booking = Booking(
        institution_id=institution.id,
        branch_id=branch.id,
        service_id=service.id,
        provider_id=provider.id,
        customer_id=customer.id,
        public_token=secrets.token_urlsafe(36),
        appointment_at=appointment_utc,
        status="confirmed",
        risk_score=prediction.score,
        risk_model=prediction.model_name,
        overbooked=candidate["overbook_available"],
        whatsapp_consent=payload.customer.whatsapp_consent,
    )
    db.add(booking)
    db.flush()
    if account_id is not None:
        db.add(AccountBooking(account_id=account_id, booking_id=booking.id))
    db.commit()
    db.refresh(booking)
    return booking


def get_booking_details(db: Session, booking: Booking) -> dict:
    return {
        "id": booking.id,
        "institution_id": booking.institution_id,
        "branch_id": booking.branch_id,
        "service_id": booking.service_id,
        "service_name": booking.service.name,
        "provider_id": booking.provider_id,
        "provider_name": booking.provider.name,
        "customer_id": booking.customer_id,
        "customer_name": booking.customer.name,
        "phone": booking.customer.phone,
        "appointment_at": booking.appointment_at,
        "branch_timezone": booking.branch.timezone,
        "status": booking.status,
        "whatsapp_consent": booking.whatsapp_consent,
        "risk_score": booking.risk_score,
        "risk_model": booking.risk_model,
        "overbooked": booking.overbooked,
    }


def get_booking_by_public_token(db: Session, token: str) -> Booking:
    booking = db.scalar(select(Booking).where(Booking.public_token == token))
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found.")
    return booking


def list_bookings(
    db: Session,
    *,
    institution_id: int,
    branch_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = 100,
    upcoming_only: bool = False,
) -> list[Booking]:
    statement = select(Booking).where(Booking.institution_id == institution_id)
    if branch_id is not None:
        statement = statement.where(Booking.branch_id == branch_id)
    if upcoming_only:
        statement = statement.where(
            Booking.status.in_(("confirmed", "attended")),
            Booking.appointment_at >= datetime.now(timezone.utc),
        )
    if from_date is not None:
        statement = statement.where(
            Booking.appointment_at >= datetime.combine(from_date, time.min, tzinfo=timezone.utc)
        )
    if to_date is not None:
        statement = statement.where(
            Booking.appointment_at
            < datetime.combine(to_date + timedelta(days=1), time.min, tzinfo=timezone.utc)
        )
    order = Booking.appointment_at.asc() if upcoming_only else Booking.appointment_at.desc()
    return list(db.scalars(statement.order_by(order).limit(limit)))


def set_booking_status(db: Session, booking_id: int, status: str) -> Booking:
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found.")
    booking.status = status
    db.commit()
    db.refresh(booking)
    return booking
