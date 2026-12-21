import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.accounts import AccountService
from app.database import Base
from app.exceptions import DomainRuleError, LoginTakenError, ValidationError
from app.repository import SqlAlchemyRepository
from app.service import RentalService


class AccountTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        repository = SqlAlchemyRepository(sessionmaker(bind=engine, autoflush=False, expire_on_commit=False))
        self.service = RentalService(repository)
        self.accounts = AccountService(repository, self.service)

    def test_registration_hashes_password_and_does_not_expose_it(self):
        user = self.accounts.register("Анна", "Anna-1", "password-for-test")
        self.assertEqual((user.login, user.role, user.user_type), ("anna-1", "user", "regular"))
        self.assertTrue(user.password_hash.startswith("$argon2id$"))
        self.assertNotIn("password_hash", user.to_dict())
        self.assertIsNone(self.accounts.authenticate("anna-1", "wrong-password"))
        self.assertEqual(self.accounts.authenticate("ANNA-1", "password-for-test").id, user.id)

    def test_repeated_login_does_not_create_another_user(self):
        self.accounts.register("Анна", "Anna-1", "password-for-test")
        with self.assertRaises(LoginTakenError):
            self.accounts.register("Другая", "anna-1", "different-password")
        self.assertEqual([(u.name, u.login) for u in self.service.list_users()], [("Анна", "anna-1")])

    def test_legacy_registration_is_independent_of_login_and_display_name(self):
        legacy = self.service.create_user("Анна", "vip")
        self.assertIsNone(self.accounts.authenticate("anna", "password-for-test"))
        new = self.accounts.register("Анна", "anna", "password-for-test")
        self.assertNotEqual(new.id, legacy.id)
        self.assertIsNone(self.service.get_user(legacy.id).login)
        with self.assertRaises(LoginTakenError):
            self.accounts.link_legacy_user(legacy.id, "anna", "different-password")
        linked = self.accounts.link_legacy_user(legacy.id, "legacy-anna", "password-for-test")
        self.assertEqual((linked.id, linked.user_type, linked.role), (legacy.id, "vip", "user"))
        with self.assertRaises(DomainRuleError):
            self.accounts.link_legacy_user(legacy.id, "another-anna", "different-password")
        self.assertEqual(self.accounts.authenticate("legacy-anna", "password-for-test").id, legacy.id)

    def test_invalid_credentials_do_not_create_account(self):
        for login, password in (("x", "password-for-test"), ("имя", "password-for-test"), ("user", "short")):
            with self.subTest(login=login), self.assertRaises(ValidationError):
                self.accounts.register("Анна", login, password)
        self.assertEqual(self.service.list_users(), [])

    def test_only_service_admin_creation_sets_admin_role(self):
        admin = self.accounts.create_admin("Дежурный", "admin-1", "password-for-test")
        self.assertEqual(admin.role, "admin")
        self.assertEqual(self.accounts.authenticate("admin-1", "password-for-test").id, admin.id)
