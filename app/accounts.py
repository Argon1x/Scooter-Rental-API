import argparse
import getpass
import os
import re
import secrets
from typing import Optional

from pwdlib import PasswordHash
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal, run_migrations
from app.exceptions import AppException, DomainRuleError, LoginTakenError, NotFoundError, ValidationError
from app.models import UserModel, UserRole
from app.repository import SqlAlchemyRepository
from app.service import RentalService


passwords = PasswordHash.recommended()
dummy_hash = passwords.hash(secrets.token_urlsafe(32))
login_pattern = re.compile(r"[a-z0-9][a-z0-9_.-]{2,31}")


def normalize_login(login: str) -> str:
    if isinstance(login, str) and login.strip().isascii():
        normalized = login.strip().lower()
        if login_pattern.fullmatch(normalized):
            return normalized
    raise ValidationError("Логин: от 3 до 32 латинских букв, цифр или знаков _, . и -; начинается с буквы или цифры.")


def password_allowed(password: str) -> bool:
    return (
        isinstance(password, str)
        and 8 <= len(password) <= 128
        and not password.isspace()
        and all(" " <= c <= "~" for c in password)
    )


def prepare_credentials(login: str, password: str) -> tuple[str, str]:
    login = normalize_login(login)
    if not password_allowed(password):
        raise ValidationError("Пароль должен содержать от 8 до 128 печатных ASCII-символов и не может состоять только из пробелов.")
    return login, passwords.hash(password)


def login_is_taken(exc: IntegrityError) -> bool:
    diagnostic = getattr(exc.orig, "diag", None)
    if diagnostic is not None:
        return diagnostic.constraint_name == "uq_users_login"
    return str(exc.orig) == "UNIQUE constraint failed: users.login"


class AccountService:
    def __init__(self, repository: SqlAlchemyRepository, service: RentalService):
        self._repo = repository
        self._service = service

    def register(self, name: str, login: str, password: str, user_type: str = "regular") -> UserModel:
        return self._create(name, login, password, user_type, UserRole.USER.value)

    def create_admin(self, name: str, login: str, password: str) -> UserModel:
        return self._create(name, login, password, "regular", UserRole.ADMIN.value)

    def _create(self, name: str, login: str, password: str, user_type: str, role: str) -> UserModel:
        login, encoded = prepare_credentials(login, password)
        try:
            return self._service.create_user(name, user_type, login=login, password_hash=encoded, role=role)
        except IntegrityError as exc:
            if login_is_taken(exc):
                raise LoginTakenError() from exc
            raise

    def authenticate(self, login: str, password: str) -> Optional[UserModel]:
        if not password_allowed(password):
            return None
        try:
            login = normalize_login(login)
        except ValidationError:
            user = None
        else:
            user = self._repo.find_user_by_login(login)
        encoded = user.password_hash if user is not None else dummy_hash
        return user if passwords.verify(password, encoded) else None

    def link_legacy_user(self, user_id: int, login: str, password: str) -> UserModel:
        login, encoded = prepare_credentials(login, password)
        try:
            with self._repo.session_factory.begin() as session:
                user = session.get(UserModel, user_id, with_for_update=True)
                if user is None:
                    raise NotFoundError(f"Пользователь с ID {user_id} не найден.")
                if user.login is not None:
                    raise DomainRuleError("У этого пользователя уже есть учётная запись.", status_code=409)
                user.login = login
                user.password_hash = encoded
                return user
        except IntegrityError as exc:
            if login_is_taken(exc):
                raise LoginTakenError() from exc
            raise


def main():
    parser = argparse.ArgumentParser(description="Служебное управление учётными записями")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("admin")
    admin.add_argument("login")
    admin.add_argument("--name", required=True)
    claim = commands.add_parser("claim")
    claim.add_argument("user_id", type=int)
    claim.add_argument("login")
    for command in (admin, claim):
        command.add_argument("--password-env", metavar="VAR")
    args = parser.parse_args()
    if args.password_env:
        password = os.getenv(args.password_env)
        if password is None:
            parser.error(f"Переменная {args.password_env} не установлена.")
    else:
        password = getpass.getpass("Пароль: ")
        if password != getpass.getpass("Повторите пароль: "):
            parser.error("Пароли не совпадают.")
    run_migrations()
    repository = SqlAlchemyRepository(SessionLocal)
    accounts = AccountService(repository, RentalService(repository))
    try:
        if args.command == "admin":
            account = accounts.create_admin(args.name, args.login, password)
        else:
            account = accounts.link_legacy_user(args.user_id, args.login, password)
    except AppException as exc:
        parser.exit(1, exc.message + "\n")
    print(f"Готово: ID {account.id}, логин {account.login}, роль {account.role}")


if __name__ == "__main__":
    main()
