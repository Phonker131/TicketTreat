"""Fail-closed authorization mode shared by the legacy API and website.

Only explicitly opted-in local development may disable production checks.
An absent or misspelled APP_ENV is a boot error, not a public API bypass.
"""
from __future__ import annotations

import os


def validate_app_env() -> None:
    environment = os.getenv("APP_ENV", "").strip().lower()
    if environment not in {"production", "staging", "development", "test"}:
        raise RuntimeError("APP_ENV must explicitly be production, staging, development or test")


def security_enabled() -> bool:
    environment = os.getenv("APP_ENV", "").strip().lower()
    unsafe = os.getenv("ALLOW_INSECURE_LOCAL_MODE", "").strip().lower() in {
        "1", "true", "yes", "on"
    }
    return not (environment == "development" and unsafe)
