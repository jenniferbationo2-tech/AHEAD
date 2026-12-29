"""
Démonstration complète : annonce brute -> C2 -> C3 -> index -> recherche -> question citée -> recommandation.

    python -m outils.demo_bout_en_bout             # sans Internet ni LLM (le modèle d'embeddings doit être téléchargé)
    python -m outils.demo_bout_en_bout --ecrire    # enregistre aussi les échanges dans samples/

Trois annonces : l'exemple fictif de l'Annexe B, une vraie conférence de Confs.tech (licence MIT), une publicité fictive. La validation humaine et le backend
de Luc sont SIMULÉS ; tout le reste est le vrai code, appelé par HTTP comme le fera Luc.
La date du jour est figée pour que la démonstration donne toujours le même résultat.
"""
import argparse
import json
import sys

import jsonschema
from fastapi.testclient import TestClient

from ahead.config import RACINE
from ahead.contrats import RawAnnouncement
from ahead.embeddings import Embedder, embedder_par_defaut
from ahead.evaluation.mesures import JOUR_TEST, lire_catalogue
from ahead.qualification.orchestrateur import Chaine
from ahead.rag.index import IndexSQLite
from ahead.service import Moteurs, creer_app
from outils.simulateur_luc import publier

RAW = RACINE / "samples" / "raw"


def conforme(donnees: dict, schema: str) -> None:
    s = json.loads((RACINE / "contracts" / f"{schema}.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(s, format_checker=jsonschema.FormatChecker()).validate(donnees)


def derouler(embedder: Embedder, dire=print) -> dict[str, dict]:
    """Déroule tout et lève une erreur au premier écart. Renvoie les messages échangés (pour samples/)."""
    echanges: dict[str, dict] = {}

    def titre(texte):
        dire(f"\n{'─' * 88}\n{texte}\n{'─' * 88}")

    chaine = Chaine(embedder=embedder, aujourd_hui=lambda: JOUR_TEST)
    evenements = []
    titre("1. ANNONCES BRUTES (C1) -> FICHES CANDIDATES (C2), chaque valeur avec sa preuve")
    for chemin in sorted(RAW.glob("*.json")):
        raw = RawAnnouncement.model_validate_json(chemin.read_text(encoding="utf-8"))
        conforme(json.loads(chemin.read_text(encoding="utf-8")), "raw_announcement")
        fiche = chaine.qualifier(raw)
        donnees = json.loads(fiche.model_dump_json())
        conforme(donnees, "event_candidate")
        echanges[f"candidates/{chemin.name}"] = donnees
        dire(f"\n▪ {chemin.name}\n  tri : {fiche.triage.is_event} — {fiche.triage.reason}")
        for nom in ("title", "start_date", "end_date", "city", "country_code", "event_format", "price_min", "cfp_deadline"):
            c = getattr(fiche.fields, nom)
            if c.value is not None:
                dire(f"  {nom:13} {str(c.value):38} <- « {c.evidence[:60]} » ({c.method}, {c.confidence})")
        if fiche.classification:
            dire(f"  thèmes        {', '.join(f'{t.code} ({t.confidence})' for t in fiche.classification.themes)}")
        dire(f"  drapeaux      {fiche.flags or 'aucun'}\n  décision      {fiche.routing}")
        if fiche.routing != "rejected":
            evenements.append((fiche, raw))

    titre("2. VALIDATION HUMAINE (simulée) -> ÉVÉNEMENTS PUBLIÉS (C3)")
    publies = []
    for fiche, raw in evenements:
        if fiche.triage.is_event != "yes" or "missing_required" in fiche.flags:
            dire(f"  écartée par le validateur : {raw.raw_title} ({', '.join(fiche.flags)})")
            continue
        e = publier(fiche, raw, "validator:demo")
        donnees = json.loads(e.model_dump_json())
        conforme(donnees, "event")
        publies.append(donnees)
        dire(f"  publié : {e.title} — manque encore : {', '.join(e.missing_fields)}")
    if not publies:
        raise RuntimeError("aucun événement publié")

    app = creer_app(Moteurs(embedder, IndexSQLite(modele=embedder.nom), aujourd_hui=lambda: JOUR_TEST))
    with TestClient(app) as client:
        def appeler(route, corps, nom, schema):
            r = client.post(route, json=corps)
            r.raise_for_status()
            conforme(r.json(), f"{schema}_response")
            echanges[f"api/{nom}.request.json"], echanges[f"api/{nom}.response.json"] = corps, r.json()
            return r.json()

        titre("3. INDEXATION (C4) : les événements de la démo + le catalogue de test")
        deja = {(e["title"], e["start_date"]) for e in publies}
        lot = publies + [e.model_dump(mode="json") for e in lire_catalogue() if (e.title, e.start_date.isoformat()) not in deja]
        r = client.post("/v1/rag/index", json={"events": lot}).json()
        conforme(r, "index_response")
        encore = client.post("/v1/rag/index", json={"events": lot}).json()
        dire(f"  premier envoi : {r['indexed']} indexés ; même envoi répété : {encore['indexed']} indexé, {encore['unchanged']} inchangés")
        if encore["indexed"]:
            raise RuntimeError("l'indexation n'est pas idempotente")
        echanges["api/index.request.json"] = {"events": publies[:1]}

        titre("4. RECHERCHE : « rencontres IA et investisseurs à Paris au printemps »")
        r = appeler("/v1/search", {"query": "rencontres IA et investisseurs à Paris au printemps", "top_k": 3}, "search", "search")
        dire(f"  filtres compris : {r['applied_filters']}")
        for x in r["results"]:
            dire(f"  - {x['title']} ({x['start_date']})")
        if not r["results"] or r["results"][0]["title"] != publies[0]["title"]:
            raise RuntimeError("la recherche ne retrouve pas l'événement de la démo")

        titre("5. QUESTIONS À L'ASSISTANT : réponses citées, ou « je ne trouve pas »")
        for nom, question, attendu in (("ask", "Quel est le prix du Paris AI Investors Summit ?", True),
                                       ("ask_liste", "Quels événements IA en Afrique ?", True),
                                       ("ask_absent", "Qui sont les intervenants du Paris AI Investors Summit ?", False),
                                       ("ask_hors_sujet", "Quel temps fera-t-il à Paris demain ?", False)):
            r = appeler("/v1/ask", {"question": question}, nom, "ask")
            dire(f"\n  Q : {question}\n  R : " + r["answer"].replace("\n", "\n      "))
            for x in r["citations"]:
                dire(f"      source : {x['title']} — {x['official_url']} (champs : {', '.join(x['fields'])})")
            if r["found"] is not attendu:
                raise RuntimeError(f"réponse inattendue à : {question}")

        titre("6. RECOMMANDATION (C6) : thèmes IA et investissement, Europe")
        r = appeler("/v1/recommend", {"profile": {"themes": ["ai_ml", "venture_capital"], "locations": {"continents": ["europe"]}},
                                      "limit": 3}, "recommend", "recommendation")
        titres = {e["event_id"]: e["title"] for e in lot}
        for x in r["items"]:
            dire(f"\n  {x['rank']}. {titres[x['event_id']]}")
            for raison in x["reasons"]:
                dire(f"     parce que : {raison['label']}")
            for action in x["actions"]:
                dire(f"     à faire   : {action['label']}")
        if "score" in json.dumps(r) or "%" in json.dumps(r):
            raise RuntimeError("un score est sorti du moteur")
    dire("\nDémonstration terminée : tous les messages respectent contracts/*.schema.json.")
    return echanges


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ecrire", action="store_true", help="enregistre les échanges dans samples/")
    ecrire = p.parse_args().ecrire
    sys.stdout.reconfigure(encoding="utf-8")
    echanges = derouler(embedder_par_defaut())
    if ecrire:
        for nom, donnees in echanges.items():
            chemin = RACINE / "samples" / nom
            chemin.parent.mkdir(parents=True, exist_ok=True)
            chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"{len(echanges)} fichiers écrits dans samples/")


if __name__ == "__main__":
    main()
