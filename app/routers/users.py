from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from app.accounts import AccountService
from app.dependencies import get_accounts, get_admin, get_current_user, get_service, require_own_user
from app.models import UserModel
from app.schemas import (
    MessageResponse,
    UserCreateRequest,
    UserResponse,
    UserUpdateRequest,
)
from app.service import RentalService

router = APIRouter()


@router.get("", response_model=List[UserResponse])
def get_users(
    type: Optional[str] = Query(default=None),
    _admin: UserModel = Depends(get_admin),
    service: RentalService = Depends(get_service),
):
    users = service.list_users(user_type=type)
    return [u.to_dict() for u in users]


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    request: UserCreateRequest,
    accounts: AccountService = Depends(get_accounts),
):
    user = accounts.register(
        name=request.name, login=request.login, password=request.password.get_secret_value(),
        user_type=request.user_type,
    )
    return user.to_dict()


@router.get("/me", response_model=UserResponse)
def get_me(
    current_user: UserModel = Depends(get_current_user),
    service: RentalService = Depends(get_service),
):
    return service.get_user(current_user.id).to_dict()


@router.get("/{user_id}", response_model=UserResponse)
def get_user(
    user_id: int,
    current_user: UserModel = Depends(get_current_user),
    service: RentalService = Depends(get_service),
):
    require_own_user(current_user, user_id)
    user = service.get_user(user_id)
    return user.to_dict()


@router.put("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    request: UserUpdateRequest,
    current_user: UserModel = Depends(get_current_user),
    service: RentalService = Depends(get_service),
):
    require_own_user(current_user, user_id)
    user = service.update_user(user_id=user_id, name=request.name, user_type=request.user_type)
    return user.to_dict()


@router.delete("/{user_id}", response_model=MessageResponse)
def delete_user(
    user_id: int,
    current_user: UserModel = Depends(get_current_user),
    service: RentalService = Depends(get_service),
):
    require_own_user(current_user, user_id)
    service.delete_user(user_id)
    return {"message": f"Пользователь с ID {user_id} успешно удален."}
