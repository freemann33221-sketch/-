from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Booking, Service
from app.schemas import AnalyticsSummary, DailyAnalytics


def summarize_bookings(
    db: Session,
    *,
    institution_id: int,
    from_date: date,
    to_date: date,
) -> AnalyticsSummary:
    if to_date < from_date:
        raise HTTPException(status_code=422, detail="to_date must be on or after from_date.")
    if (to_date - from_date).days > 366:
        raise HTTPException(status_code=422, detail="Analytics range cannot exceed 366 days.")
    start = datetime.combine(from_date, time.min, tzinfo=timezone.utc)
    end = datetime.combine(to_date + timedelta(days=1), time.min, tzinfo=timezone.utc)
    rows = db.execute(
        select(Booking, Service.price)
        .join(Service, Booking.service_id == Service.id)
        .where(
            Booking.institution_id == institution_id,
            Booking.appointment_at >= start,
            Booking.appointment_at < end,
        )
        .order_by(Booking.appointment_at)
    ).all()
    daily: dict[date, dict[str, int | float]] = defaultdict(
        lambda: {
            "bookings": 0,
            "attended": 0,
            "no_shows": 0,
            "cancellations": 0,
            "confirmed": 0,
            "revenue": 0.0,
        }
    )
    totals = {
        "attended": 0,
        "no_shows": 0,
        "cancellations": 0,
        "revenue": 0.0,
    }
    for booking, price in rows:
        day = booking.appointment_at.date()
        bucket = daily[day]
        bucket["bookings"] += 1
        if booking.status == "attended":
            bucket["attended"] += 1
            bucket["revenue"] += price
            totals["attended"] += 1
            totals["revenue"] += price
        elif booking.status == "no_show":
            bucket["no_shows"] += 1
            totals["no_shows"] += 1
        elif booking.status == "cancelled":
            bucket["cancellations"] += 1
            totals["cancellations"] += 1
        elif booking.status == "confirmed":
            bucket["confirmed"] += 1
    days = []
    current = from_date
    while current <= to_date:
        values = daily[current]
        days.append(DailyAnalytics(day=current, **values))
        current += timedelta(days=1)
    total_bookings = len(rows)
    completed_visits = totals["attended"] + totals["no_shows"]
    no_show_rate = totals["no_shows"] / completed_visits if completed_visits else 0
    return AnalyticsSummary(
        from_date=from_date,
        to_date=to_date,
        total_bookings=total_bookings,
        attended=int(totals["attended"]),
        no_shows=int(totals["no_shows"]),
        cancellations=int(totals["cancellations"]),
        no_show_rate=round(no_show_rate, 4),
        revenue=round(float(totals["revenue"]), 2),
        daily=days,
    )
