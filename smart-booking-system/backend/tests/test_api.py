from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import (
    AccountBooking,
    Booking,
    Customer,
    CustomerAccount,
    Notification,
    Provider,
    WaitlistEntry,
)
from app.services import booking_service, demo_service
from app.services.predictor_engine import predict_risk, predict_upcoming_risks

from conftest import USE_MYSQL_TEST_DATABASE, future_appointment


def booking_payload(catalog, appointment_at=None, *, phone=None):
    return {
        **catalog,
        "customer": {
            "name": "ليان اختبار",
            "phone": phone or f"+963991{uuid4().int % 10000000:07d}",
            "preferred_language": "ar",
        },
        "appointment_at": appointment_at or future_appointment(),
    }


def test_health_and_public_catalog(client: TestClient, catalog):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/api/institutions").status_code == 200
    assert client.get(
        f"/api/institutions/{catalog['institution_id']}/branches"
    ).json()[0]["id"] == catalog["branch_id"]


def test_demo_seed_includes_specialists_and_is_idempotent(monkeypatch):
    monkeypatch.setattr(
        demo_service, "settings", replace(settings, demo_data_enabled=True)
    )
    db = SessionLocal()
    try:
        demo_service.seed_demo_data(db)
        demo_service.seed_demo_data(db)
        providers = list(db.scalars(select(Provider)))
    finally:
        db.close()

    assert {(provider.name, provider.specialty) for provider in providers} == {
        ("الطبيب المناوب", "طب عام"),
        ("د. أحمد الخطيب", "قلبية"),
        ("د. سارة العلي", "أذنية وأنف وحنجرة"),
    }


def test_upcoming_bookings_returns_nearest_ten_confirmed_or_attended(catalog):
    db = SessionLocal()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    customer = Customer(
        institution_id=catalog["institution_id"],
        name="عميل الاختبار",
        phone=f"+963991{uuid4().int % 10000000:07d}",
    )
    db.add(customer)
    db.flush()
    upcoming = [
        now + timedelta(days=day)
        for day in range(1, 13)
    ]
    db.add_all(
        [
            Booking(
                **{
                    key: catalog[key]
                    for key in ("institution_id", "branch_id", "service_id", "provider_id")
                },
                customer_id=customer.id,
                public_token=uuid4().hex,
                appointment_at=appointment_at,
                status="confirmed",
                risk_score=0.1,
                risk_model="test",
            )
            for appointment_at in upcoming
        ]
        + [
            Booking(
                **{
                    key: catalog[key]
                    for key in ("institution_id", "branch_id", "service_id", "provider_id")
                },
                customer_id=customer.id,
                public_token=uuid4().hex,
                appointment_at=now - timedelta(hours=1),
                status="confirmed",
                risk_score=0.1,
                risk_model="test",
            ),
            Booking(
                **{
                    key: catalog[key]
                    for key in ("institution_id", "branch_id", "service_id", "provider_id")
                },
                customer_id=customer.id,
                public_token=uuid4().hex,
                appointment_at=now + timedelta(hours=1),
                status="cancelled",
                risk_score=0.1,
                risk_model="test",
            ),
            Booking(
                **{
                    key: catalog[key]
                    for key in ("institution_id", "branch_id", "service_id", "provider_id")
                },
                customer_id=customer.id,
                public_token=uuid4().hex,
                appointment_at=now + timedelta(hours=2),
                status="attended",
                risk_score=0.1,
                risk_model="test",
            ),
        ]
    )
    db.commit()
    try:
        result = booking_service.list_bookings(
            db, institution_id=catalog["institution_id"], upcoming_only=True, limit=10
        )
    finally:
        db.close()

    assert len(result) == 10
    assert [booking.appointment_at for booking in result] == [
        now + timedelta(hours=2),
        *upcoming[:9],
    ]
    assert result[0].status == "attended"
    assert all(booking.status == "confirmed" for booking in result[1:])


def test_admin_upcoming_booking_risk_is_recalculated_without_persisting(client, catalog):
    db = SessionLocal()
    customer = Customer(
        institution_id=catalog["institution_id"],
        name="عميل التنبؤ",
        phone=f"+963991{uuid4().int % 10000000:07d}",
    )
    db.add(customer)
    db.flush()
    booking = Booking(
        **{
            key: catalog[key]
            for key in ("institution_id", "branch_id", "service_id", "provider_id")
        },
        customer_id=customer.id,
        public_token=uuid4().hex,
        appointment_at=datetime.now(timezone.utc) + timedelta(days=5),
        status="confirmed",
        risk_score=0.91,
        risk_model="booking-time prediction",
    )
    db.add(booking)
    db.commit()
    booking_id = booking.id
    db.close()

    response = client.get(
        "/api/bookings",
        params={
            "institution_id": catalog["institution_id"],
            "upcoming_only": True,
            "limit": 10,
        },
        headers={"X-Admin-Key": "test-admin-key"},
    )

    assert response.status_code == 200
    predicted = next(item for item in response.json() if item["id"] == booking_id)
    assert predicted["risk_model"].startswith("cold-start baseline (0 labeled visits)")
    assert predicted["risk_score"] != 0.91

    db = SessionLocal()
    stored = db.get(Booking, booking_id)
    assert stored is not None
    assert stored.risk_score == 0.91
    assert stored.risk_model == "booking-time prediction"
    db.close()


def test_customer_accounts_own_only_bookings_created_while_signed_in(
    client: TestClient, catalog
):
    missing_phone = client.post(
        "/api/accounts/register",
        json={
            "username": "patient-no-phone",
            "name": "ليان اختبار",
            "password": "a-strong-password",
        },
    )
    assert missing_phone.status_code == 422

    registration = client.post(
        "/api/accounts/register",
        json={
            "username": "patient-one",
            "name": "ليان اختبار",
            "phone": "+963991000001",
            "password": "a-strong-password",
        },
    )
    assert registration.status_code == 201, registration.text
    first_account = registration.json()
    assert first_account["token_type"] == "bearer"

    second_account = client.post(
        "/api/accounts/register",
        json={
            "username": "patient-two",
            "name": "مريض آخر",
            "phone": "+963991000002",
            "password": "another-strong-password",
        },
    ).json()
    duplicate = client.post(
        "/api/accounts/register",
        json={
            "username": "PATIENT-ONE",
            "name": "اسم مكرر",
            "phone": "+963991000001",
            "password": "a-strong-password",
        },
    )
    assert duplicate.status_code == 409

    first_booking = client.post(
        "/api/bookings",
        json=booking_payload(catalog, future_appointment(days_ahead=4, hour=10)),
        headers={"Authorization": f"Bearer {first_account['access_token']}"},
    )
    second_booking = client.post(
        "/api/bookings",
        json=booking_payload(
            catalog,
            future_appointment(days_ahead=4, hour=11),
            phone="+963999100002",
        ),
        headers={"Authorization": f"Bearer {second_account['access_token']}"},
    )
    assert first_booking.status_code == 201, first_booking.text
    assert second_booking.status_code == 201, second_booking.text

    assert client.get("/api/accounts/me/bookings").status_code == 401
    first_dashboard = client.get(
        "/api/accounts/me/bookings",
        headers={"Authorization": f"Bearer {first_account['access_token']}"},
    )
    assert first_dashboard.status_code == 200
    assert [item["id"] for item in first_dashboard.json()["bookings"]] == [
        first_booking.json()["id"]
    ]

    attended = client.patch(
        f"/api/bookings/{first_booking.json()['id']}/status",
        headers={"X-Admin-Key": "test-admin-key"},
        json={"status": "attended"},
    )
    no_show = client.patch(
        f"/api/bookings/{second_booking.json()['id']}/status",
        headers={"X-Admin-Key": "test-admin-key"},
        json={"status": "no_show"},
    )
    assert attended.status_code == 200
    assert no_show.status_code == 200
    attended_dashboard = client.get(
        "/api/accounts/me/bookings",
        headers={"Authorization": f"Bearer {first_account['access_token']}"},
    )
    no_show_dashboard = client.get(
        "/api/accounts/me/bookings",
        headers={"Authorization": f"Bearer {second_account['access_token']}"},
    )
    assert attended_dashboard.json()["bookings"][0]["status"] == "attended"
    assert no_show_dashboard.json()["bookings"][0]["status"] == "no_show"

    admin_bookings = client.get(
        f"/api/bookings?institution_id={catalog['institution_id']}",
        headers={"X-Admin-Key": "test-admin-key"},
    )
    assert admin_bookings.status_code == 200
    admin_booking_rows = {
        item["id"]: item for item in admin_bookings.json()
    }
    assert set(admin_booking_rows) == {
        first_booking.json()["id"],
        second_booking.json()["id"],
    }
    assert admin_booking_rows[first_booking.json()["id"]]["customer_name"] == "ليان اختبار"
    assert admin_booking_rows[first_booking.json()["id"]]["phone"] == "+963991000001"

    db = SessionLocal()
    account = db.query(CustomerAccount).filter_by(username="patient-one").one()
    assert account.password_hash != "a-strong-password"
    assert account.password_hash.startswith("scrypt$")
    assert db.query(AccountBooking).filter_by(account_id=account.id).count() == 1
    db.close()

    cancelled = client.patch(
        f"/api/bookings/{first_booking.json()['id']}/status",
        headers={"X-Admin-Key": "test-admin-key"},
        json={"status": "cancelled"},
    )
    assert cancelled.status_code == 200
    updated_dashboard = client.get(
        "/api/accounts/me/bookings",
        headers={"Authorization": f"Bearer {first_account['access_token']}"},
    )
    assert updated_dashboard.json()["bookings"][0]["status"] == "cancelled"


def test_whatsapp_contact_settings_require_admin_key(client: TestClient, catalog):
    assert client.get("/api/notifications/contact-settings").status_code == 401

    response = client.get(
        "/api/notifications/contact-settings",
        headers={"X-Admin-Key": "test-admin-key"},
    )
    assert response.status_code == 200
    assert response.json()["phone_country_code"] == "963"


def test_booking_slots_and_public_cancellation(client: TestClient, catalog, customer_headers):
    day = datetime.fromisoformat(future_appointment()).date().isoformat()
    slots_response = client.get(
        "/api/bookings/slots",
        params={
            "branch_id": catalog["branch_id"],
            "service_id": catalog["service_id"],
            "provider_id": catalog["provider_id"],
            "day": day,
        },
    )
    assert slots_response.status_code == 200
    assert slots_response.json()

    anonymous = client.post(
        "/api/bookings",
        json=booking_payload(catalog),
        headers={"Authorization": ""},
    )
    assert anonymous.status_code == 401
    response = client.post(
        "/api/bookings",
        json=booking_payload(catalog),
        headers=customer_headers,
    )
    assert response.status_code == 201, response.text
    confirmation = response.json()
    assert confirmation["status"] == "confirmed"
    assert "telegram_confirmation" not in confirmation
    assert "risk_score" not in confirmation
    cancelled = client.post(
        f"/api/bookings/public/{confirmation['public_token']}/cancel"
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


def test_unavailable_slot_rejected_and_admin_is_protected(
    client: TestClient, catalog, customer_headers
):
    payload = booking_payload(catalog)
    first = client.post("/api/bookings", json=payload, headers=customer_headers)
    assert first.status_code == 201
    second = client.post("/api/bookings", json=payload, headers=customer_headers)
    assert second.status_code == 409
    assert client.get(
        f"/api/bookings?institution_id={catalog['institution_id']}"
    ).status_code == 401
    admin = client.get(
        f"/api/bookings?institution_id={catalog['institution_id']}",
        headers={"X-Admin-Key": "test-admin-key"},
    )
    assert admin.status_code == 200
    assert admin.json()[0]["risk_model"].startswith("cold-start baseline")


def test_waitlist_offer_can_be_accepted_after_cancellation(
    client: TestClient, catalog, customer_headers
):
    appointment_at = future_appointment()
    waitlist_phone = "+963999100010"
    booking = client.post(
        "/api/bookings",
        json=booking_payload(catalog, appointment_at),
        headers=customer_headers,
    ).json()
    waitlist = client.post(
        "/api/waitlist",
        json={
            **catalog,
            "customer": {
                "name": "عميل انتظار",
                "phone": waitlist_phone,
                "preferred_language": "ar",
                "whatsapp_consent": True,
            },
            "preferred_date": appointment_at[:10],
        },
    )
    assert waitlist.status_code == 201, waitlist.text

    cancelled = client.post(
        f"/api/bookings/public/{booking['public_token']}/cancel"
    )
    assert cancelled.status_code == 200
    db = SessionLocal()
    entry = db.get(WaitlistEntry, waitlist.json()["id"])
    assert entry.status == "offered"
    token = entry.offer_token
    db.close()

    anonymous_accept = client.post(
        f"/api/waitlist/offers/{token}/accept",
        headers={"Authorization": ""},
    )
    assert anonymous_accept.status_code == 401
    wrong_account = client.post(
        "/api/accounts/register",
        json={
            "username": "different-customer",
            "name": "عميل آخر",
            "phone": "+963999100011",
            "password": "another-strong-password",
        },
    )
    wrong_headers = {"Authorization": f"Bearer {wrong_account.json()['access_token']}"}
    wrong_accept = client.post(
        f"/api/waitlist/offers/{token}/accept",
        headers=wrong_headers,
    )
    assert wrong_accept.status_code == 403
    accepted = client.post(
        f"/api/waitlist/offers/{token}/accept",
        headers=customer_headers,
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "confirmed"


def test_high_risk_booking_offers_waitlist_only_when_overbooking_is_enabled(
    client: TestClient, catalog, customer_headers
):
    appointment_at = future_appointment()
    waitlist_phone = f"+963992{uuid4().int % 10000000:07d}"
    waitlist = client.post(
        "/api/waitlist",
        json={
            **catalog,
            "customer": {
                "name": "عميل انتظار",
                "phone": waitlist_phone,
                "preferred_language": "ar",
                "whatsapp_consent": True,
            },
            "preferred_date": appointment_at[:10],
        },
    )
    assert waitlist.status_code == 201, waitlist.text

    booking = client.post(
        "/api/bookings",
        json=booking_payload(catalog, appointment_at),
        headers=customer_headers,
    )
    assert booking.status_code == 201, booking.text
    db = SessionLocal()
    entry = db.get(WaitlistEntry, waitlist.json()["id"])
    assert entry.status == "waiting"
    db.close()

    policy = client.patch(
        f"/api/institutions/{catalog['institution_id']}/booking-policy",
        headers={"X-Admin-Key": "test-admin-key"},
        json={
            "allow_overbooking": True,
            "max_overbook_per_slot": 1,
            "overbooking_risk_threshold": 0.1,
        },
    )
    assert policy.status_code == 200
    next_booking = client.post(
        "/api/bookings",
        json=booking_payload(
            catalog,
            future_appointment(days_ahead=4, hour=11),
        ),
        headers=customer_headers,
    )
    assert next_booking.status_code == 201, next_booking.text

    db = SessionLocal()
    entry = db.get(WaitlistEntry, waitlist.json()["id"])
    assert entry.status == "offered"
    assert entry.offered_appointment_at == datetime.fromisoformat(
        next_booking.json()["appointment_at"]
    )
    assert db.get(Booking, next_booking.json()["id"]).status == "confirmed"
    assert entry.offer_token
    admin_waitlist = client.get(
        "/api/waitlist",
        params={"institution_id": catalog["institution_id"]},
        headers={"X-Admin-Key": "test-admin-key"},
    )
    offered = next(item for item in admin_waitlist.json() if item["id"] == entry.id)
    assert offered["whatsapp_consent"] is True
    assert offered["offer_token"] == entry.offer_token
    db.close()


def test_waitlist_join_after_high_risk_booking_receives_offer(
    client: TestClient, catalog, customer_headers
):
    policy = client.patch(
        f"/api/institutions/{catalog['institution_id']}/booking-policy",
        headers={"X-Admin-Key": "test-admin-key"},
        json={
            "allow_overbooking": True,
            "max_overbook_per_slot": 1,
            "overbooking_risk_threshold": 0.1,
        },
    )
    assert policy.status_code == 200
    appointment_at = future_appointment()
    waitlist_phone = f"+963992{uuid4().int % 10000000:07d}"
    waitlist_account = client.post(
        "/api/accounts/register",
        json={
            "username": "waitlist-customer",
            "name": "عميل انتظار",
            "phone": waitlist_phone,
            "password": "waitlist-test-password",
        },
    )
    waitlist_headers = {
        "Authorization": f"Bearer {waitlist_account.json()['access_token']}"
    }
    booking = client.post(
        "/api/bookings",
        json=booking_payload(catalog, appointment_at),
        headers=customer_headers,
    )
    assert booking.status_code == 201, booking.text

    waitlist = client.post(
        "/api/waitlist",
        json={
            **catalog,
            "customer": {
                "name": "عميل انتظار",
                "phone": waitlist_phone,
                "preferred_language": "ar",
                "whatsapp_consent": True,
            },
            "preferred_date": appointment_at[:10],
        },
    )
    assert waitlist.status_code == 201, waitlist.text
    assert waitlist.json()["status"] == "offered"
    assert waitlist.json()["offered_appointment_at"] == booking.json()["appointment_at"]
    second_waitlist = client.post(
        "/api/waitlist",
        json={
            **catalog,
            "customer": {
                "name": "عميل انتظار ثان",
                "phone": f"+963993{uuid4().int % 10000000:07d}",
                "preferred_language": "ar",
                "whatsapp_consent": True,
            },
            "preferred_date": appointment_at[:10],
        },
    )
    assert second_waitlist.status_code == 201, second_waitlist.text
    assert second_waitlist.json()["status"] == "waiting"
    db = SessionLocal()
    entry = db.get(WaitlistEntry, waitlist.json()["id"])
    offer_token = entry.offer_token
    db.close()

    accepted = client.post(
        f"/api/waitlist/offers/{offer_token}/accept",
        headers=waitlist_headers,
    )
    assert accepted.status_code == 200, accepted.text
    db = SessionLocal()
    accepted_booking = db.get(Booking, accepted.json()["id"])
    assert accepted_booking.overbooked is True
    db.close()


def test_telegram_delivery_and_reminder_automation_are_disabled(
    client: TestClient, catalog, customer_headers
):
    booking = client.post(
        "/api/bookings",
        json=booking_payload(catalog),
        headers=customer_headers,
    )
    assert booking.status_code == 201, booking.text
    assert "telegram_confirmation" not in booking.json()
    assert client.get("/api/telegram/info").status_code == 404
    assert client.post(
        "/api/bookings/reminders/run",
        params={"institution_id": catalog["institution_id"]},
        headers={"X-Admin-Key": "test-admin-key"},
    ).status_code == 404

    db = SessionLocal()
    assert db.scalar(select(Notification.id)) is None
    db.close()


def test_booking_consent_is_available_to_admin_only(
    client: TestClient, catalog, customer_headers
):
    payload = booking_payload(catalog)
    payload["customer"]["whatsapp_consent"] = True
    booking = client.post("/api/bookings", json=payload, headers=customer_headers)
    assert booking.status_code == 201
    assert "whatsapp_consent" not in booking.json()

    admin = client.get(
        "/api/bookings",
        params={"institution_id": catalog["institution_id"]},
        headers={"X-Admin-Key": "test-admin-key"},
    )
    assert admin.status_code == 200
    assert admin.json()[0]["whatsapp_consent"] is True


def test_admin_can_update_provider_schedule_without_automatic_reminders(
    client: TestClient, catalog, customer_headers
):
    hours = [
        {
            "weekday": weekday,
            "opens_at": "09:00:00",
            "closes_at": "17:00:00",
            "enabled": weekday != 4,
            "slot_interval_minutes": 15,
        }
        for weekday in range(7)
    ]
    schedule_response = client.put(
        f"/api/institutions/providers/{catalog['provider_id']}/working-hours",
        headers={"X-Admin-Key": "test-admin-key"},
        json=hours,
    )
    assert schedule_response.status_code == 200
    assert len(schedule_response.json()) == 7

    booking = client.post(
        "/api/bookings",
        json=booking_payload(catalog),
        headers=customer_headers,
    )
    assert booking.status_code == 201
    reminders = client.post(
        "/api/bookings/reminders/run",
        params={"institution_id": catalog["institution_id"], "minutes_ahead": 10080},
        headers={"X-Admin-Key": "test-admin-key"},
    )
    assert reminders.status_code == 404
    db = SessionLocal()
    assert list(db.scalars(select(Notification))) == []
    db.close()


def test_analytics_no_show_rate_excludes_pending_and_cancelled_visits(client: TestClient, catalog):
    db = SessionLocal()
    customer = Customer(
        institution_id=catalog["institution_id"],
        name="عميل التحليلات",
        phone="+963999100001",
        preferred_language="ar",
    )
    db.add(customer)
    db.flush()
    today = datetime.now(timezone.utc).replace(hour=10, minute=0, second=0, microsecond=0)
    for index, status in enumerate(("attended", "no_show", "confirmed", "cancelled")):
        db.add(
            Booking(
                institution_id=catalog["institution_id"],
                branch_id=catalog["branch_id"],
                service_id=catalog["service_id"],
                provider_id=catalog["provider_id"],
                customer_id=customer.id,
                public_token=f"analytics-booking-{index}",
                appointment_at=today + timedelta(minutes=index * 30),
                status=status,
                risk_score=0.1,
                risk_model="test",
            )
        )
    db.commit()
    db.close()

    response = client.get(
        "/api/analytics/summary",
        params={
            "institution_id": catalog["institution_id"],
            "from_date": today.date().isoformat(),
            "to_date": today.date().isoformat(),
        },
        headers={"X-Admin-Key": "test-admin-key"},
    )
    assert response.status_code == 200
    assert response.json()["no_show_rate"] == 0.5
    assert response.json()["revenue"] == 100


def test_ml_model_cold_start_then_scikit_learn_training(catalog):
    db = SessionLocal()
    first_customer = Customer(
        institution_id=catalog["institution_id"],
        name="عميل تعلم آلي",
        phone="+963998000001",
        preferred_language="ar",
    )
    db.add(first_customer)
    db.flush()
    appointment = datetime.now(timezone.utc) + timedelta(days=5)
    cold = predict_risk(db, catalog["institution_id"], first_customer, appointment)
    assert cold.model_name.startswith("cold-start baseline")
    assert 0 <= cold.score <= 1

    for index in range(30):
        appointment_at = datetime.now(timezone.utc) - timedelta(days=40 - index)
        customer = Customer(
            institution_id=catalog["institution_id"],
            name=f"Test {index}",
            phone=f"+963997{index:06d}",
            preferred_language="en",
        )
        db.add(customer)
        db.flush()
        db.add(
            Booking(
                institution_id=catalog["institution_id"],
                branch_id=catalog["branch_id"],
                service_id=catalog["service_id"],
                provider_id=catalog["provider_id"],
                customer_id=customer.id,
                public_token=f"history-{index}",
                appointment_at=appointment_at,
                created_at=appointment_at - timedelta(days=2),
                status="no_show" if index < 10 else "attended",
                risk_score=0.3,
                risk_model="test",
            )
        )
    for index, status in enumerate(("attended", "no_show")):
        customer = Customer(
            institution_id=catalog["institution_id"],
            name=f"Mock test {index}",
            phone=f"+96399600000{index}",
            preferred_language="en",
        )
        db.add(customer)
        db.flush()
        db.add(
            Booking(
                institution_id=catalog["institution_id"],
                branch_id=catalog["branch_id"],
                service_id=catalog["service_id"],
                provider_id=catalog["provider_id"],
                customer_id=customer.id,
                public_token=f"mock-history-{index}",
                appointment_at=appointment_at,
                created_at=appointment_at - timedelta(days=2),
                status=status,
                risk_score=0.3,
                risk_model="MOCK DEMONSTRATION DATA - test",
            )
        )
    db.flush()
    trained = predict_risk(db, catalog["institution_id"], first_customer, appointment)
    assert "scikit-learn LogisticRegression" in trained.model_name
    assert trained.trained_samples == 30
    assert 0 <= trained.score <= 1
    upcoming = Booking(
        institution_id=catalog["institution_id"],
        branch_id=catalog["branch_id"],
        service_id=catalog["service_id"],
        provider_id=catalog["provider_id"],
        customer_id=first_customer.id,
        public_token="upcoming-model-test",
        appointment_at=appointment + timedelta(days=10),
        status="confirmed",
        risk_score=0.1,
        risk_model="booking-time prediction",
    )
    db.add(upcoming)
    db.flush()
    refreshed = predict_upcoming_risks(db, catalog["institution_id"], [upcoming])
    assert refreshed[upcoming.id].trained_samples == 30
    assert "scikit-learn LogisticRegression" in refreshed[upcoming.id].model_name
    assert 0 <= refreshed[upcoming.id].score <= 1
    db.close()


def test_overbooking_is_opt_in_and_limited(
    client: TestClient, catalog, customer_headers
):
    from app.models import Institution

    db = SessionLocal()
    institution = db.get(Institution, catalog["institution_id"])
    customer = Customer(
        institution_id=institution.id,
        name="عميل عالي المخاطر",
        phone="+963999999991",
        preferred_language="ar",
    )
    db.add(customer)
    db.flush()
    appointment_at = datetime.fromisoformat(future_appointment()).astimezone(timezone.utc)
    db.add(
        Booking(
            institution_id=institution.id,
            branch_id=catalog["branch_id"],
            service_id=catalog["service_id"],
            provider_id=catalog["provider_id"],
            customer_id=customer.id,
            public_token="high-risk-existing-booking",
            appointment_at=appointment_at,
            status="confirmed",
            risk_score=0.9,
            risk_model="test",
        )
    )
    db.commit()
    db.close()
    policy = client.patch(
        f"/api/institutions/{catalog['institution_id']}/booking-policy",
        headers={"X-Admin-Key": "test-admin-key"},
        json={
            "allow_overbooking": True,
            "max_overbook_per_slot": 1,
            "overbooking_risk_threshold": 0.75,
        },
    )
    assert policy.status_code == 200
    payload = booking_payload(catalog, appointment_at.isoformat())
    first_extra = client.post(
        "/api/bookings",
        json=payload,
        headers=customer_headers,
    )
    assert first_extra.status_code == 201, first_extra.text
    second_extra = client.post(
        "/api/bookings",
        json=booking_payload(catalog, appointment_at.isoformat()),
        headers=customer_headers,
    )
    assert second_extra.status_code == 409


@pytest.mark.skipif(
    not USE_MYSQL_TEST_DATABASE,
    reason="SQLite does not enforce the row locks used by this test.",
)
def test_concurrent_requests_cannot_book_the_same_slot(
    client: TestClient, catalog, customer_headers
):
    from concurrent.futures import ThreadPoolExecutor

    appointment_at = future_appointment()
    payloads = [
        booking_payload(catalog, appointment_at),
        booking_payload(catalog, appointment_at),
    ]
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                lambda payload: client.post(
                    "/api/bookings",
                    json=payload,
                    headers=customer_headers,
                ),
                payloads,
            )
        )

    assert sorted(response.status_code for response in responses) == [201, 409]
