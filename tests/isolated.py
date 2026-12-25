import os

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.database import Base, run_migrations
from ci.database import temporary_database


def isolated_engine(case):
    base = os.getenv("TEST_POSTGRES_URL")
    if base:
        url = case.enterContext(temporary_database(base))
        run_migrations(url)
        engine = create_engine(url)
    else:
        engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
    case.addCleanup(engine.dispose)
    return engine
