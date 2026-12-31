import os
import sys

os.environ.setdefault("DB_BACKEND", "memory")
os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret-1234")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest  # noqa: E402

from app import db as dbmod  # noqa: E402
from app.services.store import store  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    dbmod.set_db(dbmod.MemoryDB())
    store._cached = None
    store._shortage_cache = None
    yield
