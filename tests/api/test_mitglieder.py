"""Mitglieder, Papierkorb, Gruppen, CSV-Prüfung und Abgleich."""

import re
from datetime import date

import pytest

from app.core import models
from app.core.constants import SYSTEM_GROUP_ID_ALL
from app.services import group_service, member_service, scheduler

pytestmark = pytest.mark.usefixtures("aufraeumen")


def bestand(db, **filter_):
    db.expire_all()
    return sorted(m.firstname for m in db.query(models.Member).filter_by(**filter_))


def reihenfolge(text, *namen):
    return sorted((n for n in namen if n in text), key=text.index)


def formular(**felder):
    return {"firstname": "Kim", "lastname": "Beispiel", "gender": "w", "email": "kim@example.com",
            "birthdate": "1990-03-10", "member_since": "2015-06-01", **felder}  # fmt: skip


def test_anlegen_und_aendern(angemeldet, db):
    antwort = angemeldet.post("/htmx/members/", data=formular())
    assert (antwort.status_code, antwort.headers["HX-Redirect"]) == (204, "/members")
    m = db.query(models.Member).one()
    assert (m.birthdate, m.member_since, m.group.is_default) == (
        date(1990, 3, 10),
        date(2015, 6, 1),
        True,
    )
    antwort = angemeldet.post(
        "/htmx/members/", data=formular(id=m.id, firstname="Kim Lea", member_since="")
    )
    assert antwort.status_code == 204
    db.expire_all()
    m = db.query(models.Member).one()
    assert (m.firstname, m.member_since) == ("Kim Lea", None)


def test_formular_zeigt_fehler(angemeldet, db):
    antwort = angemeldet.post(
        "/htmx/members/", data=formular(email="kim", member_since="1999-01-01")
    )
    assert antwort.status_code == 200
    assert "Ungültige E-Mail-Adresse" in antwort.text and "Eintritt vor" in antwort.text
    # Die Eingaben bleiben stehen
    assert 'value="Kim"' in antwort.text and 'value="1990-03-10"' in antwort.text
    assert bestand(db) == []


def test_ueber_80_nach_rueckfrage(angemeldet, db):
    alt = formular(birthdate="1940-01-01")
    antwort = angemeldet.post("/htmx/members/", data=alt)
    assert "über 80 Jahre" in antwort.text and bestand(db) == []
    # Noch einmal speichern schickt die versteckten Felder so mit, wie sie im Formular stehen
    versteckt = dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', antwort.text))
    assert versteckt == {"id": "", "confirmed_birthdate": "1940-01-01"}
    assert angemeldet.post("/htmx/members/", data={**alt, **versteckt}).status_code == 204
    # Beim Ändern anderer Angaben fragt die App nicht noch einmal, bei einem neuen Datum schon
    m = db.query(models.Member).one()
    assert (
        angemeldet.post("/htmx/members/", data={**alt, "id": m.id, "firstname": "Lea"}).status_code
        == 204
    )
    neu = {**alt, "id": m.id, "birthdate": "1930-01-01", "confirmed_birthdate": "1940-01-01"}
    assert "über 80 Jahre" in angemeldet.post("/htmx/members/", data=neu).text
    assert (
        "älter als 105"
        in angemeldet.post("/htmx/members/", data=formular(birthdate="1900-01-01")).text
    )


def test_sortieren_mit_fehlenden_angaben(angemeldet, mitglied):
    mitglied("Ohne", member_since=None)
    mitglied("Spaet", member_since=date(2020, 1, 1))
    mitglied("Frueh", member_since=date(2010, 1, 1))
    for spalte, erwartet in [
        ("member_since", ["Frueh", "Spaet", "Ohne"]),
        ("gibt-es-nicht", None),
        ("gender", None),
    ]:
        antwort = angemeldet.get("/htmx/members/list", params={"order_by": spalte})
        assert antwort.status_code == 200
        if erwartet:
            assert reihenfolge(antwort.text, "Ohne", "Spaet", "Frueh") == erwartet


def test_liste_suche_und_sortierung(angemeldet, mitglied):
    mitglied("Zoe", lastname="Aal")
    mitglied("Anton", lastname="Öhler")
    mitglied("Bert", lastname="Zahn")
    mitglied("Weg", is_deleted=True)

    def liste(**angaben):
        return reihenfolge(
            angemeldet.get("/htmx/members/list", params=angaben).text, "Zoe", "Anton", "Bert", "Weg"
        )

    assert liste() == ["Zoe", "Anton", "Bert"]
    assert liste(order_by="firstname", direction="desc") == ["Zoe", "Bert", "Anton"]
    assert liste(order_by="group_name") and liste(order_by="birthdate")
    assert liste(search="öhl") == ["Anton"] and liste(search="bert@") == ["Bert"]
    assert liste(deleted="true") == ["Weg"]
    assert set(liste(deleted="all")) == {"Zoe", "Anton", "Bert", "Weg"}


def test_papierkorb_und_zurueck(angemeldet, db, mitglied):
    m = mitglied("Kim")
    mitglied("Bleibt")
    antwort = angemeldet.delete(f"/htmx/members/{m.id}")
    assert antwort.status_code == 200 and "Kim" not in antwort.text and "Bleibt" in antwort.text
    db.refresh(m)
    assert m.is_deleted and m.deleted_at
    antwort = angemeldet.post(f"/htmx/members/{m.id}/restore", data={"deleted": "false"})
    assert antwort.status_code == 200 and "Kim" in antwort.text
    db.refresh(m)
    assert not m.is_deleted and m.deleted_at is None
    assert member_service.restore_member(db, m.id) is None


def test_endgueltig_loeschen(angemeldet, db, mitglied):
    m = mitglied("Weg", is_deleted=True)
    mitglied("Bleibt")
    assert (
        angemeldet.request(
            "DELETE", f"/htmx/members/{m.id}/wipe", data={"deleted": "true"}
        ).status_code
        == 200
    )
    assert bestand(db) == ["Bleibt"]


@pytest.mark.parametrize("pfad", ["/htmx/members/4711", "/htmx/members/groups/4711"])
def test_loeschen_unbekannt(angemeldet, pfad):
    assert angemeldet.delete(pfad).status_code == 404


@pytest.mark.parametrize(("geburt", "eintritt"), [
    ("2999-01-01", None), ("1990-01-01", "2999-01-01"), ("2015-01-01", "2014-01-01"), ("01.02.1990", None),
])  # fmt: skip
def test_unmoegliche_daten(db, geburt, eintritt):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as e:
        member_service.save_member(
            db, None, "Kim", "Beispiel", "w", "kim@example.com", geburt, eintritt, None
        )
    assert e.value.status_code == 400
    db.rollback()
    assert bestand(db) == []


def test_gruppen_anlegen_und_umbenennen(angemeldet, db):
    assert "Jugend" in angemeldet.post("/htmx/members/groups", data={"name": " Jugend "}).text
    assert angemeldet.post("/htmx/members/groups", data={"name": "Jugend"}).status_code == 400
    assert angemeldet.post("/htmx/members/groups", data={"name": " "}).status_code == 400
    g = db.query(models.Group).filter_by(name="Jugend").one()
    assert (
        "Senioren"
        in angemeldet.post(f"/htmx/members/groups/{g.id}", data={"name": "Senioren"}).text
    )
    assert SYSTEM_GROUP_ID_ALL not in [x.id for x in group_service.list_groups(db)]


def test_genau_eine_standardgruppe(angemeldet, db):
    alt = group_service.get_default_group(db).id
    angemeldet.post("/htmx/members/groups", data={"name": "Neu", "is_default": "true"})
    db.expire_all()
    assert [g.name for g in db.query(models.Group).filter_by(is_default=True)] == ["Neu"]
    angemeldet.post(f"/htmx/members/groups/{alt}", data={"name": "Standard", "is_default": "true"})
    db.expire_all()
    assert [g.id for g in db.query(models.Group).filter_by(is_default=True)] == [alt]


def test_gruppe_loeschen_verschiebt_die_mitglieder(angemeldet, db, mitglied):
    g = group_service.create_group(db, "Rennrad")
    mitglied("Kim", group_id=g.id)
    mitglied("Geloescht", group_id=g.id, is_deleted=True)
    vorlage = db.query(models.Template).first().id
    job = models.MailerJob(
        name="Rad", template_id=vorlage, selection="date1", cron="0 7 * * *", group_id=g.id
    )
    db.add(job)
    db.commit()
    scheduler.register_job(job)
    kennung = f"job_{job.id}"
    assert scheduler.get_scheduler().get_job(kennung)
    assert angemeldet.delete(f"/htmx/members/groups/{g.id}").status_code == 200
    db.expire_all()
    assert {(m.firstname, m.group.name) for m in db.query(models.Member)} == {
        ("Kim", "Standard"), ("Geloescht", "Standard")}  # fmt: skip
    # Die Aufträge der Gruppe gehen mit ihr
    assert db.query(models.MailerJob).count() == 0
    assert scheduler.get_scheduler().get_job(kennung) is None


def test_standardgruppe_und_systemgruppe_bleiben(angemeldet, db, mitglied):
    mitglied("Kim")
    for nummer in (group_service.get_default_group(db).id, SYSTEM_GROUP_ID_ALL):
        antwort = angemeldet.delete(f"/htmx/members/groups/{nummer}")
        assert antwort.status_code == 400 and "nicht gelöscht" in antwort.json()["detail"]
    assert bestand(db) == ["Kim"] and db.query(models.Group).count() == 2


def test_leere_gruppe_loeschen(angemeldet, db, mitglied):
    mitglied("Bleibt")
    g = group_service.create_group(db, "Leer")
    antwort = angemeldet.delete(f"/htmx/members/groups/{g.id}")
    assert antwort.status_code == 200 and "Leer" not in antwort.text
    assert bestand(db) == ["Bleibt"]


def zeile(**felder):
    return {"email": "Kim@Example.com", "firstname": "Kim", "lastname": "Beispiel",
            "member_since": "01.06.2015",
            "group_name": "", "group_id": "", "birthdate": "10.03.1990", "gender": "W", **felder}  # fmt: skip


def test_pruefung_ergaenzt_und_vereinheitlicht(db):
    [r] = member_service.validate_rows([zeile()], db)
    assert r["_errors"] == {} == r["_warnings"]
    assert (r["email"], r["gender"], r["group_name"]) == ("kim@example.com", "w", "Standard")


@pytest.mark.parametrize(("felder", "feld"), [
    ({"firstname": ""}, "firstname"), ({"lastname": ""}, "lastname"), ({"email": ""}, "email"),
    ({"email": "kim"}, "email"), ({"birthdate": ""}, "birthdate"), ({"birthdate": "1990-03-10"}, "birthdate"),
    ({"birthdate": "01.01.1900"}, "birthdate"), ({"member_since": "01.01.1999"}, "member_since"),
    ({"member_since": "gestern"}, "member_since"), ({"gender": "x"}, "gender"),
    ({"group_name": "Unbekannt"}, "group_name"), ({"group_id": "4711"}, "group_name"),
])  # fmt: skip
def test_pruefung_findet_fehler(db, felder, feld):
    [r] = member_service.validate_rows([zeile(**felder)], db)
    assert list(r["_errors"]) == [feld]


def test_pruefung_gruppe_und_familie(db):
    g = group_service.create_group(db, "Jugend")
    a, b = member_service.validate_rows(
        [zeile(group_name="jugend"), zeile(firstname="Lea", group_id=str(g.id))], db
    )
    assert a["group_id"] == b["group_id"] == g.id
    assert a["_errors"] == {} and "2x" in a["_warnings"]["email"]


def csv(*zeilen):
    kopf = "Email;Vorname;Nachname;Eintritt;Geburtstag;Geschlecht;Gruppe"
    return {"file": ("m.csv", "\n".join([kopf, *zeilen]).encode("utf-8-sig"), "text/csv")}


NEU = "neu@example.com;Neu;Beispiel;01.06.2015;10.03.1990;d;"
DA = "da@example.com;Da;Beispiel;01.06.2015;10.03.1990;d;"


def test_vorschau_aendert_nichts(angemeldet, db, mitglied):
    mitglied("Da")
    for pfad in ("import-validate", "sync-validate"):
        antwort = angemeldet.post(f"/htmx/members/{pfad}", files=csv(NEU))
        assert antwort.status_code == 200 and "neu@example.com" in antwort.text
    leer = {"file": ("m.csv", b"", "text/csv")}
    assert angemeldet.post("/htmx/members/import-validate", files=leer).status_code == 400
    assert bestand(db) == ["Da"]


def test_erneute_pruefung_uebernimmt_korrekturen(angemeldet):
    daten = {f"rows[0][{k}]": v for k, v in zeile(birthdate="falsch").items()}
    assert "ungültig" in angemeldet.post("/htmx/members/import-revalidate", data=daten).text
    daten["rows[0][birthdate]"] = "10.03.1990"
    assert "ungültig" not in angemeldet.post("/htmx/members/import-revalidate", data=daten).text


def test_import_mit_fehlern_aendert_nichts(angemeldet, db, mitglied):
    mitglied("Da")
    daten = {f"rows[0][{k}]": v for k, v in zeile(birthdate="falsch").items()}
    assert angemeldet.post("/htmx/members/import-commit", data=daten).status_code == 200
    assert bestand(db) == ["Da"]


def test_abgleich_teilt_auf(db, mitglied):
    mitglied("Da")
    mitglied("Fehlt")
    mitglied("Geloescht", is_deleted=True)
    rows = member_service.validate_rows(
        [zeile(email="DA@example.com"), zeile(email="neu@example.com")], db
    )
    ergebnis = member_service.sync_members(db, rows)
    assert [m.firstname for m in ergebnis["to_delete"]] == ["Fehlt"]
    assert [r["email"] for r in ergebnis["to_add"]] == ["neu@example.com"]
    assert [r["email"] for r in ergebnis["existing"]] == ["da@example.com"]


def abgleich(db, *rows):
    ergebnis = member_service.sync_members(db, member_service.validate_rows(list(rows), db))
    return {
        "weg": sorted(m.firstname for m in ergebnis["to_delete"]),
        "neu": sorted(r["firstname"] for r in ergebnis["to_add"]),
        "da": sorted(r["firstname"] for r in ergebnis["existing"]),
    }


def familie(name, geburtstag, **felder):
    return zeile(email="familie@example.com", firstname=name, birthdate=geburtstag, **felder)


def test_abgleich_mit_gemeinsamer_adresse(db, mitglied):
    for name, jahr in (("Mia", 1985), ("Tom", 1983), ("Lea", 2012)):
        mitglied(name, email="familie@example.com", birthdate=date(jahr, 3, 10))
    mia, tom, lea = (
        familie("Mia", "10.03.1985"),
        familie("Tom", "10.03.1983"),
        familie("Lea", "10.03.2012"),
    )
    assert abgleich(db, lea, tom, mia) == {"weg": [], "neu": [], "da": ["Lea", "Mia", "Tom"]}
    # Tom tritt aus, Ben kommt dazu
    ben = familie("Ben", "01.02.2015")
    assert abgleich(db, mia, lea, ben) == {"weg": ["Tom"], "neu": ["Ben"], "da": ["Lea", "Mia"]}


def test_abgleich_erkennt_geaenderte_angaben(db, mitglied):
    mitglied("Mia", email="familie@example.com", birthdate=date(1985, 3, 10))
    mitglied("Tom", email="familie@example.com", birthdate=date(1983, 3, 10))
    rows = familie("mia", "10.03.1985", lastname="Neuername"), familie("Thomas", "10.03.1983")
    assert abgleich(db, *rows) == {"weg": [], "neu": [], "da": ["Thomas", "mia"]}
    assert abgleich(db, familie("Mia", "11.03.1985"), rows[1])["neu"] == []


def test_abgleich_zwillinge_und_doppelte_zeilen(db, mitglied):
    mitglied("Ida", email="familie@example.com", birthdate=date(2012, 3, 10))
    ida, ole = familie("Ida", "10.03.2012"), familie("Ole", "10.03.2012")
    assert abgleich(db, ole, ida, dict(ida), dict(ole)) == {
        "weg": [],
        "neu": ["Ole"],
        "da": ["Ida"],
    }


def test_gemeinsame_adresse_im_formular(angemeldet, db, mitglied):
    mitglied("Mia", email="familie@example.com")
    daten = {"firstname": "Tom", "lastname": "Beispiel", "gender": "m", "email": "familie@example.com",
             "birthdate": "1983-03-10"}  # fmt: skip
    assert angemeldet.post("/htmx/members/", data=daten).status_code == 204
    assert bestand(db) == ["Mia", "Tom"]


def test_abgleich_uebernehmen(angemeldet, db, mitglied):
    mitglied("Da")
    weg = mitglied("Fehlt")
    neu = zeile(email="neu@example.com", firstname="Neu", gender="w")
    daten = {f"add[0][{k}]": v for k, v in neu.items()} | {f"delete_{weg.id}": "on"}
    assert angemeldet.post("/htmx/members/sync-commit", data=daten).status_code == 204
    assert bestand(db, is_deleted=False) == ["Da", "Neu"]
    # Entfernte landen im Papierkorb und gehen nicht verloren
    assert bestand(db, is_deleted=True) == ["Fehlt"]
    assert db.query(models.Member).filter_by(is_deleted=True).one().deleted_at


def test_abgleich_mit_fehlerhafter_zeile_bietet_nichts_an(angemeldet, mitglied):
    mitglied("Da")
    antwort = angemeldet.post(
        "/htmx/members/sync-validate", files=csv(NEU.replace("10.03.1990", "falsch"))
    )
    assert (
        "Bitte beheben Sie erst alle Fehler" in antwort.text and "sync-commit" not in antwort.text
    )


def test_namen_und_adresse_liegen_verschluesselt(db, mitglied):
    from sqlalchemy import text

    mitglied("Kim")
    [zeile_] = db.execute(text("SELECT firstname, lastname, email FROM members")).all()
    assert all(
        b"Kim" not in bytes(w) and b"Beispiel" not in bytes(w) and b"example" not in bytes(w)
        for w in zeile_
    )
