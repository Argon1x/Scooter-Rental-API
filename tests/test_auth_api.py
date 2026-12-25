import unittest

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.accounts import AccountService
from tests.isolated import isolated_engine
from app.dependencies import get_repository, get_service
from app.repository import SqlAlchemyRepository
from app.service import RentalService
from main import app


class AccountApiTests(unittest.TestCase):
    password = "password-for-test"
    admin = ("desk-admin", password)
    anna = ("anna-1", password)
    boris = ("boris-1", password)

    def setUp(self):
        engine = isolated_engine(self)
        repository = SqlAlchemyRepository(sessionmaker(bind=engine, autoflush=False, expire_on_commit=False))
        self.service = RentalService(repository)
        old_overrides = app.dependency_overrides.copy()
        app.dependency_overrides[get_service] = lambda: self.service
        app.dependency_overrides[get_repository] = lambda: repository
        self.addCleanup(self.restore_overrides, old_overrides)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        AccountService(repository, self.service).create_admin("Администратор", *self.admin)

    def restore_overrides(self, old_overrides):
        app.dependency_overrides.clear()
        app.dependency_overrides.update(old_overrides)

    def request(self, method, path, status, auth=None, body=None):
        response = self.client.request(method, "/api/" + path, auth=auth, json=body)
        self.assertEqual(response.status_code, status, response.text)
        self.assertNotIn("password_hash", response.text)
        return response

    def register(self, credentials, name="Пользователь", **fields):
        login, password = credentials
        return self.request(
            "POST", "users", 201, body={"name": name, "login": login, "password": password, **fields},
        ).json()

    def test_return_cannot_exceed_charge_or_overflow(self):
        self.register(self.anna)
        scooter = self.service.create_scooter("Max", 40)
        path = f"scooters/{scooter.id}"
        self.request("POST", path + "/rent", 200, self.anna, {})
        for used, status in [(2147483648, 400), (True, 400), (-1, 400), (95, 422)]:
            with self.subTest(used=used):
                self.request("POST", path + "/return", status, self.anna, {"battery_used": used})
                current = self.service.get_scooter(scooter.id)
                self.assertEqual((current.charge_level, current.status), (40, "rented"))
                trip, = self.service.list_rentals()
                self.assertEqual((trip.status, trip.battery_used), ("active", 0))
        result = self.request("POST", path + "/return", 200, self.anna, {"battery_used": 40})
        self.assertEqual(result.json()["scooter"]["charge_level"], 0)

    def test_boolean_is_not_a_charge(self):
        self.request("POST", "scooters", 400, self.admin, {"model": "Test", "charge_level": False})
        scooter = self.service.create_scooter("Max", 70)
        path = f"scooters/{scooter.id}"
        self.request("PUT", path, 400, self.admin, {"charge_level": True})
        self.request("POST", path + "/charge", 400, self.admin, {"amount": True})
        self.assertEqual(self.service.get_scooter(scooter.id).charge_level, 70)

    def test_null_character_rejected_before_save(self):
        bad = "A\x00B"
        self.request("POST", "users", 400, body={"name": bad, "login": self.anna[0], "password": self.password})
        user = self.register(self.anna, "Alice")
        self.request("PUT", f"users/{user['id']}", 400, self.anna, {"name": bad})
        self.request("POST", "scooters", 400, self.admin, {"model": bad})
        scooter = self.service.create_scooter("Max")
        self.request("PUT", f"scooters/{scooter.id}", 400, self.admin, {"model": bad})
        self.assertEqual(self.service.get_user(user["id"]).name, "Alice")
        self.assertEqual(self.service.get_scooter(scooter.id).model, "Max")

    def test_spaces_only_password_is_rejected(self):
        self.request("POST", "users", 400, body={"name": "Alice", "login": "alice", "password": " " * 8})
        self.register(("alice", "a valid pass"), "Alice")

    def test_authentication_and_registered_identity(self):
        response = self.request("GET", "users/me", 401)
        self.assertEqual(response.headers["WWW-Authenticate"], 'Basic realm="scooter"')
        user = self.register(self.anna, "Анна", user_type="vip")
        self.assertEqual((user["role"], user["user_type"]), ("user", "vip"))
        response = self.request("POST", "auth/login", 200, self.anna)
        self.assertEqual(response.json()["id"], user["id"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        response = self.request("POST", "auth/login", 401, (self.anna[0], "wrong-password"))
        self.assertEqual(response.headers["WWW-Authenticate"], 'Basic realm="scooter"')
        self.request("POST", "users", 409, body={
            "name": "Другая Анна", "login": self.anna[0].upper(), "password": self.password,
        })

    def test_user_can_update_self_but_not_others_or_roles(self):
        anna = self.register(self.anna, "Анна")
        boris = self.register(self.boris, "Борис")
        self.request("POST", "users", 400, body={
            "name": "Тест", "login": "test-user", "password": self.password, "role": "admin",
        })
        own = f"users/{anna['id']}"
        other = f"users/{boris['id']}"
        self.request("GET", "users", 403, self.anna)
        self.assertEqual(len(self.request("GET", "users", 200, self.admin).json()), 3)
        self.request("GET", other, 403, self.anna)
        self.request("PUT", other, 403, self.anna, {"name": "Другое имя"})
        self.request("DELETE", other, 403, self.anna)
        self.request("PUT", own, 400, self.anna, {"name": "Другое имя", "role": "admin"})
        self.request("PUT", own, 400, self.anna, {"name": "Другое имя", "user_type": None})
        self.assertEqual(self.request("GET", own, 200, self.anna).json()["name"], "Анна")
        self.assertEqual(self.request("GET", other, 200, self.admin).json()["name"], "Борис")
        updated = self.request("PUT", own, 200, self.anna, {"name": "Анна А.", "user_type": "vip"}).json()
        self.assertEqual((updated["name"], updated["role"], updated["user_type"]), ("Анна А.", "user", "vip"))

    def test_ownership_limits_and_history(self):
        anna = self.register(self.anna, "Анна")
        boris = self.register(self.boris, "Борис")
        self.request("GET", "scooters", 401)
        self.request("POST", "scooters", 403, self.anna, {"model": "Max", "charge_level": 30})
        scooter = self.request("POST", "scooters", 201, self.admin, {"model": "Max", "charge_level": 30}).json()
        path = f"scooters/{scooter['id']}"
        self.request("PUT", path, 403, self.anna, {"charge_level": 5})
        self.request("DELETE", path, 403, self.anna)
        self.request("POST", path + "/charge", 403, self.anna, {"amount": 5})
        self.request("POST", path + "/rent", 403, self.anna, {"user_id": boris["id"]})
        self.assertEqual(self.request("GET", path, 200, self.anna).json()["status"], "available")
        self.request("POST", path + "/rent", 200, self.anna, {})
        self.request("POST", path + "/return", 403, self.boris, {"battery_used": 11})
        self.request("PUT", path, 409, self.admin, {"charge_level": 10, "model": "Новая модель"})
        self.request("DELETE", path, 422, self.admin)
        self.request("DELETE", f"users/{anna['id']}", 422, self.admin)
        owned = self.request("GET", path, 200, self.anna).json()
        other = self.request("GET", path, 200, self.boris).json()
        self.assertEqual((owned["current_user_id"], owned["charge_level"], owned["model"]), (anna["id"], 30, "Max"))
        self.assertIsNone(other["current_user_id"])
        self.assertIsNone(other["current_user"])
        self.assertEqual(self.request("GET", "rentals", 200, self.boris).json(), [])
        returned = self.request("POST", path + "/return", 200, self.anna, {"battery_used": 11}).json()["scooter"]
        self.assertEqual((returned["status"], returned["charge_level"]), ("maintenance", 19))
        self.request("DELETE", path, 200, self.admin)
        rental, = self.request("GET", "rentals", 200, self.anna).json()
        self.assertEqual((rental["status"], rental["scooter_id"], rental["scooter_model"]), ("completed", None, "Max"))
        self.request("DELETE", f"users/{anna['id']}", 200, self.anna)
        self.request("GET", "users/me", 401, self.anna)
        historical, = self.request("GET", "rentals", 200, self.admin).json()
        self.assertEqual((historical["user_id"], historical["user_name"], historical["battery_used"]), (None, "Анна", 11))
