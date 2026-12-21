from fastapi import APIRouter, Depends

from app.dependencies import get_current_user, get_service
from app.models import UserModel
from app.schemas import UserResponse
from app.service import RentalService


router = APIRouter()


@router.post("/login", response_model=UserResponse)
def login(
    user: UserModel = Depends(get_current_user),
    service: RentalService = Depends(get_service),
):
    return service.get_user(user.id).to_dict()
