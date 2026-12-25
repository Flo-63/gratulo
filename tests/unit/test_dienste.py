"""Token, Verschlüsselung und Import ohne Oberfläche."""

import io
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import HTTPException, UploadFile
from sqlalchemy import text

from app.core.encryption import ALGORITHM, API_SECRET_KEY
from app.helpers.security_helper import set_password, verify_password
from app.services import auth_service, member_service


def token(**mehr):
    inhalt = {"sub": "service_api", "exp": datetime.now(UTC) + timedelta(minutes=5), **mehr}
    return inhalt


def test_token_gilt():
    assert (
        auth_service.verify_token(auth_service.create_access_token("service_api")) == "service_api"
    )


@pytest.mark.parametrize("kaputt", [
    jwt.encode(token(exp=datetime.now(UTC) - timedelta(minutes=1)), API_SECRET_KEY, ALGORITHM),
    jwt.encode(token(sub="anderer"), API_SECRET_KEY, ALGORITHM),
    jwt.encode(token(), "x" * 40, ALGORITHM),
    jwt.encode(token(), None, algorithm="none"),
    "kein-token",
], ids=["abgelaufen", "anderer Benutzer", "anderer Schluessel", "ohne Signatur", "kein Token"])  # fmt: skip
def test_ungueltige_token_abgelehnt(kaputt):
    with pytest.raises(HTTPException) as e:
        auth_service.verify_token(kaputt)
    assert e.value.status_code == 401


def test_passwort():
    abdruck = set_password("geheim-123")
    assert "geheim" not in abdruck
    assert verify_password("geheim-123", abdruck) and not verify_password("falsch", abdruck)


def csv(inhalt: str) -> UploadFile:
    return UploadFile(filename="m.csv", file=io.BytesIO(inhalt.encode("utf-8-sig")))


@pytest.mark.parametrize("trenner", [";", ","])
def test_csv_mit_beiden_trennzeichen(trenner):
    zeilen = member_service.parse_csv(
        csv(
            f"Vorname{trenner}Nachname{trenner}Email\nÄnne{trenner}Beispiel{trenner}a@example.test\n"
        )
    )
    assert len(zeilen) == 1
    assert "Änne" in zeilen[0].values() and "a@example.test" in zeilen[0].values()


def test_mailkennwort_liegt_verschluesselt_in_der_datenbank(db):
    from app.core.models import MailerConfig

    assert db.query(MailerConfig).first().smtp_password == "dummy"
    roh = db.execute(text("SELECT smtp_password FROM mailer_config")).scalar()
    assert b"dummy" not in bytes(roh)
