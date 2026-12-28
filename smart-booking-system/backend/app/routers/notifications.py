from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Notification
from app.schemas import NotificationRead, WhatsAppContactSettingsRead
from app.services.security import require_admin_key

router = APIRouter(
    prefix="/notifications",
    tags=["notifications"],
    dependencies=[Depends(require_admin_key)],
)


@router.get("", response_model=list[NotificationRead])
def get_notifications(
    institution_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return list(
        db.scalars(
            select(Notification)
            .where(Notification.institution_id == institution_id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
    )


@router.get("/contact-settings", response_model=WhatsAppContactSettingsRead)
def get_contact_settings():
    return {
        "phone_country_code": settings.phone_country_code,
    }
