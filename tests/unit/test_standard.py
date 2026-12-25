"""Gemeinsame Dateien aus dev-standard sind unverändert (standard.lock).

Schlägt der Test an, wurde eine gemeinsame Datei im Projekt geändert. Die Änderung gehört nach
dev-standard und kommt von dort mit `standard.py uebernehmen` zurück.
"""

import hashlib
import json
import re
import tomllib
from datetime import date, datetime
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


def _auswahl() -> list[str]:
    """Einträge aus standard.toml am Ort im Projekt; „/“ am Ende meint den ganzen Ordner."""
    projekt = tomllib.loads((PROJEKT / "standard.toml").read_text(encoding="utf-8"))["projekt"]
    eintraege = []
    for eintrag in projekt["dateien"]:
        for von, nach in projekt.get("pfade", {}).items():
            if eintrag.startswith(von):
                eintrag = nach + eintrag[len(von) :]
                break
        eintraege.append(eintrag)
    return eintraege


def _gehoert(datei: str, eintrag: str) -> bool:
    return datei == eintrag or (eintrag.endswith("/") and datei.startswith(eintrag))


def test_lock_passt_zur_auswahl():
    dateien = json.loads((PROJEKT / "standard.lock").read_text(encoding="utf-8"))["dateien"]
    auswahl = _auswahl()
    assert [d for d in dateien if not any(_gehoert(d, e) for e in auswahl)] == []
    assert [e for e in auswahl if not any(_gehoert(d, e) for d in dateien)] == []


def test_gemeinsame_ordner_enthalten_nichts_eigenes():
    """Eigener Code gehört nicht in einen Ordner aus dev-standard. Hier fällt auch eine Datei auf,
    die es im Standard nicht mehr gibt: Sie wird von Hand gelöscht."""
    dateien = json.loads((PROJEKT / "standard.lock").read_text(encoding="utf-8"))["dateien"]
    fremd = [
        str(p.relative_to(PROJEKT))
        for ordner in _auswahl()
        if ordner.endswith("/")
        for p in (PROJEKT / ordner).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    ]
    assert [p for p in fremd if p not in dateien] == []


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


def _pruefdatum_fehler(text: str) -> str:
    """Sagt, was am Prüfdatum einer Ausnahme nicht stimmt; leer, wenn alles passt."""
    treffer = re.search(r"prüfen bis (\d{2}\.\d{2}\.\d{4})(?!\d)", text)
    if not treffer:
        return "Prüfdatum fehlt, erwartet „Grund (TT.MM.JJJJ, prüfen bis TT.MM.JJJJ)“"
    try:
        bis = datetime.strptime(treffer[1], "%d.%m.%Y").date()
    except ValueError:
        return f"Prüfdatum {treffer[1]} gibt es nicht"
    if bis < date.today():
        return f"Prüfdatum {treffer[1]} ist abgelaufen: Lücke neu bewerten, dann Datum oder Zeile ändern"
    return ""


def test_ausnahmen_haben_ein_gueltiges_pruefdatum():
    """Ausnahmen für bekannte Lücken in standard.toml, [sicherheit]: Keine wird vergessen."""
    standard = tomllib.loads((PROJEKT / "standard.toml").read_text(encoding="utf-8"))
    ausnahmen = standard.get("sicherheit", {}).get("ausnahmen", {})
    fehler = [f"{k}: {f}" for k, text in ausnahmen.items() if (f := _pruefdatum_fehler(text))]
    assert not fehler, "; ".join(fehler)
