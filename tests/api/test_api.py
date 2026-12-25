"""REST-API: Token holen, Mitglieder und Gruppen pflegen."""

import pytest

from app.core import models

pytestmark = pytest.mark.usefixtures("aufraeumen")
# Das Präfix steht im Router und beim Einbinden
MITGLIEDER, GRUPPEN = "/api/members/api/members/", "/api/groups/api/groups/"
KIM = {"firstname": "Kim", "lastname": "Beispiel", "email": "kim@example.com", "gender": "w",
       "birthdate": "1990-03-10", "member_since": "2015-06-01"}  # fmt: skip


def token(client, passwort="nur-fuer-tests"):
    return client.post(
        "/api/auth/api/auth/token", data={"username": "service_api", "password": passwort}
    )


@pytest.fixture
def api(client):
    kopf = {"Authorization": f"Bearer {token(client).json()['access_token']}"}
    return lambda methode, pfad, **mehr: client.request(methode, pfad, headers=kopf, **mehr)


def test_token_nur_mit_passwort(client):
    assert token(client).json()["token_type"] == "bearer"
    assert token(client, "falsch").status_code == 401


def test_mitglied_anlegen_lesen_aendern(api):
    antwort = api("POST", MITGLIEDER, json=KIM)
    # Heute 200, die Beschreibung der API nennt 201
    assert antwort.status_code == 200
    neu = antwort.json()
    assert neu.items() >= KIM.items() and neu["group"]["is_default"] and not neu["is_deleted"]
    pfad = f"{MITGLIEDER}{neu['id']}"
    assert api("GET", pfad).json() == neu
    geaendert = api("PUT", pfad, json={"firstname": "Kim Lea"}).json()
    # Nicht genannte Felder bleiben
    assert geaendert == {**neu, "firstname": "Kim Lea"}


def test_papierkorb(api):
    pfad = f"{MITGLIEDER}{api('POST', MITGLIEDER, json=KIM).json()['id']}"
    assert api("DELETE", pfad).status_code == 204
    assert api("GET", MITGLIEDER).json() == []
    assert [m["firstname"] for m in api("GET", MITGLIEDER, params={"deleted": "true"}).json()] == [
        "Kim"
    ]
    assert api("DELETE", pfad).status_code == api("PUT", pfad, json={}).status_code == 404
    assert api("POST", f"{pfad}/restore").json()["is_deleted"] is False
    assert api("POST", f"{pfad}/restore").status_code == 404
    assert len(api("GET", MITGLIEDER).json()) == 1


def test_endgueltig_loeschen(api, db):
    pfad = f"{MITGLIEDER}{api('POST', MITGLIEDER, json=KIM).json()['id']}"
    api("DELETE", pfad)
    assert api("DELETE", f"{pfad}/wipe", params={"force": "true"}).status_code == 204
    assert db.query(models.Member).count() == 0
    assert api("GET", pfad).status_code == 404


@pytest.mark.parametrize(
    "felder", [{"email": "kim"}, {"birthdate": "10.03.1990"}, {"firstname": None}]
)
def test_ungueltige_angaben(api, db, felder):
    assert api("POST", MITGLIEDER, json={**KIM, **felder}).status_code == 422
    assert db.query(models.Member).count() == 0


def test_gruppen(api):
    antwort = api("POST", GRUPPEN, json={"name": "Jugend"})
    assert antwort.status_code == 201
    gruppe = antwort.json()
    assert api("POST", GRUPPEN, json={"name": "Jugend"}).status_code == 400
    pfad = f"{GRUPPEN}{gruppe['id']}"
    assert api("PUT", pfad, json={"name": "Senioren"}).json()["name"] == "Senioren"
    m = api("POST", MITGLIEDER, json={**KIM, "group_id": gruppe["id"]}).json()
    assert m["group"]["name"] == "Senioren"
    assert api("PUT", f"{MITGLIEDER}{m['id']}", json={"group_id": 0}).json()["group"]["is_default"]
    assert api("DELETE", pfad).status_code == 204
    assert [g["name"] for g in api("GET", GRUPPEN).json()] == ["Standard"]
    assert len(api("GET", MITGLIEDER).json()) == 1


def test_alle_und_suche(api):
    for name, mail in [
        ("Zoe", "zoe@example.com"),
        ("Änne", "aenne@example.com"),
        ("Weg", "weg@example.com"),
    ]:
        m = api(
            "POST", MITGLIEDER, json={**KIM, "firstname": name, "lastname": name, "email": mail}
        ).json()
    api("DELETE", f"{MITGLIEDER}{m['id']}")

    def namen(pfad, **angaben):
        antwort = api("GET", MITGLIEDER + pfad, params=angaben)
        return (
            [x["firstname"] for x in antwort.json()]
            if antwort.status_code == 200
            else antwort.status_code
        )

    assert namen("") == ["Änne", "Zoe"]
    assert namen("", deleted="all") == ["Änne", "Weg", "Zoe"]
    assert namen("search", query="änn") == ["Änne"] and namen("search", query="ZOE@") == ["Zoe"]
    assert namen("search", query="weg") == 404
    assert namen("search", query="weg", include_deleted="true") == ["Weg"]


def test_aktives_mitglied_nur_mit_nachdruck_loeschen(api, db):
    pfad = f"{MITGLIEDER}{api('POST', MITGLIEDER, json=KIM).json()['id']}/wipe"
    assert api("DELETE", pfad).status_code == 400
    assert db.query(models.Member).count() == 1
    assert api("DELETE", pfad, params={"force": "true"}).status_code == 204
    assert api("DELETE", pfad).status_code == 404


def test_papierkorb_ohne_nachdruck_leeren(api, db):
    pfad = f"{MITGLIEDER}{api('POST', MITGLIEDER, json=KIM).json()['id']}"
    api("DELETE", pfad)
    assert api("DELETE", f"{pfad}/wipe").status_code == 204


def test_anleitung(client):
    for pfad in ("guide", "download"):
        antwort = client.get(f"/api/docs/api/docs/{pfad}")
        assert antwort.status_code == 200 and "API" in antwort.text


def test_standardgruppe_bleibt(api):
    [standard] = api("GET", GRUPPEN).json()
    assert api("DELETE", f"{GRUPPEN}{standard['id']}").status_code == 400
