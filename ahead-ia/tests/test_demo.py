"""La démonstration complète et les exemples partagés restent conformes aux contrats."""
import json

import pytest

from ahead.config import RACINE
from ahead.embeddings import FauxEmbedder
from outils.demo_bout_en_bout import conforme, derouler


def test_demo_de_bout_en_bout():
    echanges = derouler(FauxEmbedder(), dire=lambda *_: None)
    assert len(echanges) >= 14


SCHEMA_PAR_FICHIER = {"index": "index", "search": "search", "recommend": "recommendation"}


@pytest.mark.parametrize("chemin", sorted((RACINE / "samples").rglob("*.json")), ids=lambda p: p.name)
def test_exemples_conformes(chemin):
    if chemin.parent.name == "api":
        nom, sens, _ = chemin.name.split(".")
        schema = f"{SCHEMA_PAR_FICHIER.get(nom, 'ask')}_{sens}"
    else:
        schema = {"raw": "raw_announcement", "candidates": "event_candidate"}[chemin.parent.name]
    conforme(json.loads(chemin.read_text(encoding="utf-8")), schema)
