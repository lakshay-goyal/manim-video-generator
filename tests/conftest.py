"""A fresh Postgres database for each test that asks for one."""

import os
import uuid

import psycopg
import pytest

from server import containers
from server.database import Database, make_database
from tutor.llm import AgentError


def same(a, b) -> bool:
    """Whether two models are equal, apart from what Postgres rounds off times (microseconds)."""

    def equal(x, y):
        if isinstance(x, dict):
            return x.keys() == y.keys() and all(equal(x[k], y[k]) for k in x)
        if isinstance(x, list):
            return len(x) == len(y) and all(map(equal, x, y))
        return abs(x - y) < 1e-5 if isinstance(x, float) else x == y

    return equal(a.model_dump(), b.model_dump())


@pytest.fixture(scope="session")
def postgres():
    """Address of a server on which tests may create databases: TEST_DATABASE_URL or our container."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        with pytest.MonkeyPatch.context() as patch:
            patch.delenv("DATABASE_URL", raising=False)
            database = make_database()
        try:
            containers.ensure("db", "TEST_DATABASE_URL", database._answers)
        except AgentError as e:
            pytest.skip(f"needs Postgres: {e}")
        url = database._url
    return url


@pytest.fixture
def database(postgres):
    name = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(postgres, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
        database = Database(psycopg.conninfo.make_conninfo(postgres, dbname=name))
        try:
            database.check()
            yield database
        finally:
            database.close()
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
