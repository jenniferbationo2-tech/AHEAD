"""Tests du moteur de pertinence. Lancer depuis ahead-ia : .venv\\Scripts\\python.exe -m pytest"""
import uuid
from datetime import date, timedelta

from ahead.contrats import Evenement
from ahead.recommandation import Profil, recommander

AUJOURD_HUI = date(2026, 11, 28)


def evt(titre, jours=30, themes=("ai_ml",), continent="europe", fmt="in_person",
        type_="conference", statut="scheduled"):
    debut = AUJOURD_HUI + timedelta(days=jours)
    return Evenement(
        event_id=uuid.uuid5(uuid.NAMESPACE_DNS, titre), title=titre, event_type=type_,
        event_format=fmt, start_date=debut, end_date=debut, city="Ville", country_code="FR",
        continent=continent, themes=list(themes), official_url="https://exemple.org",
        event_status=statut,
        sources=[{"source_id": "test", "url": "https://exemple.org",
                  "observed_at": "2026-11-28T00:00:00Z", "kind": "official_site"}])


def titres(resultat):
    return [r.title for r in resultat.recommendations]


def test_evenement_passe_ou_annule_jamais_recommande():
    evts = [evt("Passé", jours=-5), evt("Annulé", statut="cancelled"), evt("OK")]
    assert titres(recommander(Profil(), evts, AUJOURD_HUI)) == ["OK"]


def test_contrainte_de_lieu_respectee():
    evts = [evt(f"Europe {i}") for i in range(5)] + [evt("Asie", continent="asia")]
    res = recommander(Profil(continents=["europe"]), evts, AUJOURD_HUI)
    assert "Asie" not in titres(res) and res.relaxed_constraints == []


def test_en_ligne_accessible_depuis_partout():
    evts = [evt("Webinaire", continent="online", fmt="online")]
    assert titres(recommander(Profil(continents=["africa"]), evts, AUJOURD_HUI, k=1)) == ["Webinaire"]


def test_relachement_annonce_quand_trop_peu_de_resultats():
    evts = [evt("Afrique", continent="africa")] + [evt(f"Europe {i}") for i in range(5)]
    res = recommander(Profil(continents=["africa"]), evts, AUJOURD_HUI)
    assert res.relaxed_constraints == ["location"]
    assert len(res.recommendations) == 5


def test_theme_commun_classe_en_premier():
    evts = [evt("Sécurité", themes=["cybersecurity"]), evt("IA", themes=["ai_ml"], jours=150)]
    res = recommander(Profil(themes=["ai_ml", "cybersecurity"]), evts, AUJOURD_HUI)
    assert titres(res)[0] == "Sécurité"  # même thèmes communs (1) mais plus proche dans le temps


def test_raisons_en_mots_sans_pourcentage():
    res = recommander(Profil(themes=["ai_ml"]), [evt("IA")], AUJOURD_HUI)
    raisons = res.recommendations[0].reasons
    assert raisons and all("%" not in r.texte for r in raisons)
    assert any(r.code == "theme_match" for r in raisons)


def test_le_score_ne_sort_pas():
    res = recommander(Profil(), [evt("IA")], AUJOURD_HUI)
    assert "score" not in res.recommendations[0].model_dump()
