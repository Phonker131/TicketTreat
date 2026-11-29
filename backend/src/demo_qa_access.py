"""Explicitly scoped conveniences for the disposable payments QA environment.

This is deliberately not a generic staging/development authentication bypass:
the project *and* environment must match the isolated TicketTreat payments QA
resources and the separate switch must be enabled. It never creates sessions,
grants roles, or marks Stripe/KYC/legal verification as complete.
"""
from __future__ import annotations

import os


QA_PROJECT_ID = "921d3e43-9d08-4f99-9bf9-577c73052b5a"
QA_ENVIRONMENT_ID = "b7a49f2a-3f75-431b-9d59-b6619d920e0c"


def qa_relaxed_auth() -> bool:
    return (
        os.getenv("QA_RELAXED_AUTH", "").strip().lower() == "true"
        and os.getenv("APP_ENV", "").strip().lower() == "staging"
        and os.getenv("RAILWAY_PROJECT_ID", "") == QA_PROJECT_ID
        and os.getenv("RAILWAY_ENVIRONMENT_ID", "") == QA_ENVIRONMENT_ID
        and os.getenv("RAILWAY_ENVIRONMENT_NAME", "").strip().lower() == "qa"
        and os.getenv("STRIPE_CHECKOUT_MODE", "").strip().lower() == "test"
        and os.getenv("STRIPE_SANDBOX_ENABLED", "").strip().lower() == "true"
        and os.getenv("STRIPE_LIVE_CHECKOUT_APPROVED", "").strip().upper() != "YES"
    )
