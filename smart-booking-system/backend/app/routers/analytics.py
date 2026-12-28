from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import AnalyticsSummary
from app.services.analytics_service import summarize_bookings
from app.services.security import require_admin_key

router = APIRouter(
    prefix="/analytics", tags=["analytics"], dependencies=[Depends(require_admin_key)]
)


@router.get("/summary", response_model=AnalyticsSummary)
def get_summary(
    institution_id: int,
    from_date: date,
    to_date: date,
    db: Session = Depends(get_db),
):
    return summarize_bookings(
        db,
        institution_id=institution_id,
        from_date=from_date,
        to_date=to_date,
    )
