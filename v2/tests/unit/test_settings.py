from pathlib import Path

import pytest
from pydantic import ValidationError

from adlc.core.settings import Settings

NAMES = (
    "DATABASE_URL",
    "SENTRY_AUTH_TOKEN",
    "ELASTIC_URL",
    "ELASTIC_API_KEY",
    "JIRA_URL",
    "JIRA_PAT",
    "AWS_PROFILE",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


def env_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / ".env"
    path.write_text(text)
    return path


def test_values_are_read_but_never_printed(tmp_path: Path) -> None:
    path = env_file(tmp_path, "DATABASE_URL=db-fake-value\nSENTRY_AUTH_TOKEN=tok-fake-value\n")
    settings = Settings(_env_file=path)
    assert settings.database_url.get_secret_value() == "db-fake-value"
    for text in (
        repr(settings),
        str(settings),
        str(settings.model_dump()),
        settings.model_dump_json(),
    ):
        assert "fake-value" not in text


def test_empty_means_not_set(tmp_path: Path) -> None:
    path = env_file(tmp_path, "DATABASE_URL=x\nSENTRY_AUTH_TOKEN=\nPOSTGRES_USER=adlc\n")
    assert Settings(_env_file=path).sentry_auth_token is None


def test_missing_database_url_fails_without_echoing_values(tmp_path: Path) -> None:
    path = env_file(tmp_path, "SENTRY_AUTH_TOKEN=tok-fake-value\n")
    with pytest.raises(ValidationError, match="database_url") as caught:
        Settings(_env_file=path)
    assert "fake-value" not in str(caught.value)
