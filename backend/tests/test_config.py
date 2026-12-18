from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings

SECRET = "x" * 32


def make_settings(**overrides):
    values = {"secret_key": SECRET, "data_dir": Path("/tmp/partstow-test-data")}
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_secret_key_is_required():
    with pytest.raises(ValidationError, match="secret_key"):
        Settings(_env_file=None, data_dir=Path("/tmp/data"))


def test_secret_key_file_is_loaded_and_trimmed(tmp_path):
    key_file = tmp_path / "secret"
    key_file.write_text(SECRET + "\n", encoding="utf-8")
    settings = Settings(_env_file=None, secret_key_file=key_file)
    assert settings.secret_key == SECRET


def test_secret_key_and_file_are_mutually_exclusive(tmp_path):
    key_file = tmp_path / "secret"
    key_file.write_text(SECRET, encoding="utf-8")
    with pytest.raises(ValidationError, match="mutually exclusive"):
        Settings(_env_file=None, secret_key=SECRET, secret_key_file=key_file)


def test_short_secret_key_is_rejected():
    with pytest.raises(ValidationError, match="at least 32"):
        Settings(_env_file=None, secret_key="short")


def test_defaults_match_contract():
    settings = make_settings()
    assert settings.database_url == "sqlite:////data/db/partstow.db"
    assert settings.base_url == "https://parts.example.com"
    assert settings.timezone == "Asia/Shanghai"
    assert settings.oidc_enabled is False
    assert settings.upload_max_size > 0
    assert settings.import_max_rows == 2000


def test_base_url_is_normalized_and_validated():
    assert (
        make_settings(base_url="https://parts.example.com/").base_url == "https://parts.example.com"
    )
    with pytest.raises(ValidationError, match="http"):
        make_settings(base_url="ftp://parts.example.com")


def test_postgresql_urls_select_psycopg_driver():
    settings = make_settings(database_url="postgresql://user:pass@db/partstow")
    assert settings.database_url == "postgresql+psycopg://user:pass@db/partstow"


def test_unsupported_database_url_is_rejected():
    with pytest.raises(ValidationError, match="sqlite or postgresql"):
        make_settings(database_url="mysql://user:pass@db/partstow")


def test_oidc_requires_client_configuration_when_enabled():
    with pytest.raises(ValidationError, match="OIDC"):
        make_settings(oidc_enabled=True)
    settings = make_settings(
        oidc_enabled=True,
        oidc_issuer_url="https://auth.example.com/",
        oidc_client_id="partstow",
        oidc_client_secret="secret",
    )
    assert settings.oidc_issuer_url == "https://auth.example.com"
    assert settings.oidc_redirect_uri == "https://parts.example.com/api/v1/auth/oidc/callback"


def test_oidc_client_secret_file_and_value_are_mutually_exclusive(tmp_path):
    secret_file = tmp_path / "oidc-secret"
    secret_file.write_text("secret", encoding="utf-8")
    with pytest.raises(ValidationError, match="mutually exclusive"):
        make_settings(
            oidc_enabled=True,
            oidc_issuer_url="https://auth.example.com",
            oidc_client_id="partstow",
            oidc_client_secret="value",
            oidc_client_secret_file=secret_file,
        )


def test_upload_extensions_are_normalized():
    settings = make_settings(upload_allowed_extensions="PDF, .csv  png")
    assert settings.allowed_extensions == frozenset({".pdf", ".csv", ".png"})


def test_cookie_secure_follows_base_url():
    assert make_settings(base_url="https://parts.example.com").cookie_secure is True
    assert make_settings(base_url="http://localhost:8080").cookie_secure is False


def test_timezone_must_be_valid():
    with pytest.raises(ValidationError, match="timezone"):
        make_settings(timezone="Mars/Olympus")


def test_trusted_proxies_are_parsed():
    settings = make_settings(trusted_proxies="127.0.0.1, 10.0.0.0/8 ,")
    assert settings.trusted_proxies_list == ("127.0.0.1", "10.0.0.0/8")


def test_digikey_credentials_must_be_configured_together(tmp_path):
    with pytest.raises(ValidationError, match="digikey_client_id"):
        make_settings(digikey_client_id="client-id")
    secret_file = tmp_path / "digikey-secret"
    secret_file.write_text("client-secret\n", encoding="utf-8")
    settings = make_settings(digikey_client_id="client-id", digikey_client_secret_file=secret_file)
    assert settings.digikey_configured is True
    assert settings.digikey_client_secret == "client-secret"


def test_external_api_defaults_are_bounded():
    settings = make_settings()
    assert settings.external_api_connect_timeout_seconds == 5
    assert settings.external_api_request_timeout_seconds == 15
    assert settings.external_api_max_retries == 2
    assert settings.external_api_max_page_size == 50
    with pytest.raises(ValidationError):
        make_settings(external_api_max_retries=9)
    with pytest.raises(ValidationError):
        make_settings(external_api_request_timeout_seconds=0)
