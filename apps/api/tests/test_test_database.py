"""Tests that the test setup never points tests at Neon."""

import os

import pytest
from conftest import pytest_configure
from sqlalchemy.engine import make_url

NEON_URL = "postgresql+psycopg://u:p@ep-example.us-east-2.aws.neon.tech/minos"


def test_a_neon_test_database_url_is_refused(
    monkeypatch: pytest.MonkeyPatch, pytestconfig: pytest.Config
) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", NEON_URL)
    monkeypatch.setenv("DATABASE_URL", "unchanged")

    with pytest.raises(pytest.UsageError):
        pytest_configure(pytestconfig)

    assert os.environ["DATABASE_URL"] == "unchanged"


def test_a_neon_database_url_from_env_is_replaced_by_docker(
    monkeypatch: pytest.MonkeyPatch, pytestconfig: pytest.Config
) -> None:
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", NEON_URL)

    pytest_configure(pytestconfig)

    assert make_url(os.environ["DATABASE_URL"]).host == "localhost"
