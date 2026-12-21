from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.accounts import AccountService
from app.database import SessionLocal
from app.exceptions import ForbiddenError
from app.models import UserModel, UserRole
from app.repository import SqlAlchemyRepository
from app.service import RentalService


_repository = SqlAlchemyRepository(session_factory=SessionLocal)
_service = RentalService(repository=_repository)
basic = HTTPBasic(realm="scooter")


def get_repository() -> SqlAlchemyRepository:
    return _repository


def get_service() -> RentalService:
    return _service


def get_accounts(
    repository: SqlAlchemyRepository = Depends(get_repository),
    service: RentalService = Depends(get_service),
) -> AccountService:
    return AccountService(repository, service)


def get_current_user(
    credentials: HTTPBasicCredentials = Depends(basic),
    accounts: AccountService = Depends(get_accounts),
) -> UserModel:
    user = accounts.authenticate(credentials.username, credentials.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин или пароль.",
            headers={"WWW-Authenticate": 'Basic realm="scooter"'},
        )
    return user


def get_admin(user: UserModel = Depends(get_current_user)) -> UserModel:
    if user.role != UserRole.ADMIN.value:
        raise ForbiddenError()
    return user


def require_own_user(user: UserModel, user_id: int) -> None:
    if user.id != user_id and user.role != UserRole.ADMIN.value:
        raise ForbiddenError()
