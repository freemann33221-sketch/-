from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import numpy as np
from sklearn.linear_model import LogisticRegression
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Booking, Customer


@dataclass(frozen=True)
class RiskPrediction:
    score: float
    model_name: str
    trained_samples: int


def _features(
    appointment_at: datetime,
    lead_days: float,
    previous_visits: int,
    previous_no_shows: int,
) -> list[float]:
    return [
        min(max(lead_days, 0), 60) / 60,
        min(previous_visits, 20) / 20,
        min(previous_no_shows, 5) / 5,
        appointment_at.weekday() / 6,
        appointment_at.hour / 23,
    ]


def _completed_bookings(db: Session, institution_id: int) -> list[Booking]:
    return list(
        db.scalars(
            select(Booking)
            .join(Customer, Booking.customer_id == Customer.id)
            .where(
                Booking.institution_id == institution_id,
                Booking.status.in_(("attended", "no_show")),
                Booking.appointment_at <= datetime.now(timezone.utc),
                Booking.risk_model.not_like("MOCK DEMONSTRATION DATA%"),
            )
            .order_by(Booking.appointment_at, Booking.id)
            .limit(10_000)
        )
    )


def _fit_model(
    completed: list[Booking],
) -> tuple[LogisticRegression | None, int, str]:
    visits: dict[int, int] = {}
    no_shows: dict[int, int] = {}
    features: list[list[float]] = []
    labels: list[int] = []
    for booking in completed:
        local_appointment = booking.appointment_at.astimezone(
            ZoneInfo(booking.branch.timezone)
        )
        lead_days = max(
            (local_appointment - booking.created_at).total_seconds() / 86400,
            0,
        )
        features.append(
            _features(
                local_appointment,
                lead_days,
                visits.get(booking.customer_id, 0),
                no_shows.get(booking.customer_id, 0),
            )
        )
        label = int(booking.status == "no_show")
        labels.append(label)
        visits[booking.customer_id] = visits.get(booking.customer_id, 0) + 1
        no_shows[booking.customer_id] = no_shows.get(booking.customer_id, 0) + label

    positive = sum(labels)
    negative = len(labels) - positive
    if (
        len(labels) < settings.no_show_model_min_samples
        or min(positive, negative) < settings.no_show_model_min_class_samples
    ):
        return None, len(labels), "baseline"
    model = LogisticRegression(max_iter=500, class_weight="balanced", random_state=17)
    model.fit(np.asarray(features, dtype=float), np.asarray(labels, dtype=int))
    return model, len(labels), "logistic_regression"


def train_model(
    db: Session, institution_id: int
) -> tuple[LogisticRegression | None, int, str]:
    return _fit_model(_completed_bookings(db, institution_id))


def _predict_from_history(
    model: LogisticRegression | None,
    sample_count: int,
    customer_history: list[Booking],
    appointment_at: datetime,
) -> RiskPrediction:
    previous_visits = len(customer_history)
    previous_no_shows = sum(booking.status == "no_show" for booking in customer_history)
    lead_days = max(
        (appointment_at - datetime.now(appointment_at.tzinfo)).total_seconds() / 86400,
        0,
    )
    vector = np.asarray(
        [
            _features(
                appointment_at,
                lead_days,
                previous_visits,
                previous_no_shows,
            )
        ],
        dtype=float,
    )
    if model is not None:
        score = float(model.predict_proba(vector)[0, list(model.classes_).index(1)])
        return RiskPrediction(
            round(score, 4), f"scikit-learn LogisticRegression ({sample_count} visits)", sample_count
        )

    score = 0.12 + min(previous_no_shows, 3) * 0.18
    if lead_days > 14:
        score += 0.12
    if appointment_at.weekday() == 5:
        score += 0.05
    return RiskPrediction(
        round(min(score, 0.85), 4),
        f"cold-start baseline ({sample_count} labeled visits)",
        sample_count,
    )


def predict_risk(
    db: Session,
    institution_id: int,
    customer: Customer,
    appointment_at: datetime,
) -> RiskPrediction:
    completed = _completed_bookings(db, institution_id)
    model, sample_count, _ = _fit_model(completed)
    customer_history = [
        booking
        for booking in completed
        if booking.customer_id == customer.id
        and booking.appointment_at < appointment_at
    ]
    return _predict_from_history(
        model, sample_count, customer_history, appointment_at
    )


def predict_upcoming_risks(
    db: Session, institution_id: int, bookings: list[Booking]
) -> dict[int, RiskPrediction]:
    confirmed_bookings = [
        booking for booking in bookings if booking.status == "confirmed"
    ]
    if not confirmed_bookings:
        return {}

    completed = _completed_bookings(db, institution_id)
    model, sample_count, _ = _fit_model(completed)
    histories: dict[int, list[Booking]] = {}
    for booking in completed:
        histories.setdefault(booking.customer_id, []).append(booking)

    predictions: dict[int, RiskPrediction] = {}
    for booking in confirmed_bookings:
        appointment_at = booking.appointment_at.astimezone(
            ZoneInfo(booking.branch.timezone)
        )
        customer_history = [
            previous
            for previous in histories.get(booking.customer_id, [])
            if previous.appointment_at < booking.appointment_at
        ]
        predictions[booking.id] = _predict_from_history(
            model, sample_count, customer_history, appointment_at
        )
    return predictions
