from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import WorkingHour
from app.schemas import (
    BranchCreate,
    BranchRead,
    InstitutionCreate,
    InstitutionPolicyUpdate,
    InstitutionRead,
    ProviderCreate,
    ProviderRead,
    ServiceCreate,
    ServiceRead,
    WorkingHourInput,
)
from app.services import institution_service
from app.services.security import require_admin_key

router = APIRouter(prefix="/institutions", tags=["institutions"])


@router.get("", response_model=list[InstitutionRead])
def get_institutions(db: Session = Depends(get_db)):
    return institution_service.list_institutions(db)


@router.post(
    "", response_model=InstitutionRead, status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_key)],
)
def post_institution(payload: InstitutionCreate, db: Session = Depends(get_db)):
    return institution_service.create_institution(db, payload)


@router.patch(
    "/{institution_id}/booking-policy",
    response_model=InstitutionRead,
    dependencies=[Depends(require_admin_key)],
)
def patch_booking_policy(
    institution_id: int,
    payload: InstitutionPolicyUpdate,
    db: Session = Depends(get_db),
):
    return institution_service.update_booking_policy(db, institution_id, payload)


@router.get("/{institution_id}/branches", response_model=list[BranchRead])
def get_branches(institution_id: int, db: Session = Depends(get_db)):
    return institution_service.list_branches(db, institution_id)


@router.post(
    "/{institution_id}/branches", response_model=BranchRead,
    status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin_key)],
)
def post_branch(
    institution_id: int, payload: BranchCreate, db: Session = Depends(get_db)
):
    return institution_service.create_branch(db, institution_id, payload)


@router.get("/{institution_id}/working-hours")
def get_working_hours(institution_id: int, branch_id: int, db: Session = Depends(get_db)):
    branch = next(
        (item for item in institution_service.list_branches(db, institution_id)
         if item.id == branch_id),
        None,
    )
    if branch is None:
        raise HTTPException(status_code=404, detail="Active branch not found.")
    return list(
        db.scalars(
            select(WorkingHour)
            .where(WorkingHour.branch_id == branch_id)
            .order_by(WorkingHour.weekday)
        )
    )


@router.put(
    "/branches/{branch_id}/working-hours",
    dependencies=[Depends(require_admin_key)],
)
def put_working_hours(
    branch_id: int,
    hours: list[WorkingHourInput],
    db: Session = Depends(get_db),
):
    return institution_service.update_branch_hours(db, branch_id, hours)


@router.get("/{institution_id}/services", response_model=list[ServiceRead])
def get_services(institution_id: int, db: Session = Depends(get_db)):
    return institution_service.list_services(db, institution_id)


@router.post(
    "/{institution_id}/services",
    response_model=ServiceRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_key)],
)
def post_service(
    institution_id: int, payload: ServiceCreate, db: Session = Depends(get_db)
):
    return institution_service.create_service(db, institution_id, payload)


@router.patch(
    "/services/{service_id}/active",
    response_model=ServiceRead,
    dependencies=[Depends(require_admin_key)],
)
def patch_service_active(
    service_id: int, active: bool = Query(...), db: Session = Depends(get_db)
):
    return institution_service.set_service_active(db, service_id, active)


@router.get("/{institution_id}/providers", response_model=list[ProviderRead])
def get_providers(
    institution_id: int,
    branch_id: int | None = None,
    db: Session = Depends(get_db),
):
    return institution_service.list_providers(db, institution_id, branch_id)


@router.post(
    "/{institution_id}/providers",
    response_model=ProviderRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_key)],
)
def post_provider(
    institution_id: int, payload: ProviderCreate, db: Session = Depends(get_db)
):
    return institution_service.create_provider(db, institution_id, payload)


@router.patch(
    "/providers/{provider_id}/active",
    response_model=ProviderRead,
    dependencies=[Depends(require_admin_key)],
)
def patch_provider_active(
    provider_id: int, active: bool = Query(...), db: Session = Depends(get_db)
):
    return institution_service.set_provider_active(db, provider_id, active)


@router.put(
    "/providers/{provider_id}/working-hours",
    dependencies=[Depends(require_admin_key)],
)
def put_provider_hours(
    provider_id: int,
    hours: list[WorkingHourInput],
    db: Session = Depends(get_db),
):
    return institution_service.update_provider_hours(db, provider_id, hours)
