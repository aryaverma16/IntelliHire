"""Offline deployment checks. No credentials, model downloads or database calls."""

import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine


def test_cold_health_check_needs_no_models_or_database():
    # Isolate the import from test collection, which can preload ML libraries.
    check = """
import sys
from fastapi.testclient import TestClient
from app import database
from app.main import app

with TestClient(app) as client:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
assert database._engine is None
assert not {"sentence_transformers", "torch", "sklearn", "faster_whisper", "ctranslate2"} & sys.modules.keys()
"""
    subprocess.run(
        [sys.executable, "-c", check],
        cwd=Path(__file__).resolve().parents[1] / "backend",
        check=True,
        timeout=30,
    )


def test_neon_psycopg_url_preserves_tls_options():
    engine = create_engine(
        "postgresql+psycopg://ep-example-pooler.example.invalid:5432/portfolio"
        "?sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt&channel_binding=require"
    )
    try:
        _, options = engine.dialect.create_connect_args(engine.url)
        assert engine.dialect.driver == "psycopg"
        assert options["host"] == "ep-example-pooler.example.invalid"
        assert options["dbname"] == "portfolio"
        assert options["sslmode"] == "verify-full"
        assert options["sslrootcert"] == "/etc/ssl/certs/ca-certificates.crt"
        assert options["channel_binding"] == "require"
    finally:
        engine.dispose()


def test_streamlit_api_url_from_secrets_before_environment_export(tmp_path):
    # Use an isolated frontend config and synthetic secrets, with no project .env.
    import os
    import shutil

    source = Path(__file__).resolve().parents[1] / "streamlit_app" / "config.py"
    (tmp_path / "ui").mkdir()
    shutil.copyfile(source, tmp_path / "ui" / "config.py")
    (tmp_path / ".streamlit").mkdir()
    (tmp_path / ".streamlit" / "secrets.toml").write_text(
        'INTELLIHIRE_API_URL = "https://api.example.invalid/"\n'
    )
    subprocess.run(
        [sys.executable, "-c", "from ui.config import API_URL; assert API_URL == 'https://api.example.invalid'"],
        cwd=tmp_path,
        env={"HOME": str(tmp_path), "PATH": os.defpath},
        check=True,
        timeout=30,
    )
