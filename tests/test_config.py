"""Settings tests. Blank values in .env should behave like unset values."""

import pytest

from commute.config import Settings


@pytest.fixture(autouse=True)
def required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings requires these two values, so provide placeholders for every test."""
    monkeypatch.setenv("DIGITRANSIT_API_KEY", "test-key")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://placeholder@localhost/x")


def test_blank_model_falls_back_to_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """A bare MODEL= line in .env must not replace the default model with an empty string."""
    monkeypatch.setenv("MODEL", "")
    default = Settings.model_fields["model"].default
    assert Settings().model == default


def test_blank_groq_key_counts_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "")
    assert Settings().groq_api_key is None
