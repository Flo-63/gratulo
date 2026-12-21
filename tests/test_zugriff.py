"""Ohne Anmeldung ist nur erreichbar, was ausdrücklich öffentlich ist."""

import re

import pytest

from app.api import auth_api, docs_api
from app.htmx import admin_users_htmx, jobs_htmx, members_htmx, templates_htmx
from app.main import app
from app.ui import auth_ui, jobs_ui, legal_ui, mailer_config_ui, main_ui, members_ui, templates_ui

ROUTER = (
    members_htmx.members_htmx_router,
    templates_htmx.templates_htmx_router,
    jobs_htmx.jobs_htmx_router,
    admin_users_htmx.admin_users_router,
    main_ui.main_ui_router,
    members_ui.members_ui_router,
    templates_ui.templates_ui_router,
    jobs_ui.jobs_ui_router,
    mailer_config_ui.mailer_config_ui_router,
    auth_ui.auth_ui_router,
    legal_ui.legal_ui_router,
)
# Eine neue öffentliche Adresse gehört bewusst hierher
OEFFENTLICH = {
    "/login", "/logout", "/2fa-verify", "/oauth/start", "/oauth/callback",
    "/legal/license", "/legal/privacy", "/legal/terms", "/up", "/csp-report",
}  # fmt: skip


def adressen():
    for router in ROUTER:
        for r in router.routes:
            yield from ((m, r.path) for m in r.methods - {"HEAD", "OPTIONS"})
    for pfad, methoden in app.openapi()["paths"].items():
        if "/api/auth/" not in pfad and "/api/docs/" not in pfad:
            yield from ((m.upper(), pfad) for m in methoden)


GESCHUETZT = sorted({(m, p) for m, p in adressen() if p not in OEFFENTLICH})


def test_router_vollstaendig():
    assert len(GESCHUETZT) > 50
    assert auth_api.auth_api_router.routes and docs_api.docs_api_router.routes


@pytest.mark.parametrize(("methode", "pfad"), GESCHUETZT)
def test_ohne_anmeldung_kein_zugriff(client, methode, pfad):
    antwort = client.request(methode, re.sub(r"\{[^}]*\}", "1", pfad))
    assert antwort.status_code in (303, 401, 403), antwort.status_code


@pytest.mark.parametrize("pfad", ["/login", "/legal/license", "/legal/privacy", "/legal/terms"])
def test_oeffentliche_seiten(client, pfad):
    assert client.get(pfad).status_code == 200


def test_up(client):
    antwort = client.get("/up")
    assert antwort.status_code == 200
    # Die Überwachung sucht genau diesen Text
    assert antwort.text == '{"status":"ok"}'


def test_falsches_passwort_meldet_nicht_an(client):
    antwort = client.post("/login", data={"username": "a@example.test", "password": "falsch"})
    assert antwort.status_code != 500
    assert client.get("/admin").status_code == 303
