from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CustomerAccount
from app.schemas import (
    PublicBookingRead,
    WaitlistCreate,
    WaitlistDetails,
    WaitlistRead,
    WaitlistStatusUpdate,
)
from app.services import waitlist_service
from app.services.account_auth import current_customer_account
from app.services.security import require_admin_key

router = APIRouter(prefix="/waitlist", tags=["waitlist"])


@router.post("", response_model=WaitlistRead, status_code=status.HTTP_201_CREATED)
def post_waitlist(
    payload: WaitlistCreate,
    db: Session = Depends(get_db),
):
    entry = waitlist_service.join_waitlist(db, payload)
    waitlist_service.offer_waitlist_for_high_risk_bookings_on_date(db, entry)
    return entry


@router.get(
    "", response_model=list[WaitlistDetails], dependencies=[Depends(require_admin_key)]
)
def get_waitlist(
    institution_id: int,
    branch_id: int | None = None,
    entry_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    if entry_status not in (None, "waiting", "offered", "contacted", "fulfilled", "cancelled", "expired"):
        raise HTTPException(status_code=422, detail="Unsupported waitlist status.")
    entries = waitlist_service.list_waitlist(
        db,
        institution_id=institution_id,
        branch_id=branch_id,
        status=entry_status,
        limit=limit,
    )
    return [
        {
            "id": entry.id,
            "institution_id": entry.institution_id,
            "branch_id": entry.branch_id,
            "service_id": entry.service_id,
            "service_name": entry.service.name,
            "provider_id": entry.provider_id,
            "customer_id": entry.customer_id,
            "customer_name": entry.customer.name,
            "phone": entry.customer.phone,
            "whatsapp_consent": entry.customer.whatsapp_consent,
            "preferred_date": entry.preferred_date,
            "status": entry.status,
            "offer_token": entry.offer_token,
            "branch_timezone": entry.branch.timezone,
            "offer_expires_at": entry.offer_expires_at,
            "offered_appointment_at": entry.offered_appointment_at,
            "created_at": entry.created_at,
        }
        for entry in entries
    ]


@router.post(
    "/offers/{token}/accept",
    response_model=PublicBookingRead,
)
def post_accept_offer(
    token: str,
    db: Session = Depends(get_db),
    account: CustomerAccount = Depends(current_customer_account),
):
    if not account.phone:
        raise HTTPException(
            status_code=409,
            detail="Add a phone number to your account before booking.",
        )
    booking = waitlist_service.accept_waitlist_offer(
        db, token, account_id=account.id
    )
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


@router.patch(
    "/{entry_id}/status",
    response_model=WaitlistRead,
    dependencies=[Depends(require_admin_key)],
)
def patch_waitlist_status(
    entry_id: int, payload: WaitlistStatusUpdate, db: Session = Depends(get_db)
):
    return waitlist_service.set_waitlist_status(db, entry_id, payload.status)
