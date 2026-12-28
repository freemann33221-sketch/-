from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AccountBooking, Booking, CustomerAccount
from app.schemas import (
    CustomerAccountAuthRead,
    CustomerAccountBookingRead,
    CustomerAccountDashboardRead,
    CustomerAccountLogin,
    CustomerAccountPhoneUpdate,
    CustomerAccountRegister,
)
from app.services.account_auth import (
    TOKEN_LIFETIME_SECONDS,
    create_access_token,
    current_customer_account,
    hash_password,
    verify_login_password,
)
from app.services.booking_service import normalize_phone

router = APIRouter(prefix="/accounts", tags=["customer accounts"])


def _auth_response(account: CustomerAccount) -> CustomerAccountAuthRead:
    return CustomerAccountAuthRead(
        access_token=create_access_token(account.id),
        expires_in=TOKEN_LIFETIME_SECONDS,
        username=account.username,
        name=account.name,
        phone=account.phone,
    )


@router.post(
    "/register",
    response_model=CustomerAccountAuthRead,
    status_code=status.HTTP_201_CREATED,
)
def register_account(payload: CustomerAccountRegister, db: Session = Depends(get_db)):
    account = CustomerAccount(
        username=payload.username.strip().casefold(),
        name=payload.name.strip(),
        phone=normalize_phone(payload.phone),
        password_hash=hash_password(payload.password),
    )
    db.add(account)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That username is already in use.",
        ) from error
    db.refresh(account)
    return _auth_response(account)


@router.post("/login", response_model=CustomerAccountAuthRead)
def login_account(payload: CustomerAccountLogin, db: Session = Depends(get_db)):
    account = db.scalar(
        select(CustomerAccount).where(
            CustomerAccount.username == payload.username.strip().casefold()
        )
    )
    password_hash = account.password_hash if account is not None else None
    if not verify_login_password(payload.password, password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="The username or password is incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _auth_response(account)


@router.get("/me/bookings", response_model=CustomerAccountDashboardRead)
def get_account_bookings(
    account: CustomerAccount = Depends(current_customer_account),
    db: Session = Depends(get_db),
):
    return _account_dashboard(db, account)


@router.put("/me/phone", response_model=CustomerAccountDashboardRead)
def update_account_phone(
    payload: CustomerAccountPhoneUpdate,
    account: CustomerAccount = Depends(current_customer_account),
    db: Session = Depends(get_db),
):
    account.phone = normalize_phone(payload.phone)
    db.commit()
    db.refresh(account)
    return _account_dashboard(db, account)


def _account_dashboard(
    db: Session, account: CustomerAccount
) -> CustomerAccountDashboardRead:
    bookings = db.scalars(
        select(Booking)
        .join(AccountBooking, AccountBooking.booking_id == Booking.id)
        .where(AccountBooking.account_id == account.id)
        .order_by(Booking.appointment_at.desc())
    )
    return CustomerAccountDashboardRead(
        username=account.username,
        name=account.name,
        phone=account.phone,
        bookings=[
            CustomerAccountBookingRead(
                id=booking.id,
                appointment_at=booking.appointment_at,
                status=booking.status,
                timezone=booking.branch.timezone,
                service_name=booking.service.name,
                provider_name=booking.provider.name,
                branch_name=booking.branch.name,
            )
            for booking in bookings
        ],
    )
