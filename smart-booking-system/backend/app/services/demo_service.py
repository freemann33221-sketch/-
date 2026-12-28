from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    Branch,
    Institution,
    Provider,
    ProviderService,
    ProviderWorkingHour,
    Service,
    WorkingHour,
)
from app.services.institution_service import DEFAULT_WORKING_HOURS


def seed_demo_data(db: Session) -> None:
    if not settings.demo_data_enabled:
        return
    institution = db.scalar(
        select(Institution).where(Institution.name == "عيادة موعدك")
    )
    if institution is None:
        if db.scalar(select(func.count(Institution.id))):
            return
        institution = Institution(
            name="عيادة موعدك",
            timezone="Asia/Damascus",
            currency="SYP",
        )
        institution.branches.append(
            Branch(
                name="الفرع الرئيسي",
                address="دمشق",
                timezone="Asia/Damascus",
                working_hours=[
                    WorkingHour(
                        weekday=weekday,
                        opens_at=opens,
                        closes_at=closes,
                        enabled=True,
                    )
                    for weekday, opens, closes in DEFAULT_WORKING_HOURS
                ]
                + [
                    WorkingHour(weekday=weekday, enabled=False)
                    for weekday in range(7)
                    if weekday not in {day for day, _, _ in DEFAULT_WORKING_HOURS}
                ],
            )
        )
        institution.services.extend(
            [
                Service(name="استشارة عامة", duration_minutes=30, price=0),
                Service(name="مراجعة", duration_minutes=20, price=0),
            ]
        )
        db.add(institution)
        db.flush()

    branch = db.scalar(
        select(Branch)
        .where(Branch.institution_id == institution.id)
        .order_by(Branch.id)
    )
    services = list(
        db.scalars(
            select(Service)
            .where(Service.institution_id == institution.id)
            .order_by(Service.id)
        )
    )
    if branch is None or not services:
        return

    provider_specs = (
        ("الطبيب المناوب", "طب عام"),
        ("د. أحمد الخطيب", "قلبية"),
        ("د. سارة العلي", "أذنية وأنف وحنجرة"),
    )
    working_days = {weekday for weekday, _, _ in DEFAULT_WORKING_HOURS}
    for name, specialty in provider_specs:
        provider = db.scalar(
            select(Provider).where(
                Provider.institution_id == institution.id,
                Provider.branch_id == branch.id,
                Provider.name == name,
            )
        )
        if provider is not None:
            continue
        provider = Provider(
            institution_id=institution.id,
            branch_id=branch.id,
            name=name,
            specialty=specialty,
            active=True,
        )
        db.add(provider)
        db.flush()
        db.add_all(
            [
                ProviderService(provider_id=provider.id, service_id=service.id)
                for service in services
            ]
        )
        db.add_all(
            [
                ProviderWorkingHour(
                    provider_id=provider.id,
                    weekday=weekday,
                    opens_at=opens,
                    closes_at=closes,
                    enabled=True,
                )
                for weekday, opens, closes in DEFAULT_WORKING_HOURS
            ]
            + [
                ProviderWorkingHour(
                    provider_id=provider.id, weekday=weekday, enabled=False
                )
                for weekday in range(7)
                if weekday not in working_days
            ]
        )
    db.commit()
