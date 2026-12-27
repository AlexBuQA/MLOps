import pytest
from fastapi.testclient import TestClient

from credit_scoring.api.app import app
from credit_scoring.features import EXAMPLE_APPLICATION


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def application():
    return dict(EXAMPLE_APPLICATION)
