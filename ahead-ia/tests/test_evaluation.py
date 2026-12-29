"""Évaluation C7 : les métriques sur des cas calculés à la main, l'honnêteté du rapport, la relecture humaine."""
import json
from datetime import date

import pytest
from conftest import JSONLD, annonce, evenement
from pydantic import ValidationError

from ahead.embeddings import FauxEmbedder
from ahead.evaluation import mesures as me
from ahead.evaluation import metriques as m
from ahead.evaluation.golden import LigneGolden, bilan, lire, lire_annonces
from ahead.evaluation.rapport import construire, en_markdown
from outils.valider_golden import corriger

SEUIL = {s.cle: s for s in m.SEUILS}


def ligne(raw, annotation="to_review", noms=("prefill:test",), **attendu):
    base = {"is_event": "yes", "in_scope": True, "fields": {"title": "Paris AI Investors Summit", "start_date": "2027-03-16", "city": "Paris"},
            "event_type": "summit", "themes": ["ai_ml", "venture_capital"]}
    return LigneGolden(raw_id=raw.raw_id, split="test", annotation=annotation, expected=base | attendu, annotators=list(noms),
                       annotated_at="2026-12-24", prefill_origin="test")


# ── Métriques ───────────────────────────────────────────────────────

def test_precision_rappel():
    assert m.precision_rappel([True, True, False, True], [True, False, True, True]) == (2 / 3, 2 / 3)
    assert m.precision_rappel([], []) == (None, None)


def test_f1():
    assert m.f1({1, 2}, {2, 3}) == 0.5
    assert m.f1(set(), set()) is None and m.f1({1}, set()) == 0
    macro, detail = m.f1_macro([{"a"}, {"a", "b"}], [{"a"}, {"a"}])
    assert detail == {"a": 1.0, "b": 0.0} and macro == 0.5
    assert m.f1_micro([{"a"}, {"a", "b"}], [{"a"}, {"a"}]) == 0.8


def test_rappel_a_k_et_rang():
    assert m.rappel_a_k([{"a", "b"}], [["a", "x", "b"]], 2) == 0.5
    assert m.rang_reciproque_moyen([{"b"}, {"z"}], [["a", "b"], ["a"]]) == 0.25


@pytest.mark.parametrize("champ, a, b, attendu", [
    ("title", "Dutch AI Conference", "Dutch AI Conference 2027", True), ("title", "AI", "AI Expo Africa", False),
    ("city", "San Diego, CA", "San Diego", True), ("city", "Cologne", "Köln", True), ("city", "Paris", "Lyon", False),
    ("official_url", "https://www.a.org/2027", "https://a.org", True), ("official_url", "https://a.org", "https://b.org", False),
    ("start_date", None, None, True), ("start_date", date(2027, 1, 1), None, False),
])
def test_comparaison_des_valeurs(champ, a, b, attendu):
    assert m.meme_valeur(champ, a, b) is attendu


def test_verdict_sans_arrondi_favorable():
    s = SEUIL["triage_precision"]
    assert [m.verdict(s, x) for x in (0.9, 0.8999, None)] == ["atteint", "non atteint", "non mesuré"]
    assert [m.verdict(SEUIL["fields_without_evidence"], x) for x in (0, 1)] == ["atteint", "non atteint"]


# ── Mesure de la chaîne et rapport ──────────────────────────────────

def test_mesurer_chaine_compte_juste_et_faux():
    bon, piege = annonce(donnees=JSONLD), annonce("Promo de la semaine sur les ordinateurs en boutique.")
    faux = annonce(donnees=JSONLD | {"name": "Autre Sommet IA"}, texte="Autre page.")
    lignes = [ligne(bon), ligne(piege, is_event="no", in_scope=False, fields={}, themes=None, event_type=None), ligne(faux)]
    r, erreurs = me.mesurer_chaine(lignes, {x.raw_id: x for x in (bon, piege, faux)}, FauxEmbedder())
    assert r["triage_precision"] == 1 and r["fields_without_evidence"] == 0
    assert r["fields_by_name"]["title"] == {"accuracy": 0.5, "n": 2} and r["fields_required_accuracy"] == 5 / 6
    assert "champ_faux:title" in {e["type"] for e in erreurs}


def test_rag_cite_et_refuse():
    cas = [me.CasRequete(id="q1", question="Quels sommets IA à Paris ?", expected_event_ids=[str(evenement().event_id)], must_contain=["Paris"]),
           me.CasRequete(id="p1", question="Quel temps fait-il ?", must_refuse=True)]
    r, erreurs = me.mesurer_rag(cas, [evenement()], FauxEmbedder(), date(2026, 12, 1))
    assert (r["rag_citation_accuracy"], r["rag_correct_refusals"], r["rag_faithfulness"], erreurs) == (1, 1, None, [])


def test_rapport_ne_confond_pas_officiel_et_indicatif():
    golden = {"total": 10, "validated": 0, "to_review": 10, "tags_manquants": []}
    r = construire({}, {"triage_precision": 0.8999}, [], golden, {"pipeline_version": "p", "embedding_model": "e", "llm": "aucun"}, date(2026, 12, 24))
    l = next(x for x in r["thresholds"] if x["metric"] == "triage_precision")
    assert (l["official"], l["official_verdict"], l["indicative_verdict"]) == (None, "non mesuré", "non atteint")
    assert r["go_no_go"].startswith("no_go")
    md = en_markdown(r)
    assert "0,899" in md and "0,900 | non atteint" not in md and "**0 relues par un humain**" in md


# ── Jeu de référence et relecture ───────────────────────────────────

def test_jeu_de_reference_conforme_et_honnete():
    lignes, annonces = lire(), lire_annonces()
    assert len(lignes) >= 100 and (not annonces or sum(l.raw_id in annonces for l in lignes) > len(lignes) / 2)
    assert len({l.raw_id for l in lignes}) == len(lignes)
    for l in lignes:   # aucune ligne validée sans le nom d'une personne
        assert l.annotation == "to_review" or any(not a.startswith("prefill:") for a in l.annotators)
    assert bilan(lignes)["total"] == len(lignes)


def test_validation_exige_une_personne():
    with pytest.raises(ValidationError, match="au moins une personne"):
        ligne(annonce(), annotation="validated")


def test_corriger_signe_et_verifie():
    l = corriger(ligne(annonce()), {"city": "Lyon", "start_date": "vide", "title": "?", "themes": "data"}, "jennifer", date(2026, 12, 26))
    assert l.annotation == "validated" and "jennifer" in l.annotators
    assert l.expected.fields.city == "Lyon" and l.expected.fields.start_date is None
    assert "title" not in json.loads(l.en_json())["expected"]["fields"] and l.expected.themes == ["data"]
    with pytest.raises(ValidationError):
        corriger(ligne(annonce()), {"themes": "hors_liste"}, "jennifer", date(2026, 12, 26))


def test_cas_de_test_designent_des_fiches_existantes():
    connus = {str(e.event_id) for e in me.lire_catalogue()}
    for chemin in (me.REQUETES, me.QUESTIONS):
        for c in me.lire_cas(chemin):
            assert set(c.expected_event_ids) <= connus and (c.expected_event_ids or c.must_refuse), c.id
