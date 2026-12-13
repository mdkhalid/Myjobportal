import os

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://myjobportal:myjobportal_dev@localhost:15432/myjobportal_test",
)

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
