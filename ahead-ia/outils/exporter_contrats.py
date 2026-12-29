"""
Génère les fichiers partagés avec les autres pôles à partir des classes Python :
    contracts/raw_announcement.schema.json   (C1)
    contracts/event_candidate.schema.json    (C2)
    contracts/event.schema.json              (C3)
    contracts/rag_document.schema.json       (C4)
    contracts/embed_*, index_*, search_*, ask_*      (C4, requêtes et réponses du service RAG)
    contracts/recommendation_*.schema.json   (C6)
    contracts/enums.json                     (listes fermées)

Lancer depuis ahead-ia :
    .venv\\Scripts\\python.exe -m outils.exporter_contrats
"""
import json
from pathlib import Path

from ahead import contrats as c
from ahead.enums import en_json

DOSSIER = Path(__file__).resolve().parent.parent / "contracts"


# Nom du fichier -> classe Pydantic. Une seule table, réutilisée par les tests de conformité.
SCHEMAS = {
    "raw_announcement": c.RawAnnouncement,
    "event_candidate": c.EventCandidate,
    "event": c.Evenement,
    "validation_decision": c.DecisionValidation,
    "rag_document": c.RagDocument,
    "embed_request": c.DemandeEmbed,
    "embed_response": c.ReponseEmbed,
    "index_request": c.DemandeIndex,
    "index_response": c.ReponseIndex,
    "search_request": c.DemandeRecherche,
    "search_response": c.ReponseRecherche,
    "ask_request": c.DemandeQuestion,
    "ask_response": c.ReponseQuestion,
    "recommendation_request": c.DemandeRecommandation,
    "recommendation_response": c.ReponseRecommandation,
}


def contenu_attendu() -> dict[str, dict]:
    """Tous les fichiers de contracts/ tels qu'ils doivent être."""
    fichiers = {f"{nom}.schema.json": classe.model_json_schema() for nom, classe in SCHEMAS.items()}
    return fichiers | {"enums.json": en_json()}


def ecrire(nom, contenu):
    chemin = DOSSIER / nom
    chemin.write_text(json.dumps(contenu, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("écrit :", chemin.relative_to(DOSSIER.parent))


def main():
    DOSSIER.mkdir(exist_ok=True)
    for nom, contenu in contenu_attendu().items():
        ecrire(nom, contenu)


if __name__ == "__main__":
    main()
