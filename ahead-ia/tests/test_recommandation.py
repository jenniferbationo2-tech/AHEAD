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
        continent=continent, themes=list(themes), official_url=f"https://exemple.org/{uuid.uuid5(uuid.NAMESPACE_DNS, titre)}",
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


# ── Actions, contrat C6, garde-fous ─────────────────────────────────

def test_actions_fondees_sur_les_dates_de_la_fiche():
    from ahead.recommandation import actions
    dans = lambda j: AUJOURD_HUI + timedelta(days=j)
    codes = lambda e: [a.code for a in actions(e, AUJOURD_HUI)]
    base = evt("IA", jours=90)
    assert codes(base) == ["prepare"] and actions(base, AUJOURD_HUI)[0].deadline is None
    assert codes(base.model_copy(update={"registration_deadline": dans(20), "cfp_deadline": dans(5)})) == ["submit_talk", "register"]
    clos = actions(base.model_copy(update={"registration_deadline": dans(-3)}), AUJOURD_HUI)[0]
    assert clos.code == "prepare" and "closes" in clos.label
    assert codes(base.model_copy(update={"cfp_deadline": dans(-1)})) == ["prepare"]
    assert "reporté" in actions(base.model_copy(update={"event_status": "postponed"}), AUJOURD_HUI)[0].label


def test_c6_contraintes_et_exclusions():
    from ahead.contrats import DemandeRecommandation
    from ahead.embeddings import FauxEmbedder
    from ahead.recommandation import repondre_c6
    evts = [evt(f"IA {i}", jours=10 + i) for i in range(6)] + [evt("Archivé").model_copy(update={"publication_status": "archived"})]
    demande = DemandeRecommandation(profile={"themes": ["ai_ml"], "locations": {"countries": ["FR"]}},
                                    exclude_event_ids=[evts[0].event_id], limit=5, date_from=AUJOURD_HUI + timedelta(days=12))
    r = repondre_c6(demande, evts, AUJOURD_HUI, FauxEmbedder())
    rendus = {i.event_id for i in r.items}
    assert rendus == {e.event_id for e in evts[2:6]} and [i.rank for i in r.items] == [1, 2, 3, 4]
    assert all("%" not in x.label for i in r.items for x in i.reasons)


def test_similarite_ne_depasse_pas_un_theme_commun():
    un, deux = evt("Un", themes=["ai_ml"], jours=200), evt("Deux", themes=["ai_ml", "data"], jours=200)
    res = recommander(Profil(themes=["ai_ml", "data"]), [un, deux], AUJOURD_HUI, sens={str(un.event_id): 1.0})
    assert titres(res)[0] == "Deux"


def test_recommandation_sous_une_seconde():
    import time
    from ahead.contrats import DemandeRecommandation
    from ahead.embeddings import FauxEmbedder
    from ahead.recommandation import repondre_c6
    evts = [evt(f"IA {i}", jours=i % 300 + 1) for i in range(1000)]
    debut = time.perf_counter()
    repondre_c6(DemandeRecommandation(profile={"themes": ["ai_ml"]}), evts, AUJOURD_HUI, FauxEmbedder())
    assert time.perf_counter() - debut < 1


def test_elargissement_sans_effet_pas_annonce():
    res = recommander(Profil(themes=["ai_ml"], continents=["europe"]), [evt("Seul")], AUJOURD_HUI)
    assert titres(res) == ["Seul"] and res.relaxed_constraints == []


def test_meme_url_meme_date_une_seule_fiche_mais_deux_editions_restent():
    memes = [evt("AI Con"), evt("AI Con 2027"), evt("AI Con, édition suivante", jours=300)]
    memes = [e.model_copy(update={"official_url": "https://aicon.org/"}) for e in memes]
    assert len(titres(recommander(Profil(), memes, AUJOURD_HUI))) == 2
