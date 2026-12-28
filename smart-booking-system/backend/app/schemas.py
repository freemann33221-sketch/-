from datetime import date, datetime, time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class WorkingHourInput(BaseModel):
    weekday: Annotated[int, Field(ge=0, le=6)]
    opens_at: time | None = None
    closes_at: time | None = None
    enabled: bool = False
    slot_interval_minutes: Annotated[int, Field(ge=5, le=120)] = 15

    @model_validator(mode="after")
    def validate_enabled_hours(self):
        if self.enabled and (
            self.opens_at is None
            or self.closes_at is None
            or self.opens_at >= self.closes_at
        ):
            raise ValueError("Enabled hours need an opening time before closing time.")
        return self


class InstitutionCreate(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=160)]
    timezone: Annotated[str, Field(min_length=1, max_length=80)] = "Asia/Damascus"
    currency: Annotated[str, Field(min_length=3, max_length=3)] = "SYP"
    allow_overbooking: bool = False
    max_overbook_per_slot: Annotated[int, Field(ge=0, le=3)] = 0
    overbooking_risk_threshold: Annotated[float, Field(ge=0, le=1)] = 0.75

    @model_validator(mode="after")
    def prevent_overbooking_without_limit(self):
        if self.allow_overbooking and self.max_overbook_per_slot < 1:
            raise ValueError("Enabled overbooking must allow at least one extra booking.")
        return self


class InstitutionPolicyUpdate(BaseModel):
    allow_overbooking: bool
    max_overbook_per_slot: Annotated[int, Field(ge=0, le=3)]
    overbooking_risk_threshold: Annotated[float, Field(ge=0, le=1)] = 0.75

    @model_validator(mode="after")
    def require_limit_when_enabled(self):
        if self.allow_overbooking and self.max_overbook_per_slot < 1:
            raise ValueError("Enabled overbooking must allow at least one extra booking.")
        return self


class InstitutionRead(ORMModel):
    id: int
    name: str
    timezone: str
    currency: str
    allow_overbooking: bool
    max_overbook_per_slot: int
    overbooking_risk_threshold: float


class BranchCreate(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    address: Annotated[str, Field(max_length=300)] = ""
    timezone: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    working_hours: list[WorkingHourInput] = Field(default_factory=list, max_length=7)


class BranchRead(ORMModel):
    id: int
    institution_id: int
    name: str
    address: str
    timezone: str
    active: bool


class ServiceCreate(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    duration_minutes: Annotated[int, Field(ge=5, le=480)]
    price: Annotated[float, Field(ge=0)] = 0


class ServiceRead(ORMModel):
    id: int
    institution_id: int
    name: str
    duration_minutes: int
    price: float
    active: bool


class ProviderCreate(BaseModel):
    branch_id: int
    name: Annotated[str, Field(min_length=2, max_length=120)]
    specialty: Annotated[str, Field(min_length=2, max_length=120)]
    service_ids: list[int] = Field(min_length=1, max_length=100)
    working_hours: list[WorkingHourInput] = Field(default_factory=list, max_length=7)


class ProviderRead(ORMModel):
    id: int
    institution_id: int
    branch_id: int
    name: str
    specialty: str
    active: bool


class WaitlistDetails(BaseModel):
    id: int
    institution_id: int
    branch_id: int
    service_id: int
    service_name: str
    provider_id: int | None
    customer_id: int
    customer_name: str
    phone: str
    whatsapp_consent: bool
    preferred_date: date
    status: str
    offer_token: str | None
    branch_timezone: str
    offer_expires_at: datetime | None
    offered_appointment_at: datetime | None
    created_at: datetime


class CustomerInput(BaseModel):
    name: Annotated[str, Field(min_length=2, max_length=120)]
    phone: Annotated[str, Field(min_length=5, max_length=40)]
    preferred_language: Literal["ar", "en"] = "ar"
    whatsapp_consent: bool = False


class CustomerAccountRegister(BaseModel):
    username: Annotated[str, Field(min_length=3, max_length=40, pattern=r"^[\w.-]+$")]
    name: Annotated[str, Field(min_length=2, max_length=120)]
    phone: Annotated[str, Field(min_length=5, max_length=40)]
    password: Annotated[str, Field(min_length=10, max_length=128)]

    @field_validator("username", "name", mode="before")
    @classmethod
    def strip_account_labels(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class CustomerAccountLogin(BaseModel):
    username: Annotated[str, Field(min_length=3, max_length=40)]
    password: Annotated[str, Field(min_length=1, max_length=128)]


class CustomerAccountPhoneUpdate(BaseModel):
    phone: Annotated[str, Field(min_length=5, max_length=40)]


class CustomerAccountAuthRead(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    username: str
    name: str
    phone: str | None


class CustomerAccountBookingRead(BaseModel):
    id: int
    appointment_at: datetime
    status: str
    timezone: str
    service_name: str
    provider_name: str
    branch_name: str


class CustomerAccountDashboardRead(BaseModel):
    username: str
    name: str
    phone: str | None
    bookings: list[CustomerAccountBookingRead]


class BookingCreate(BaseModel):
    institution_id: int
    branch_id: int
    service_id: int
    provider_id: int
    customer: CustomerInput
    appointment_at: datetime

    @model_validator(mode="after")
    def appointment_must_be_timezone_aware(self):
        if self.appointment_at.tzinfo is None or self.appointment_at.utcoffset() is None:
            raise ValueError("appointment_at must include a timezone offset.")
        return self


class BookingRead(ORMModel):
    id: int
    institution_id: int
    branch_id: int
    service_id: int
    provider_id: int
    customer_id: int
    public_token: str
    appointment_at: datetime
    status: str
    whatsapp_consent: bool
    risk_score: float
    risk_model: str
    overbooked: bool
    created_at: datetime


class PublicBookingRead(BaseModel):
    id: int
    public_token: str
    appointment_at: datetime
    status: str
    timezone: str
    service_name: str
    provider_name: str
    branch_name: str


class PublicCancellationRead(BaseModel):
    status: str
    waitlist_offer_created: bool


class BookingDetails(BaseModel):
    id: int
    institution_id: int
    branch_id: int
    service_id: int
    service_name: str
    provider_id: int
    provider_name: str
    customer_id: int
    customer_name: str
    phone: str
    appointment_at: datetime
    branch_timezone: str
    status: str
    whatsapp_consent: bool
    risk_score: float
    risk_model: str
    overbooked: bool


class BookingStatusUpdate(BaseModel):
    status: Literal["confirmed", "attended", "no_show", "cancelled"]


class BookingCancellation(BaseModel):
    public_token: Annotated[str, Field(min_length=32, max_length=90)]


class WaitlistCreate(BaseModel):
    institution_id: int
    branch_id: int
    service_id: int
    provider_id: int | None = None
    customer: CustomerInput
    preferred_date: date


class WaitlistStatusUpdate(BaseModel):
    status: Literal["waiting", "contacted", "cancelled"]


class WaitlistRead(ORMModel):
    id: int
    institution_id: int
    branch_id: int
    service_id: int
    provider_id: int | None
    customer_id: int
    preferred_date: date
    status: str
    offer_expires_at: datetime | None
    offered_appointment_at: datetime | None
    created_at: datetime


class SlotRead(BaseModel):
    appointment_at: datetime
    available: bool
    overbook_available: bool = False


class DailyAnalytics(BaseModel):
    day: date
    bookings: int
    attended: int
    no_shows: int
    cancellations: int
    confirmed: int
    revenue: float


class AnalyticsSummary(BaseModel):
    from_date: date
    to_date: date
    total_bookings: int
    attended: int
    no_shows: int
    cancellations: int
    no_show_rate: float
    revenue: float
    daily: list[DailyAnalytics]


class NotificationRead(ORMModel):
    id: int
    customer_id: int | None
    booking_id: int | None
    waitlist_id: int | None
    channel: str
    template_name: str
    language_code: str
    status: str
    provider_message_id: str | None
    error_message: str | None
    sent_at: datetime | None
    created_at: datetime


class WhatsAppContactSettingsRead(BaseModel):
    phone_country_code: str
