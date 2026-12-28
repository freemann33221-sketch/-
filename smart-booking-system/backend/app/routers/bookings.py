from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Booking, CustomerAccount
from app.schemas import (
    BookingCreate,
    BookingDetails,
    BookingStatusUpdate,
    PublicBookingRead,
    PublicCancellationRead,
    SlotRead,
)
from app.services import booking_service, waitlist_service
from app.services.account_auth import current_customer_account
from app.services.predictor_engine import predict_upcoming_risks
from app.services.security import require_admin_key

router = APIRouter(prefix="/bookings", tags=["bookings"])


def _public_booking(booking: Booking):
    return {
        "id": booking.id,
        "public_token": booking.public_token,
        "appointment_at": booking.appointment_at,
        "status": booking.status,
        "timezone": booking.branch.timezone,
        "service_name": booking.service.name,
        "provider_name": booking.provider.name,
        "branch_name": booking.branch.name,
    }


@router.get("/slots", response_model=list[SlotRead])
def get_slots(
    branch_id: int,
    service_id: int,
    provider_id: int,
    day: date,
    db: Session = Depends(get_db),
):
    return booking_service.find_slots(
        db,
        branch_id=branch_id,
        service_id=service_id,
        provider_id=provider_id,
        day=day,
    )


@router.post(
    "", response_model=PublicBookingRead, status_code=status.HTTP_201_CREATED
)
def post_booking(
    payload: BookingCreate,
    db: Session = Depends(get_db),
    account: CustomerAccount = Depends(current_customer_account),
):
    if not account.phone:
        raise HTTPException(
            status_code=409,
            detail="Add a phone number to your account before booking.",
        )
    payload = payload.model_copy(
        update={
            "customer": payload.customer.model_copy(
                update={"name": account.name, "phone": account.phone}
            )
        }
    )
    booking = booking_service.create_booking(
        db, payload, account_id=account.id
    )
    waitlist_service.offer_waitlist_for_high_risk_booking(db, booking)
    return _public_booking(booking)


@router.get("/public/{token}", response_model=PublicBookingRead)
def get_public_booking(token: str, db: Session = Depends(get_db)):
    booking = booking_service.get_booking_by_public_token(db, token)
    return _public_booking(booking)


@router.post(
    "/public/{token}/cancel",
    response_model=PublicCancellationRead,
)
def cancel_public_booking(
    token: str,
    db: Session = Depends(get_db),
):
    booking = booking_service.get_booking_by_public_token(db, token)
    if booking.status != "confirmed":
        raise HTTPException(status_code=409, detail="Only confirmed appointments can be cancelled.")
    booking.status = "cancelled"
    db.commit()
    offer = waitlist_service.offer_next_waitlisted_customer(db, booking)
    return PublicCancellationRead(
        status="cancelled",
        waitlist_offer_created=offer is not None,
    )


@router.get(
    "",
    response_model=list[BookingDetails],
    dependencies=[Depends(require_admin_key)],
)
def get_bookings(
    institution_id: int,
    branch_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    upcoming_only: bool = False,
    db: Session = Depends(get_db),
):
    if from_date and to_date and to_date < from_date:
        raise HTTPException(status_code=422, detail="to_date must be on or after from_date.")
    bookings = booking_service.list_bookings(
        db,
        institution_id=institution_id,
        branch_id=branch_id,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
        upcoming_only=upcoming_only,
    )
    details = [booking_service.get_booking_details(db, item) for item in bookings]
    if upcoming_only:
        predictions = predict_upcoming_risks(
            db,
            institution_id,
            [booking for booking in bookings if booking.status == "confirmed"],
        )
        for item in details:
            prediction = predictions.get(item["id"])
            if prediction is not None:
                item["risk_score"] = prediction.score
                item["risk_model"] = prediction.model_name
    return details


@router.patch(
    "/{booking_id}/status",
    response_model=BookingDetails,
    dependencies=[Depends(require_admin_key)],
)
def patch_booking_status(
    booking_id: int,
    payload: BookingStatusUpdate,
    db: Session = Depends(get_db),
):
    previous = db.get(Booking, booking_id)
    if previous is None:
        raise HTTPException(status_code=404, detail="Booking not found.")
    was_confirmed = previous.status == "confirmed"
    booking = booking_service.set_booking_status(db, booking_id, payload.status)
    if was_confirmed and payload.status == "cancelled":
        waitlist_service.offer_next_waitlisted_customer(db, booking)
    return booking_service.get_booking_details(db, booking)
