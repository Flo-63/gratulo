"""Die Tests lassen die Daten einer Installation im selben Ordner in Ruhe."""

import logging
import os
import socket
from pathlib import Path

import pytest

from app.core import constants, database
from app.core.database import engine
from app.helpers import mailer
from app.htmx import templates_htmx
from app.main import app

PROJEKT = Path(__file__).resolve().parents[2]


def test_datenbank_und_bilder_liegen_ausserhalb():
    assert "test" in engine.url.database
    assert database.default_sqlite_url != str(engine.url)
    for ordner in (templates_htmx.UPLOAD_DIR, mailer.UPLOADS_DIR):
        assert PROJEKT not in Path(ordner).resolve().parents
    [uploads] = [r.app for r in app.routes if getattr(r, "name", "") == "uploads"]
    assert PROJEKT not in Path(uploads.directory).resolve().parents


def test_keine_logdatei():
    logger = [logging.getLogger(), logging.getLogger("audit"), logging.getLogger("csp")]
    dateien = [
        h.baseFilename for lg in logger for h in lg.handlers if isinstance(h, logging.FileHandler)
    ]
    assert [d for d in dateien if PROJEKT in Path(d).parents] == []


def test_env_datei_wird_nicht_gelesen(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("GRATULO_PROBE=aus-der-datei\n")
    monkeypatch.chdir(tmp_path)
    constants.load_dotenv()
    assert "GRATULO_PROBE" not in os.environ


def test_kein_netz():
    with socket.socket() as s, pytest.raises(OSError, match="Kein Netz in Tests"):
        s.connect(("192.0.2.1", 25))
