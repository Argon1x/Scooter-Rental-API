import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.accounts import AccountService
from app.database import Base, run_migrations
from app.exceptions import DomainRuleError, LoginTakenError
from app.repository import SqlAlchemyRepository
from app.service import RentalService


TEST_URL = os.getenv("TEST_POSTGRES_URL")


@unittest.skipUnless(TEST_URL, "Нужен TEST_POSTGRES_URL")
class PostgresRentalTests(unittest.TestCase):
    def setUp(self):
        self.schema = "scooter_test_" + uuid4().hex
        self.admin = create_engine(TEST_URL, isolation_level="AUTOCOMMIT")
        self.addCleanup(self.admin.dispose)
        if self.admin.dialect.name != "postgresql":
            self.fail("TEST_POSTGRES_URL должен указывать на PostgreSQL")
        with self.admin.connect() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {self.schema}")
        self.addCleanup(self.drop_schema)
        self.sessions = []
        self.accounts = []
        services = []
        for i in range(2):
            engine = create_engine(TEST_URL, connect_args={
                "application_name": f"{self.schema}_{i}",
                "options": f"-csearch_path={self.schema} -cstatement_timeout=10000",
            })
            self.addCleanup(engine.dispose)
            if i == 0:
                Base.metadata.create_all(engine)
            factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
            self.sessions.append(factory)
            repo = SqlAlchemyRepository(factory)
            service = RentalService(repo)
            services.append(service)
            self.accounts.append(AccountService(repo, service))
        self.a, self.b = services

    def drop_schema(self):
        with self.admin.connect() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {self.schema} CASCADE")

    def overlap(self, first, second):
        ready, release = Event(), Event()

        def hold_commit(session):
            session.flush()
            ready.set()
            if not release.wait(10):
                raise AssertionError("Не дождались конкурирующей операции")

        event.listen(self.sessions[0], "before_commit", hold_commit, once=True)
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(first)
                try:
                    self.assertTrue(ready.wait(5), "Первая транзакция не дошла до commit")
                    f2 = pool.submit(second)
                    query = text("""
                        SELECT EXISTS (
                            SELECT 1 FROM pg_stat_activity
                            WHERE application_name = :worker
                              AND cardinality(pg_blocking_pids(pid)) > 0
                        )
                    """)
                    with self.admin.connect() as conn:
                        deadline = time.monotonic() + 5
                        while not conn.scalar(query, {"worker": self.schema + "_1"}):
                            if f2.done():
                                f2.result()
                                self.fail("Вторая транзакция не дождалась первой")
                            if time.monotonic() >= deadline:
                                self.fail("Вторая транзакция не встретила блокировку в PostgreSQL")
                            time.sleep(0.01)
                finally:
                    release.set()
                f1.result()
                return f2
        finally:
            event.remove(self.sessions[0], "before_commit", hold_commit)

    def test_two_users_one_scooter(self):
        first = self.a.create_user("Пётр")
        second = self.b.create_user("Анна")
        scooter = self.a.create_scooter("Max", 90)
        other = self.overlap(
            lambda: self.a.rent_scooter(scooter.id, first.id),
            lambda: self.b.rent_scooter(scooter.id, second.id),
        )
        with self.assertRaises(DomainRuleError) as error:
            other.result()
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(self.b.get_scooter(scooter.id).current_user_id, first.id)
        self.assertEqual(len(self.a.list_rentals()), 1)

    def test_regular_limit_on_two_scooters(self):
        user = self.a.create_user("Анна")
        first = self.a.create_scooter("A")
        second = self.b.create_scooter("Б")
        other = self.overlap(
            lambda: self.a.rent_scooter(first.id, user.id),
            lambda: self.b.rent_scooter(second.id, user.id),
        )
        with self.assertRaises(DomainRuleError) as error:
            other.result()
        self.assertEqual(error.exception.status_code, 422)
        self.assertEqual(self.b.get_user(user.id).rented_scooter_ids, [first.id])
        self.assertEqual(self.b.get_scooter(second.id).status, "available")
        self.assertEqual(len(self.b.list_rentals()), 1)

    def test_rent_blocks_charge_update(self):
        user = self.a.create_user("Анна")
        scooter = self.a.create_scooter("Max", 90)
        other = self.overlap(
            lambda: self.a.rent_scooter(scooter.id, user.id),
            lambda: self.b.update_scooter(scooter.id, model="Другая", charge_level=15),
        )
        with self.assertRaises(DomainRuleError) as error:
            other.result()
        self.assertEqual(error.exception.status_code, 409)
        fresh = self.b.get_scooter(scooter.id)
        self.assertEqual((fresh.model, fresh.charge_level, fresh.status), ("Max", 90, "rented"))

    def test_return_then_charge(self):
        user = self.a.create_user("Анна")
        scooter = self.a.create_scooter("Max", 25)
        self.a.rent_scooter(scooter.id, user.id)
        other = self.overlap(
            lambda: self.a.return_scooter(scooter.id, battery_used=10),
            lambda: self.b.charge_scooter(scooter.id, amount=5),
        )
        updated = other.result()
        self.assertEqual((updated.charge_level, updated.status), (20, "available"))
        rental, = self.b.list_rentals()
        self.assertEqual((rental.status, rental.battery_used), ("completed", 10))

    def test_rent_blocks_downgrade_and_name_change(self):
        user = self.a.create_user("Анна", "vip")
        first = self.a.create_scooter("A")
        second = self.b.create_scooter("Б")
        self.a.rent_scooter(first.id, user.id)
        other = self.overlap(
            lambda: self.a.rent_scooter(second.id, user.id),
            lambda: self.b.update_user(user.id, name="Другое имя", user_type="regular"),
        )
        with self.assertRaises(DomainRuleError):
            other.result()
        fresh = self.b.get_user(user.id)
        self.assertEqual((fresh.name, fresh.user_type), ("Анна", "vip"))
        self.assertCountEqual(fresh.rented_scooter_ids, [first.id, second.id])

    def test_rent_blocks_user_deletion(self):
        user = self.a.create_user("Анна")
        scooter = self.a.create_scooter("Max")
        other = self.overlap(
            lambda: self.a.rent_scooter(scooter.id, user.id),
            lambda: self.b.delete_user(user.id),
        )
        with self.assertRaises(DomainRuleError):
            other.result()
        self.assertEqual(self.b.get_user(user.id).rented_scooter_ids, [scooter.id])
        self.assertEqual(self.b.get_scooter(scooter.id).current_user_id, user.id)


    def test_concurrent_signup_with_same_normalized_login(self):
        other = self.overlap(
            lambda: self.accounts[0].register("Анна", "Anna-1", "first-password"),
            lambda: self.accounts[1].register("Другая", "anna-1", "second-password"),
        )
        with self.assertRaises(LoginTakenError):
            other.result()
        self.assertEqual([(u.name, u.login) for u in self.b.list_users()], [("Анна", "anna-1")])
        self.assertIsNone(self.accounts[1].authenticate("anna-1", "second-password"))


@unittest.skipUnless(TEST_URL, "Нужен TEST_POSTGRES_URL")
class PostgresAccountMigrationTests(unittest.TestCase):
    def test_hw3_data_survives_upgrade_and_legacy_claim(self):
        admin = create_engine(TEST_URL, isolation_level="AUTOCOMMIT")
        self.addCleanup(admin.dispose)
        schema = "scooter_upgrade_" + uuid4().hex
        with admin.connect() as conn:
            conn.exec_driver_sql(f"CREATE SCHEMA {schema}")

        def drop():
            with admin.connect() as conn:
                conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")

        self.addCleanup(drop)
        target = make_url(TEST_URL).update_query_dict({"options": f"-csearch_path={schema}"})
        target_url = target.render_as_string(hide_password=False)
        engine = create_engine(target, hide_parameters=True)
        self.addCleanup(engine.dispose)
        run_migrations(target_url, revision="002")
        with engine.begin() as conn:
            legacy_id = conn.scalar(text(
                "INSERT INTO users (name, user_type) VALUES ('Анна', 'vip') RETURNING id"
            ))
            scooter_id = conn.scalar(text(
                "INSERT INTO scooters (model, charge_level, status, current_user_id) "
                "VALUES ('Max', 60, 'rented', :uid) RETURNING id"
            ), {"uid": legacy_id})
            conn.execute(text(
                "INSERT INTO rentals (user_id, scooter_id, user_name, scooter_model, status, battery_used) "
                "VALUES (:uid, :sid, 'Анна', 'Max', 'active', 0), "
                "       (:uid, :sid, 'Анна', 'Max', 'completed', 12)"
            ), {"uid": legacy_id, "sid": scooter_id})

        run_migrations(target_url)
        repo = SqlAlchemyRepository(sessionmaker(bind=engine, autoflush=False, expire_on_commit=False))
        service = RentalService(repo)
        accounts = AccountService(repo, service)
        legacy = service.get_user(legacy_id)
        self.assertEqual((legacy.name, legacy.user_type, legacy.login, legacy.role), ("Анна", "vip", None, "user"))
        self.assertEqual(legacy.rented_scooter_ids, [scooter_id])
        stranger = accounts.register("Анна", "anna", "password-for-test")
        self.assertNotEqual(stranger.id, legacy_id)
        self.assertEqual(service.list_rentals(stranger.id), [])
        linked = accounts.link_legacy_user(legacy_id, "anna-legacy", "legacy-password")
        self.assertEqual(accounts.authenticate("anna-legacy", "legacy-password").id, linked.id)
        service.return_scooter(scooter_id, battery_used=10, owner_id=linked.id)
        history = service.list_rentals(legacy_id)
        self.assertEqual([(r.status, r.battery_used) for r in history], [("completed", 10), ("completed", 12)])
        self.assertEqual(service.get_scooter(scooter_id).charge_level, 50)
