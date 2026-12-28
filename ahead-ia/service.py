"""
Service HTTP de recommandation d'événements (contrat C6).

Expose un seul endpoint : POST /v1/recommend
Luc l'appelle avec un profil utilisateur en JSON et reçoit les événements recommandés.

Usage (depuis ahead-ia) :
    .venv\\Scripts\\python.exe -m uvicorn service:app --reload --port 8001

Documentation interactive (Swagger) disponible sur : http://localhost:8001/docs

Choix techniques par défaut (à discuter avec Luc) :
  - Les événements sont lus depuis les fichiers .jsonl locaux (donnees/evenements/).
    En production, ce sera remplacé par un appel à la base PostgreSQL de Luc.
  - Pas d'authentification pour l'instant (à ajouter avant le déploiement).
  - Port 8001 (pour ne pas entrer en conflit avec d'éventuels autres services sur 8000).
"""

from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from ahead.contrats import Evenement
from ahead.recommandation import Profil, Resultat, recommander

# ── Chargement des données ───────────────────────────────────────────
# On lit tous les fichiers .jsonl présents dans donnees/evenements/.
# Ajouter une nouvelle source = déposer un nouveau .jsonl dans ce dossier.

DOSSIER_EVENEMENTS = Path(__file__).resolve().parent / "donnees" / "evenements"


def charger_evenements() -> list[Evenement]:
    evenements = []
    for fichier in sorted(DOSSIER_EVENEMENTS.glob("*.jsonl")):
        with fichier.open(encoding="utf-8") as f:
            for ligne in f:
                ligne = ligne.strip()
                if ligne:
                    try:
                        evenements.append(Evenement.model_validate_json(ligne))
                    except Exception as exc:
                        # Une fiche malformée ne bloque pas le démarrage.
                        print(f"⚠ Fiche ignorée dans {fichier.name} : {exc}")
    return evenements


# Chargement au démarrage du service (mise en cache en mémoire).
# Pour recharger les données sans redémarrer, appeler POST /v1/reload.
_evenements: list[Evenement] = []


# ── Application FastAPI ──────────────────────────────────────────────

app = FastAPI(
    title="AHEAD — Moteur de pertinence",
    description=(
        "Recommande des événements tech à un utilisateur à partir de son profil. "
        "Contrat C6, Annexe B §8.2 du cahier des charges AHEAD."
    ),
    version="0.1.0",
)


@app.on_event("startup")
def startup():
    global _evenements
    _evenements = charger_evenements()
    print(f"✓ {len(_evenements)} événements chargés depuis {DOSSIER_EVENEMENTS}")


# ── Modèles de réponse ───────────────────────────────────────────────

class ReponseSante(dict):
    pass


# ── Endpoints ────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
def racine():
    return {"service": "AHEAD recommandation", "version": "0.1.0",
            "docs": "/docs", "sante": "/v1/health"}


@app.get("/v1/health", summary="Santé du service")
def sante():
    """Vérifie que le service tourne et indique combien d'événements sont en mémoire."""
    return {
        "status": "ok",
        "evenements_en_memoire": len(_evenements),
        "sources": [f.name for f in sorted(DOSSIER_EVENEMENTS.glob("*.jsonl"))],
    }


@app.post(
    "/v1/recommend",
    response_model=Resultat,
    summary="Recommander des événements pour un profil",
    response_description="Liste ordonnée des événements recommandés avec leurs raisons.",
)
def recommander_endpoint(profil: Profil, k: int = 5, aujourd_hui: date = None):
    """
    Prend un **profil utilisateur** et renvoie jusqu'à `k` événements recommandés,
    chacun accompagné de **raisons en mots** (jamais de score ni de pourcentage).

    Tous les champs du profil sont facultatifs :
    - `themes` : liste de codes de thèmes (ex. `["ai_ml", "data"]`)
    - `continents` : liste de continents (ex. `["europe", "africa"]`)
    - `event_types` : liste de types (ex. `["conference", "summit"]`)
    - `event_formats` : liste de formats (ex. `["online", "hybrid"]`)

    Un profil vide renvoie les `k` prochains événements sans filtre.

    Les codes autorisés sont dans `contracts/enums.json`.
    """
    if not _evenements:
        raise HTTPException(
            status_code=503,
            detail="Aucun événement en mémoire. Vérifiez que donnees/evenements/ contient des fichiers .jsonl.",
        )

    reference = aujourd_hui or date.today()

    try:
        resultat = recommander(profil, _evenements, reference, k=k)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur du moteur : {exc}")

    return resultat


@app.post(
    "/v1/reload",
    summary="Recharger les événements depuis les fichiers",
)
def recharger():
    """
    Relit tous les fichiers `.jsonl` de `donnees/evenements/` sans redémarrer le service.
    À appeler après avoir relancé un importateur (WikiCFP, Confs.tech…).
    """
    global _evenements
    _evenements = charger_evenements()
    return {"status": "ok", "evenements_en_memoire": len(_evenements)}
