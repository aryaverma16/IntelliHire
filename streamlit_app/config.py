"""Shared configuration for all Streamlit interfaces."""

import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

API_HOST = os.getenv("INTELLIHIRE_API_HOST", "127.0.0.1")
API_PORT = os.getenv("INTELLIHIRE_API_PORT", "8001")


def _api_url() -> str:
    # Community Cloud secrets may not yet be exported when this module loads.
    if "INTELLIHIRE_API_URL" in os.environ:
        return os.environ["INTELLIHIRE_API_URL"]
    local_url = f"http://{API_HOST}:{API_PORT}"
    try:
        return st.secrets.get("INTELLIHIRE_API_URL", local_url)
    except FileNotFoundError:
        return local_url


API_URL = _api_url().rstrip("/")
