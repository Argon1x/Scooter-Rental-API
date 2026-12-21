from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from app.dependencies import get_admin, get_current_user, get_service
from app.exceptions import ForbiddenError
from app.models import UserModel, UserRole
from app.schemas import (
    ChargeRequest,
    MessageResponse,
    OperationResponse,
    RentRequest,
    ReturnRequest,
    ScooterCreateRequest,
    ScooterResponse,
    ScooterUpdateRequest,
)
from app.service import RentalService

router = APIRouter()


@router.get("", response_model=List[ScooterResponse])
def get_scooters(
    status: Optional[str] = Query(default=None),
    min_charge: Optional[int] = Query(default=None),
    current_user: UserModel = Depends(get_current_user),
    service: RentalService = Depends(get_service),
):
    scooters = service.list_scooters(status=status, min_charge=min_charge)
    return [s.to_dict(current_user) for s in scooters]


@router.post("", response_model=ScooterResponse, status_code=status.HTTP_201_CREATED)
def create_scooter(
    request: ScooterCreateRequest,
    current_user: UserModel = Depends(get_admin),
    service: RentalService = Depends(get_service),
):
    scooter = service.create_scooter(model=request.model, charge_level=request.charge_level)
    return scooter.to_dict(current_user)


@router.get("/{scooter_id}", response_model=ScooterResponse)
def get_scooter(
    scooter_id: int,
    current_user: UserModel = Depends(get_current_user),
    service: RentalService = Depends(get_service),
):
    scooter = service.get_scooter(scooter_id)
    return scooter.to_dict(current_user)


@router.put("/{scooter_id}", response_model=ScooterResponse)
def update_scooter(
    scooter_id: int,
    request: ScooterUpdateRequest,
    current_user: UserModel = Depends(get_admin),
    service: RentalService = Depends(get_service),
):
    scooter = service.update_scooter(
        scooter_id=scooter_id,
        model=request.model,
        charge_level=request.charge_level,
    )
    return scooter.to_dict(current_user)


@router.delete("/{scooter_id}", response_model=MessageResponse)
def delete_scooter(
    scooter_id: int,
    _admin: UserModel = Depends(get_admin),
    service: RentalService = Depends(get_service),
):
    service.delete_scooter(scooter_id)
    return {"message": f"Самокат с ID {scooter_id} успешно удален."}


@router.post("/{scooter_id}/rent", response_model=OperationResponse)
def rent_scooter(
    scooter_id: int,
    request: RentRequest,
    current_user: UserModel = Depends(get_current_user),
    service: RentalService = Depends(get_service),
):
    if request.user_id is not None and request.user_id != current_user.id:
        raise ForbiddenError()
    scooter = service.rent_scooter(scooter_id=scooter_id, user_id=current_user.id)
    return {
        "message": f"Самокат №{scooter_id} успешно выдан пользователю №{current_user.id}.",
        "scooter": scooter.to_dict(current_user),
    }


@router.post("/{scooter_id}/return", response_model=OperationResponse)
def return_scooter(
    scooter_id: int,
    request: ReturnRequest,
    current_user: UserModel = Depends(get_current_user),
    service: RentalService = Depends(get_service),
):
    owner_id = None if current_user.role == UserRole.ADMIN.value else current_user.id
    scooter = service.return_scooter(
        scooter_id=scooter_id, battery_used=request.battery_used, owner_id=owner_id,
    )
    return {
        "message": f"Поездка на самокате №{scooter_id} успешно завершена.",
        "scooter": scooter.to_dict(current_user),
    }


@router.post("/{scooter_id}/charge", response_model=OperationResponse)
def charge_scooter(
    scooter_id: int,
    request: ChargeRequest,
    current_user: UserModel = Depends(get_admin),
    service: RentalService = Depends(get_service),
):
    scooter = service.charge_scooter(scooter_id=scooter_id, amount=request.amount)
    return {
        "message": f"Самокат №{scooter_id} успешно заряжен.",
        "scooter": scooter.to_dict(current_user),
    }
