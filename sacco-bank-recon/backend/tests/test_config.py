import pytest
from pydantic import ValidationError

from app.core.config import DEV_SECRET, Settings


def test_production_refuses_dev_secret():
    with pytest.raises(ValidationError):
        Settings(environment="production", secret_key=DEV_SECRET, cookie_secure=True)


def test_production_requires_secure_cookies():
    with pytest.raises(ValidationError):
        Settings(environment="production", secret_key="x" * 40, cookie_secure=False)


def test_ai_enabled_requires_key():
    with pytest.raises(ValidationError):
        Settings(ai_enabled=True, anthropic_api_key=None)


def test_core_runs_without_ai():
    s = Settings(ai_enabled=False, anthropic_api_key=None)
    assert s.ai_enabled is False
