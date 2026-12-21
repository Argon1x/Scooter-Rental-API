from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url


@contextmanager
def temporary_database(base):
    url = make_url(base)
    if url.get_backend_name() != "postgresql":
        raise ValueError("The test database must be PostgreSQL 18")
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    name = "scooter_ci_" + uuid4().hex
    try:
        with admin.connect() as conn:
            version = int(conn.exec_driver_sql("SHOW server_version_num").scalar_one())
            if version // 10000 != 18:
                raise ValueError(f"Expected PostgreSQL 18, server_version_num={version}")
            conn.exec_driver_sql(f"CREATE DATABASE {name}")
        try:
            yield url.set(database=name).render_as_string(hide_password=False)
        finally:
            with admin.connect() as conn:
                conn.exec_driver_sql(f"DROP DATABASE {name} WITH (FORCE)")
    finally:
        admin.dispose()
