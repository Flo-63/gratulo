"""Import „ersetzen“: entweder ist der neue Bestand vollständig da oder der alte unverändert."""

import pytest
from sqlalchemy.exc import IntegrityError

from app.core import models
from app.core.database import SessionLocal
from app.services import group_service, member_service


def zeile(n, **felder):
    return {"firstname": f"Vor{n}", "lastname": f"Nach{n}", "email": f"p{n}@example.test",
            "gender": "d", "birthdate": "01.02.1990", "member_since": "", **felder}  # fmt: skip


def bestand():
    with SessionLocal() as s:
        return sorted((m.id, m.email, m.is_deleted) for m in s.query(models.Member))


@pytest.fixture
def alt(db):
    member_service.commit_members(db, [zeile(1), zeile(2)])
    yield bestand()
    db.rollback()
    db.query(models.Member).delete()
    db.commit()


def test_ersetzen(db, alt):
    member_service.commit_members(db, [zeile(3)])
    assert [m[1] for m in bestand()] == ["p3@example.test"]


def test_gleiche_adressen_erneut_importieren(db, alt):
    member_service.commit_members(db, [zeile(1), zeile(2)])
    assert [m[1] for m in bestand()] == ["p1@example.test", "p2@example.test"]


def test_abbruch_waehrend_des_einfuegens(db, alt, monkeypatch):
    class Absturz(BaseException):
        pass

    echt = group_service.get_default_group
    aufrufe = []

    def bricht_ab(s):
        aufrufe.append(1)
        if len(aufrufe) == 2:
            raise Absturz
        return echt(s)

    monkeypatch.setattr(group_service, "get_default_group", bricht_ab)
    with pytest.raises(Absturz):
        member_service.commit_members(db, [zeile(3), zeile(4)])
    assert bestand() == alt


def test_fehler_beim_speichern(db, alt):
    with pytest.raises(IntegrityError):
        member_service.commit_members(db, [zeile(3), zeile(4, firstname=None)])
    assert bestand() == alt
    # Die Sitzung ist danach weiter benutzbar
    assert db.query(models.Member).count() == 2
