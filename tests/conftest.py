import os
from pathlib import Path
from tempfile import TemporaryDirectory
from tempfile import NamedTemporaryFile

from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
import pytest

TEST_DIR = TemporaryDirectory(prefix="railconnect-tests-")
TEST_DB = Path(TEST_DIR.name) / "test_railconnect.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-not-for-production-123456789"
os.environ["ADMIN_EMAIL"] = "admin@railconnect.example"
os.environ["ADMIN_PASSWORD"] = "TestAdminPassword123!"

from app.config import get_settings
get_settings.cache_clear()
from app.database import get_session
from app.main import app

TEST_ENGINE = create_engine(f"sqlite:///{TEST_DB}", connect_args={"check_same_thread": False})


def override_session():
    with Session(TEST_ENGINE) as session:
        yield session


@pytest.fixture()
def client():
    SQLModel.metadata.drop_all(TEST_ENGINE)
    SQLModel.metadata.create_all(TEST_ENGINE)
    app.dependency_overrides[get_session] = override_session
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
