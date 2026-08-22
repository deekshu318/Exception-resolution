"""Shared pytest setup for backend tests.

- Puts the backend directory on sys.path so `services`/`constants` import
  regardless of where pytest is invoked from.
- Provides one isolated, seeded SQLite database for the whole session so
  DB-backed tests never touch the real workbench.db.
"""
import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest


@pytest.fixture(scope="session", autouse=True)
def seeded_database():
    import database
    from database import init_db
    from services import exception_service

    tmp_db = os.path.join(tempfile.gettempdir(), "workbench_test_pytest.db")
    if os.path.exists(tmp_db):
        os.remove(tmp_db)
    database.DB_PATH = tmp_db

    init_db(reset=True)
    exception_service.seed_database(reset=True)
    yield


@pytest.fixture(autouse=True)
def hermetic_ai():
    """Force the AI service offline for every test, even if a real
    GEMINI_API_KEY exists in backend/.env. Tests that exercise the LLM
    seam stub their own client explicitly, so nothing here ever makes a
    network call."""
    from services import ai_service

    saved_key, saved_client = ai_service.GEMINI_API_KEY, ai_service._client
    ai_service.GEMINI_API_KEY = ""
    ai_service._client = None
    yield
    ai_service.GEMINI_API_KEY = saved_key
    ai_service._client = saved_client
