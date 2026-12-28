import secrets
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Booking,
    Branch,
    Customer,
    CustomerAccount,
    Institution,
    Provider,
    ProviderService,
    Service,
    WaitlistEntry,
)
from app.schemas import WaitlistCreate
from app.services.booking_service import (
    create_booking,
    find_slots,
    get_or_create_customer,
    normalize_phone,
)


OFFER_LIFETIME = timedelta(hours=2)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def join_waitlist(db: Session, payload: WaitlistCreate) -> WaitlistEntry:
    institution = db.get(Institution, payload.institution_id)
    branch = db.get(Branch, payload.branch_id)
    service = db.get(Service, payload.service_id)
    if (
        institution is None
        or branch is None
        or service is None
        or branch.institution_id != institution.id
        or service.institution_id != institution.id
        or not branch.active
        or not service.active
    ):
        raise HTTPException(status_code=404, detail="Institution, branch, or active service not found.")
    if payload.preferred_date < datetime.now(ZoneInfo(branch.timezone)).date():
        raise HTTPException(status_code=422, detail="Preferred date must be today or later.")
    provider = None
    if payload.provider_id is not None:
        provider = db.get(Provider, payload.provider_id)
        if provider is None or provider.branch_id != branch.id or not provider.active:
            raise HTTPException(status_code=422, detail="Provider is not available at this branch.")
        if db.scalar(
            select(ProviderService.id).where(
                ProviderService.provider_id == provider.id,
                ProviderService.service_id == service.id,
            )
        ) is None:
            raise HTTPException(status_code=422, detail="Provider does not offer this service.")
    customer = get_or_create_customer(db, institution.id, payload.customer)
    existing = db.scalar(
        select(WaitlistEntry).where(
            WaitlistEntry.customer_id == customer.id,
            WaitlistEntry.service_id == service.id,
            WaitlistEntry.branch_id == branch.id,
            WaitlistEntry.preferred_date == payload.preferred_date,
            WaitlistEntry.status.in_(("waiting", "offered")),
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="Customer is already on this waitlist.")
    entry = WaitlistEntry(
        institution_id=institution.id,
        branch_id=branch.id,
        service_id=service.id,
        provider_id=provider.id if provider else None,
        customer_id=customer.id,
        preferred_date=payload.preferred_date,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def offer_next_waitlisted_customer(
    db: Session, booking: Booking
) -> WaitlistEntry | None:
    db.scalar(
        select(Branch).where(Branch.id == booking.branch_id).with_for_update()
    )
    local_time = _as_utc(booking.appointment_at).astimezone(
        ZoneInfo(booking.branch.timezone)
    )
    now = datetime.now(timezone.utc)
    expired_offers = db.scalars(
        select(WaitlistEntry)
        .where(
            WaitlistEntry.provider_id == booking.provider_id,
            WaitlistEntry.offered_appointment_at == booking.appointment_at,
            WaitlistEntry.status == "offered",
            WaitlistEntry.offer_expires_at <= now,
        )
        .with_for_update()
    )
    for expired_offer in expired_offers:
        expired_offer.status = "expired"
    active_offer = db.scalar(
        select(WaitlistEntry.id).where(
            WaitlistEntry.provider_id == booking.provider_id,
            WaitlistEntry.offered_appointment_at == booking.appointment_at,
            WaitlistEntry.status == "offered",
            WaitlistEntry.offer_expires_at > now,
        )
    )
    if active_offer is not None:
        db.commit()
        return None

    entry = db.scalar(
        select(WaitlistEntry)
        .join(Customer, WaitlistEntry.customer_id == Customer.id)
        .where(
            WaitlistEntry.institution_id == booking.institution_id,
            WaitlistEntry.branch_id == booking.branch_id,
            WaitlistEntry.service_id == booking.service_id,
            WaitlistEntry.preferred_date == local_time.date(),
            WaitlistEntry.status == "waiting",
            Customer.whatsapp_consent.is_(True),
            (WaitlistEntry.provider_id.is_(None))
            | (WaitlistEntry.provider_id == booking.provider_id),
        )
        .order_by(WaitlistEntry.created_at, WaitlistEntry.id)
        .with_for_update()
    )
    if entry is None:
        db.commit()
        return None
    candidate_providers = (
        [db.get(Provider, entry.provider_id)]
        if entry.provider_id is not None
        else list(
            db.scalars(
                select(Provider)
                .join(ProviderService, ProviderService.provider_id == Provider.id)
                .where(
                    Provider.branch_id == booking.branch_id,
                    ProviderService.service_id == booking.service_id,
                    Provider.active.is_(True),
                )
                .order_by(Provider.id)
            )
        )
    )
    provider = next(
        (
            candidate
            for candidate in candidate_providers
            if candidate is not None
            and any(
                _as_utc(slot["appointment_at"]) == _as_utc(booking.appointment_at)
                for slot in find_slots(
                    db,
                    branch_id=booking.branch_id,
                    service_id=booking.service_id,
                    provider_id=candidate.id,
                    day=local_time.date(),
                )
            )
        ),
        None,
    )
    if provider is None:
        entry.status = "waiting"
        db.commit()
        return None
    entry.provider_id = provider.id
    entry.status = "offered"
    entry.offer_token = secrets.token_urlsafe(36)
    entry.offered_appointment_at = booking.appointment_at
    entry.offer_expires_at = datetime.now(timezone.utc) + OFFER_LIFETIME
    db.commit()
    return entry


def offer_waitlist_for_high_risk_booking(
    db: Session, booking: Booking
) -> WaitlistEntry | None:
    institution = db.get(Institution, booking.institution_id)
    if (
        institution is None
        or not institution.allow_overbooking
        or booking.status != "confirmed"
        or booking.risk_score < institution.overbooking_risk_threshold
    ):
        return None
    return offer_next_waitlisted_customer(db, booking)


def offer_waitlist_for_high_risk_bookings_on_date(
    db: Session, entry: WaitlistEntry
) -> WaitlistEntry | None:
    institution = db.get(Institution, entry.institution_id)
    if institution is None or not institution.allow_overbooking:
        return None

    zone = ZoneInfo(entry.branch.timezone)
    day_start = datetime.combine(entry.preferred_date, time.min, tzinfo=zone).astimezone(
        timezone.utc
    )
    day_end = datetime.combine(
        entry.preferred_date + timedelta(days=1), time.min, tzinfo=zone
    ).astimezone(timezone.utc)
    bookings = db.scalars(
        select(Booking)
        .where(
            Booking.institution_id == entry.institution_id,
            Booking.branch_id == entry.branch_id,
            Booking.service_id == entry.service_id,
            Booking.status == "confirmed",
            Booking.risk_score >= institution.overbooking_risk_threshold,
            Booking.appointment_at >= day_start,
            Booking.appointment_at < day_end,
        )
        .order_by(Booking.risk_score.desc(), Booking.appointment_at, Booking.id)
    )
    for booking in bookings:
        if entry.provider_id is not None and booking.provider_id != entry.provider_id:
            continue
        offered_entry = offer_next_waitlisted_customer(db, booking)
        if offered_entry is not None:
            return offered_entry
        offered_entry = db.scalar(
            select(WaitlistEntry.id).where(
                WaitlistEntry.provider_id == booking.provider_id,
                WaitlistEntry.offered_appointment_at == booking.appointment_at,
                WaitlistEntry.status == "offered",
                WaitlistEntry.offer_expires_at > datetime.now(timezone.utc),
            )
        )
        if offered_entry is not None:
            return None
    return None


def accept_waitlist_offer(
    db: Session, token: str, *, account_id: int | None = None
) -> Booking:
    entry = db.scalar(
        select(WaitlistEntry)
        .where(WaitlistEntry.offer_token == token)
        .with_for_update()
    )
    if entry is None or entry.status != "offered":
        raise HTTPException(status_code=404, detail="Waitlist offer not found or already used.")
    expires_at = entry.offer_expires_at
    if expires_at is None:
        raise HTTPException(status_code=409, detail="Waitlist offer is no longer valid.")
    expires_at = _as_utc(expires_at)
    if expires_at <= datetime.now(timezone.utc):
        entry.status = "expired"
        db.commit()
        raise HTTPException(status_code=410, detail="Waitlist offer has expired.")
    if entry.offered_appointment_at is None:
        raise HTTPException(status_code=409, detail="Waitlist offer has no reserved appointment.")
    customer = entry.customer
    account = db.get(CustomerAccount, account_id)
    if account is None or account.phone != normalize_phone(customer.phone):
        raise HTTPException(
            status_code=403,
            detail="This waitlist offer belongs to another customer account.",
        )
    from app.schemas import BookingCreate, CustomerInput

    payload = BookingCreate(
        institution_id=entry.institution_id,
        branch_id=entry.branch_id,
        service_id=entry.service_id,
        provider_id=entry.provider_id,
        customer=CustomerInput(
            name=customer.name,
            phone=customer.phone,
            preferred_language=customer.preferred_language,
            whatsapp_consent=customer.whatsapp_consent,
        ),
        appointment_at=_as_utc(entry.offered_appointment_at),
    )
    booking = create_booking(db, payload, account_id=account_id)
    entry.status = "fulfilled"
    db.commit()
    return booking


def list_waitlist(
    db: Session,
    *,
    institution_id: int,
    branch_id: int | None = None,
    status: str | None = None,
    limit: int = 100,
) -> list[WaitlistEntry]:
    statement = select(WaitlistEntry).where(WaitlistEntry.institution_id == institution_id)
    if branch_id is not None:
        statement = statement.where(WaitlistEntry.branch_id == branch_id)
    if status is not None:
        statement = statement.where(WaitlistEntry.status == status)
    else:
        statement = statement.where(WaitlistEntry.status.in_(("waiting", "offered", "contacted")))
    return list(
        db.scalars(statement.order_by(WaitlistEntry.created_at).limit(limit))
    )


def set_waitlist_status(db: Session, entry_id: int, status: str) -> WaitlistEntry:
    entry = db.get(WaitlistEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Waitlist entry not found.")
    entry.status = status
    db.commit()
    db.refresh(entry)
    return entry
