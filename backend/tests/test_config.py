import pytest

from life200.core.config import Settings


def test_settings_read_prefixed_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIFE200_ENV", "test")
    monkeypatch.setenv("LIFE200_ANTHROPIC_API_KEY", "sk-secret")

    settings = Settings(_env_file=None)

    assert settings.env == "test"
    assert settings.anthropic_api_key is not None
    assert "sk-secret" not in repr(settings)  # SecretStr keeps keys out of logs
    assert settings.anthropic_api_key.get_secret_value() == "sk-secret"


def test_ai_is_for_everyone_unless_a_list_is_set() -> None:
    from life200.core.config import Settings

    assert Settings(ai_emails=None).ai_allowed_for("anyone@example.com")
    invited = Settings(ai_emails=" Me@Example.com, friend@example.com ")
    assert invited.ai_allowed_for("me@example.com")
    assert invited.ai_allowed_for("friend@example.com")
    assert not invited.ai_allowed_for("stranger@example.com")
    assert invited.ai_allowed_for("admin@example.com", is_admin=True)


def test_hosted_postgres_urls_get_the_psycopg_driver() -> None:
    from life200.core.config import Settings

    neon = "postgresql://u:p@ep-x.eu-west-2.aws.neon.tech/life200?sslmode=require"
    assert Settings(database_url=neon).database_url == (
        "postgresql+psycopg://u:p@ep-x.eu-west-2.aws.neon.tech/life200?sslmode=require"
    )
    assert Settings(database_url="postgres://u:p@h/db").database_url.startswith(
        "postgresql+psycopg://"
    )
