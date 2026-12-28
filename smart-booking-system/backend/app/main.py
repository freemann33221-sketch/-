from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import SessionLocal, initialize_database
from app.routers import (
    accounts,
    analytics,
    bookings,
    institutions,
    notifications,
    waitlist,
)
from app.services.demo_service import seed_demo_data


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    db = SessionLocal()
    try:
        seed_demo_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="Smart Appointment Booking",
    description="Appointment management, no-show risk prediction, waitlist, and analytics.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (
    institutions.router,
    bookings.router,
    accounts.router,
    waitlist.router,
    analytics.router,
    notifications.router,
):
    app.include_router(router, prefix=settings.api_prefix)
@app.get("/health", tags=["system"])
def health():
    return {"status": "ok"}
