from typing import List

from fastapi import APIRouter, Depends

from app.dependencies import get_current_user, get_service
from app.models import UserModel, UserRole
from app.schemas import RentalResponse
from app.service import RentalService


router = APIRouter()


@router.get("", response_model=List[RentalResponse])
def get_rentals(
    user: UserModel = Depends(get_current_user),
    service: RentalService = Depends(get_service),
):
    user_id = None if user.role == UserRole.ADMIN.value else user.id
    return [rental.to_dict() for rental in service.list_rentals(user_id)]
