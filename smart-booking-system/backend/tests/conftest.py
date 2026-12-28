import os
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

USE_MYSQL_TEST_DATABASE = os.getenv("USE_MYSQL_TEST_DATABASE") == "1"
if USE_MYSQL_TEST_DATABASE:
    test_database_url = os.getenv("TEST_DATABASE_URL")
    if not test_database_url:
        raise RuntimeError(
            "Set TEST_DATABASE_URL before enabling USE_MYSQL_TEST_DATABASE."
        )
    os.environ["DATABASE_URL"] = test_database_url
else:
    os.environ["DATABASE_URL"] = (
        "mysql+pymysql://unconnected:unconnected@127.0.0.1:3306/unconnected"
    )
os.environ["ADMIN_API_KEY"] = "test-admin-key"
os.environ["SEED_DEMO_DATA"] = "0"
from fastapi.testclient import TestClient

from app.database import SessionLocal, engine as application_engine
from app.models import (
    Base,
    Branch,
    Institution,
    Provider,
    ProviderService,
    ProviderWorkingHour,
    Service,
    WorkingHour,
)

if USE_MYSQL_TEST_DATABASE:
    engine = application_engine
else:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    SessionLocal.configure(bind=engine)

import app.main as app_main

if not USE_MYSQL_TEST_DATABASE:
    def initialize_sqlite_test_database():
        Base.metadata.create_all(bind=engine)

    app_main.initialize_database = initialize_sqlite_test_database

app = app_main.app


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


def pytest_sessionfinish(session, exitstatus):
    engine.dispose()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def customer_headers(client):
    response = client.post(
        "/api/accounts/register",
        json={
            "username": "booking-customer",
            "name": "عميل الاختبار",
            "phone": "+963999100010",
            "password": "booking-test-password",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def catalog():
    db = SessionLocal()
    institution = Institution(
        name="عيادة الاختبار",
        timezone="Asia/Damascus",
        currency="SYP",
    )
    db.add(institution)
    db.flush()
    all_week = [
        WorkingHour(
            weekday=weekday,
            opens_at=time(0),
            closes_at=time(23, 59),
            enabled=True,
            slot_interval_minutes=15,
        )
        for weekday in range(7)
    ]
    branch = Branch(
        institution_id=institution.id,
        name="الفرع",
        timezone="Asia/Damascus",
        working_hours=all_week,
    )
    service = Service(
        institution_id=institution.id,
        name="استشارة",
        duration_minutes=30,
        price=100,
    )
    db.add_all([branch, service])
    db.flush()
    provider = Provider(
        institution_id=institution.id,
        branch_id=branch.id,
        name="طبيب اختبار",
        specialty="طب عام",
        active=True,
    )
    db.add(provider)
    db.flush()
    db.add(ProviderService(provider_id=provider.id, service_id=service.id))
    db.add_all(
        [
            ProviderWorkingHour(
                provider_id=provider.id,
                weekday=weekday,
                opens_at=time(0),
                closes_at=time(23, 59),
                enabled=True,
            )
            for weekday in range(7)
        ]
    )
    db.commit()
    result = {
        "institution_id": institution.id,
        "branch_id": branch.id,
        "service_id": service.id,
        "provider_id": provider.id,
    }
    db.close()
    return result


def future_appointment(days_ahead: int = 4, hour: int = 10) -> str:
    now = datetime_now()
    target_date = now.date() + timedelta(days=days_ahead)
    local = datetime.combine(target_date, time(hour), tzinfo=ZoneInfo("Asia/Damascus"))
    while local.weekday() == 4:
        local += timedelta(days=1)
    return local.isoformat()


def datetime_now():
    return datetime.now(ZoneInfo("Asia/Damascus"))
