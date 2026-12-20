from pathlib import Path

import pytest
from pydantic import ValidationError

from src.service.core.config import get_settings


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    for name in ("JWT_SECRET", "DATABASE_URL", "JWT_EXPIRE_MINUTES", "MODEL_DIR"):
        monkeypatch.delenv(name, raising=False)


def test_existing_env_keys_are_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    Path(".env").write_text(
        "STORAGE_BOX=test\nMASSIVE_API_KEY_FUTURES=test\n"
        "MODEL_DIR=demo\nJWT_SECRET=example-token\nDATABASE_URL=example-dsn\n"
        "JWT_EXPIRE_MINUTES=30\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("JWT_EXPIRE_MINUTES", "15")
    settings = get_settings()
    assert settings.jwt_expire_minutes == 15
    assert settings.model_dir == Path("demo")
    assert settings.jwt_secret and settings.jwt_secret.get_secret_value() == "example-token"
    assert settings.database_url and settings.database_url.get_secret_value() == "example-dsn"
    assert "example-token" not in repr(settings)
    assert "example-dsn" not in repr(settings)


def test_blank_settings_do_not_provide_credentials() -> None:
    Path(".env").write_text("JWT_SECRET=\nDATABASE_URL=\n", encoding="utf-8")
    settings = get_settings()
    assert settings.jwt_secret is None
    assert settings.database_url is None


def test_token_lifetime_must_be_positive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_EXPIRE_MINUTES", "0")
    with pytest.raises(ValidationError):
        get_settings()
