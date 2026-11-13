"""Tests des contrats C1 et C2. Lancer depuis ahead-ia : .venv\\Scripts\\python.exe -m pytest"""
import pytest
from pydantic import ValidationError

from ahead.contrats import Champ, EventCandidate, RawAnnouncement

RAW_ID = "5a1d2f0e-8c41-4e8e-b8a2-3c6f2b1d9e77"

# Exemple fictif de l'Annexe B §3.2
ANNONCE = {
    "raw_id": RAW_ID,
    "source_id": "src_example_summit_official",
    "source_url": "https://example-summit.org/press/2027-dates",
    "access_method": "html",
    "collected_at": "2026-11-08T06:02:11Z",
    "language": "en",
    "raw_text": "The Paris AI Investors Summit returns on 16-17 March 2027 at the Palais des Congrès, Paris.",
    "content_hash": "sha256:9c2b",
    "collector_version": "official_sites@0.3.1",
    "robots_allowed": True,
}


def fiche(**changements):
    """Fiche candidate valide inspirée de l'Annexe B §4.3, modifiable pour les tests."""
    base = {
        "candidate_id": "c0000000-0000-4000-8000-000000000001",
        "raw_ids": [RAW_ID],
        "pipeline_version": "0.1.0",
        "processed_at": "2026-11-08T06:05:40Z",
        "triage": {"is_event": "yes", "in_scope": True, "reason": "Annonce d'un sommet IA daté."},
        "fields": {
            "title": {"value": "Paris AI Investors Summit", "evidence": "The Paris AI Investors Summit",
                      "confidence": 0.95, "method": "llm"},
            "start_date": {"value": "2027-03-16", "evidence": "16-17 March 2027",
                           "confidence": 0.95, "method": "llm"},
            "city": {"value": "Paris", "evidence": "Palais des Congrès, Paris", "confidence": 0.9, "method": "llm"},
            "registration_deadline": {"value": None},
        },
        "classification": {"event_type": {"value": "summit", "confidence": 0.92},
                           "themes": [{"code": "ai_ml", "confidence": 0.95},
                                      {"code": "venture_capital", "confidence": 0.93}]},
        "routing": "needs_review",
    }
    base.update(changements)
    return base


def test_annonce_valide():
    assert RawAnnouncement.model_validate(ANNONCE).source_id == "src_example_summit_official"


def test_annonce_sans_contenu_refusee():
    with pytest.raises(ValidationError, match="raw_text ou structured_data"):
        RawAnnouncement.model_validate({**ANNONCE, "raw_text": None})


def test_fiche_valide():
    f = EventCandidate.model_validate(fiche())
    assert f.fields.registration_deadline.value is None  # absent = null, jamais deviné


def test_valeur_sans_preuve_refusee():
    with pytest.raises(ValidationError, match="valeur sans preuve"):
        Champ[str].model_validate({"value": "Paris", "confidence": 0.9, "method": "llm"})


def test_theme_hors_liste_refuse():
    classif = {"event_type": {"value": "summit", "confidence": 0.9},
               "themes": [{"code": "Intelligence artificielle", "confidence": 0.9}]}
    with pytest.raises(ValidationError):
        EventCandidate.model_validate(fiche(classification=classif))


def test_plus_de_trois_themes_refuse():
    themes = [{"code": c, "confidence": 0.9} for c in ["ai_ml", "data", "quantum", "space"]]
    with pytest.raises(ValidationError):
        EventCandidate.model_validate(fiche(classification={
            "event_type": {"value": "summit", "confidence": 0.9}, "themes": themes}))


def test_pas_un_evenement_doit_etre_rejete():
    triage = {"is_event": "no", "in_scope": False, "reason": "Offre d'emploi."}
    with pytest.raises(ValidationError, match="rejected"):
        EventCandidate.model_validate(fiche(triage=triage))
    EventCandidate.model_validate(fiche(triage=triage, routing="rejected", classification=None, fields={}))


def test_auto_publish_interdit_avec_drapeau():
    with pytest.raises(ValidationError, match="drapeaux"):
        EventCandidate.model_validate(fiche(routing="auto_publish", flags=["low_confidence"]))


def test_champ_inconnu_refuse():
    with pytest.raises(ValidationError):
        EventCandidate.model_validate(fiche(lieu="Paris"))


def test_pays_au_mauvais_format_refuse():
    champs = fiche()["fields"] | {"country_code": {"value": "France", "evidence": "Paris, France",
                                                   "confidence": 0.9, "method": "llm"}}
    with pytest.raises(ValidationError):
        EventCandidate.model_validate(fiche(fields=champs))
