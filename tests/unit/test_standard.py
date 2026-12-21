"""Gemeinsame Dateien aus dev-standard sind unverändert (standard.lock).

Schlägt der Test an, wurde eine gemeinsame Datei im Projekt geändert. Die Änderung gehört nach
dev-standard und kommt von dort mit `standard.py uebernehmen` zurück.
"""

import hashlib
import json
import tomllib
from pathlib import Path

PROJEKT = Path(__file__).resolve().parents[2]


def test_gemeinsame_dateien_unveraendert():
    lock = json.loads((PROJEKT / "standard.lock").read_text(encoding="utf-8"))
    abweichend = [
        datei
        for datei, summe in lock["dateien"].items()
        if hashlib.sha256((PROJEKT / datei).read_bytes()).hexdigest() != summe
    ]
    assert abweichend == []


def test_lock_passt_zur_auswahl():
    lock = json.loads((PROJEKT / "standard.lock").read_text(encoding="utf-8"))
    auswahl = tomllib.loads((PROJEKT / "standard.toml").read_text(encoding="utf-8"))
    pfade = auswahl["projekt"].get("pfade", {})
    erwartet = []
    for datei in auswahl["projekt"]["dateien"]:
        for von, nach in pfade.items():
            if datei.startswith(von):
                datei = nach + datei[len(von) :]
                break
        erwartet.append(datei)
    assert sorted(erwartet) == sorted(lock["dateien"])


def test_regeln_eingebunden_und_nicht_wiederholt():
    """Die CLAUDE.md bindet REGELN.md ein und nennt nur Besonderheiten, mit Erläuterung."""
    lock = json.loads((PROJEKT / "standard.lock").read_text(encoding="utf-8"))
    if "docs/REGELN.md" not in lock["dateien"]:
        return
    claude = (PROJEKT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "docs/REGELN.md" in [z.split("@")[-1].split("intern/")[-1] for z in claude.splitlines()]
    assert "## Besonderheiten" in claude and "## Vorschläge für den Standard" in claude
    regeln = {
        z.strip()
        for z in (PROJEKT / "docs/REGELN.md").read_text(encoding="utf-8").splitlines()
        if z.startswith("- ")
    }
    assert [z for z in claude.splitlines() if z.strip() in regeln] == []
