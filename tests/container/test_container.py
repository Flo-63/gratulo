"""Was nur mit Docker geht: alle Tests mit PostgreSQL, und das Image startet wie bei einer Installation."""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

PROJEKT = Path(__file__).resolve().parents[2]


def docker(*args: str) -> str:
    """Führt docker aus und gibt die Ausgabe zurück."""
    lauf = subprocess.run(["docker", *args], cwd=PROJEKT, capture_output=True, text=True)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    return lauf.stdout.strip()


def warten(bereit, name: str, sekunden: int = 60) -> None:
    """Wartet, bis `bereit()` stimmt; sonst zeigt der Fehler das Protokoll des Containers."""
    ende = time.monotonic() + sekunden
    while not bereit():
        if time.monotonic() > ende:
            log = subprocess.run(
                ["docker", "logs", "--tail", "40", name], capture_output=True, text=True
            )
            pytest.fail(f"{name} nicht bereit:\n{log.stdout}{log.stderr}")
        time.sleep(0.5)


@pytest.fixture
def container():
    """Startet Container mit eigenem Namen und zufälligem Port, danach sind sie wieder weg."""
    namen = []

    def _start(image: str, port: int, *optionen: str) -> tuple[str, str]:
        name = f"gratulo-test-{uuid.uuid4().hex[:8]}"
        namen.append(name)
        docker("run", "-d", "--name", name, "-p", f"127.0.0.1::{port}", *optionen, image)
        return name, docker("port", name, str(port)).splitlines()[0]

    yield _start
    for name in namen:
        docker("rm", "-f", "-v", name)


def test_alles_auch_mit_postgresql(container):
    name, adresse = container(
        "postgres:17-alpine", 5432, "-e", "POSTGRES_DB=gratulo_test", "-e", "POSTGRES_HOST_AUTH_METHOD=trust"
    )  # fmt: skip
    pruefen = ["docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"]
    warten(lambda: subprocess.run(pruefen, capture_output=True).returncode == 0, name)
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    umgebung["TEST_DB_URL"] = f"postgresql+psycopg2://postgres@{adresse}/gratulo_test"
    lauf = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/unit", "tests/api"],
        cwd=PROJEKT, env=umgebung, capture_output=True, text=True,
    )  # fmt: skip
    print(lauf.stdout.strip().splitlines()[-1])
    assert lauf.returncode == 0, lauf.stdout[-4000:]


@pytest.fixture(scope="module")
def image():
    """Baut das Image aus dem Arbeitsstand."""
    name = f"gratulo-test:{uuid.uuid4().hex[:8]}"
    docker("build", "-q", "-t", name, ".")
    yield name
    docker("image", "rm", "-f", name)


def test_image_startet_ohne_root_und_antwortet(image, container):
    werte = {
        "APP_SECRET": Fernet.generate_key().decode(),
        "JWT_SECRET_KEY": "nur-fuer-tests-" + "x" * 40,
        "SERVICE_USER_NAME": "service_api",
        "SERVICE_USER_PASSWORD": "nur-fuer-tests",
        "REDIS_URL": "redis://127.0.0.1:1/0",
    }
    name, adresse = container(
        image, 8000, *(t for k, v in werte.items() for t in ("-e", f"{k}={v}"))
    )

    def antwortet() -> bool:
        try:
            with urllib.request.urlopen(f"http://{adresse}/up", timeout=2) as antwort:  # noqa: S310 – eigener Container
                return json.load(antwort) == {"status": "ok"}
        except (OSError, urllib.error.URLError):
            return False

    warten(antwortet, name)
    assert docker("exec", name, "id", "-u") != "0"


def test_image_enthaelt_nur_die_app(image):
    """Keine Zugangsdaten, Datenbanken, Tests oder internen Dateien, auch wenn sie im Ordner liegen."""
    dateien = docker(
        "run", "--rm", "--entrypoint", "find", image, "/app", "-type", "f"
    ).splitlines()
    assert "/app/app/main.py" in dateien
    assert {d.split("/")[2] for d in dateien} == {"app", "frontend", "requirements.txt"}
    verboten = (".env", ".db", ".sqlite", ".sqlite3", ".key", ".pem", ".log")
    assert [d for d in dateien if d.endswith(verboten)] == []
