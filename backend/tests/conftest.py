import os
import sys
import tempfile
from pathlib import Path

import pytest

# Isolate test database and upload directory before importing app modules
_TEST_TMP = tempfile.TemporaryDirectory(prefix="thadam_test_", ignore_cleanup_errors=True)
_TEST_DB = Path(_TEST_TMP.name) / "thadam_test.db"
_TEST_UPLOADS = Path(_TEST_TMP.name) / "uploads"
_TEST_UPLOADS.mkdir(parents=True, exist_ok=True)

os.environ["THADAM_ENV"] = "test"
os.environ["THADAM_DATABASE_URL"] = f"sqlite:///{_TEST_DB}"
os.environ["THADAM_UPLOAD_DIR"] = str(_TEST_UPLOADS)
os.environ["THADAM_ENABLE_RATE_LIMIT"] = "false"
os.environ["THADAM_ENABLE_EXTERNAL_SEARCH"] = "false"

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from app.core.database import engine  # noqa: E402
from app.main import app, startup  # noqa: E402

startup()


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
    engine.dispose()


def login_headers(client: TestClient, identifier: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def admin_headers(client: TestClient) -> dict[str, str]:
    return login_headers(client, "admin", "Admin!2026")


@pytest.fixture(scope="session")
def investigator_headers(client: TestClient) -> dict[str, str]:
    return login_headers(client, "investigator", "Investigator!2026")


@pytest.fixture(scope="session")
def analyst_headers(client: TestClient) -> dict[str, str]:
    return login_headers(client, "analyst", "Analyst!2026")


@pytest.fixture(scope="session")
def researcher_headers(client: TestClient) -> dict[str, str]:
    return login_headers(client, "researcher", "Researcher!2026")


@pytest.fixture(scope="session")
def viewer_headers(client: TestClient) -> dict[str, str]:
    return login_headers(client, "viewer", "Viewer!2026")
