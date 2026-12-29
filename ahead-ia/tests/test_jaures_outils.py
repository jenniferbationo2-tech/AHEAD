"""Synchronisation périodique, import des décisions humaines, accord entre relecteurs, choix du modèle d'embeddings."""
import json
from datetime import datetime, timezone

import pytest
from conftest import JSONLD, annonce
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ahead.contrats import DecisionValidation
from ahead.embeddings import FauxEmbedder
from ahead.evaluation.golden import accord
from ahead.rag.index import IndexSQLite
from ahead.service import Moteurs, creer_app
from outils import comparer_embeddings, importer_decisions, synchroniser

QUAND = "2026-12-28T10:00:00Z"


def decision(fiche, action="validate", **extra):
    return DecisionValidation(decision_id="d-1", candidate_id=str(fiche.candidate_id), action=action, author="validator:leonel", decided_at=QUAND, **extra)


def test_decision_devient_reference(chaine):
    raw = annonce(donnees=JSONLD)
    fiche = chaine.qualifier(raw)
    d = decision(fiche, "correct", changes=[{"field": "city", "before": "Paris", "after": "Lyon", "reason": "erreur"}])
    [ligne], messages = importer_decisions.importer([d], [fiche], [raw], [])
    assert messages == [] and ligne.annotation == "validated" and ligne.annotators == ["leonel"]
    assert ligne.expected.fields.city == "Lyon" and ligne.expected.fields.title == "Paris AI Investors Summit"
    assert "registration_deadline" not in ligne.expected.fields.model_fields_set      # vide = non annoté
    [gardee], messages = importer_decisions.importer([decision(fiche)], [fiche], [raw], [ligne])
    assert gardee.expected.fields.city == "Lyon" and "déjà relue" in messages[0]


def test_decisions_incompletes_refusees(chaine):
    fiche = chaine.qualifier(annonce(donnees=JSONLD))
    for action in ("reject", "merge"):
        with pytest.raises(ValidationError):
            decision(fiche, action)


def test_accord_entre_relecteurs(chaine):
    raw = annonce(donnees=JSONLD)
    fiche = chaine.qualifier(raw)
    [a], _ = importer_decisions.importer([decision(fiche)], [fiche], [raw], [])
    [b], _ = importer_decisions.importer([decision(fiche, "correct", changes=[{"field": "city", "after": "Lyon"}])], [fiche], [raw], [])
    r = accord([a], [b])
    assert r["annonces_communes"] == 1 and 0.8 < r["accord"] < 1 and r["desaccords"][0]["champ"] == "city"
    assert accord([a], [])["accord"] is None


def test_synchronisation_incrementale(monkeypatch, tmp_path):
    from conftest import evenement
    demandes = []

    class Luc:
        def modifies_depuis(self, depuis):
            demandes.append(depuis)
            return [json.loads(evenement().model_dump_json())]
    monkeypatch.setenv("AHEAD_BACKEND_URL", "http://luc")
    etat = tmp_path / "etat.txt"
    midi = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
    with TestClient(creer_app(Moteurs(FauxEmbedder(), IndexSQLite(modele="faux"), source=Luc()))) as client:
        assert synchroniser.synchroniser(client, etat=etat, maintenant=lambda: midi)["indexed"] == 1
        assert synchroniser.synchroniser(client, etat=etat, maintenant=lambda: midi)["unchanged"] == 1
    assert demandes[0].year == 2000 and demandes[1] == midi - synchroniser.RECOUVREMENT


def test_echec_de_synchro_ne_fait_pas_avancer_la_date(monkeypatch, tmp_path):
    import httpx
    monkeypatch.setenv("AHEAD_BACKEND_URL", "http://luc")
    etat = tmp_path / "etat.txt"
    client = httpx.Client(base_url="http://service", transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(httpx.HTTPStatusError):
        synchroniser.synchroniser(client, etat=etat)
    assert not etat.exists()


def test_seuil_de_doublons_conseille():
    seuil, rappel = comparer_embeddings.seuil_conseille(FauxEmbedder())
    assert 0 < seuil <= 1 and 0 <= rappel <= 1


def test_routes_modeles_et_reload(monkeypatch):
    from ahead import service
    from conftest import evenement
    monkeypatch.setattr(service, "evenements_locaux", lambda: [json.loads(evenement().model_dump_json()), {"event_id": "ligne illisible"}])
    with TestClient(creer_app(Moteurs(FauxEmbedder(), IndexSQLite(modele="faux")))) as c:
        r = c.post("/v1/reload").json()
        assert r["indexed"] == 1 and len(r["rejected"]) == 1
        m = c.get("/v1/models").json()
        assert m["embeddings"]["model"] == "faux-embedder" and set(m["llm"]) == {"tri", "extraction", "resume", "redaction"}


def test_fichiers_locaux_relus_sans_effet(tmp_path):
    """Deux sources avec le même identifiant : relire les fichiers ne change plus rien."""
    from ahead.rag.synchro import indexer
    from ahead.service import evenements_locaux
    from conftest import evenement
    (tmp_path / "a.jsonl").write_text(evenement().model_dump_json() + "\n{cassé\n", encoding="utf-8")
    (tmp_path / "b.jsonl").write_text(evenement(city="Lyon").model_dump_json() + "\n", encoding="utf-8")
    index = IndexSQLite(modele="faux")
    premier = indexer(evenements_locaux(tmp_path), index, FauxEmbedder())
    assert (premier.indexed, len(premier.rejected)) == (1, 1)
    assert indexer(evenements_locaux(tmp_path), index, FauxEmbedder()).unchanged == 1
