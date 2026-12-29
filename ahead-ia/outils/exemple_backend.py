"""
Exemple de backend : le code minimal pour brancher le service IA dans l'API de Luc. À copier et adapter.

    python -m uvicorn outils.exemple_backend:app --port 8000      # avec le service IA lancé sur 8001

Côté IA -> backend  : GET  /internal/events                       (le service IA vient chercher les événements)
Côté écran -> IA    : GET  /api/v1/events?q=...                   recherche
                      POST /api/v1/recommendations/preview        recommandations
                      POST /api/v1/assistant/ask                  assistant
Ici les événements viennent des fichiers donnees/evenements/ ; chez Luc, ils viendront de PostgreSQL.
"""
import hmac
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from ahead.config import charger_env, reglage
from ahead.service import evenements_locaux

charger_env()
SERVICE_IA = reglage("AHEAD_SERVICE_URL", "http://localhost:8001")
CLE = reglage("AHEAD_INTERNAL_KEY")
app = FastAPI(title="Exemple de backend AHEAD")

# ── 1. Ce que le service IA vient lire (contrat C4) ─────────────────
MODIFIE_LE = datetime.now(timezone.utc)      # chez Luc : la colonne updated_at de chaque événement
EVENEMENTS = {e["event_id"]: e | {"updated_at": MODIFIE_LE.isoformat()} for e in evenements_locaux()}


@app.get("/internal/events")
def evenements_modifies(updated_since: datetime, limit: int = 200, cursor: str | None = None, x_internal_key: str = Header("")):
    if not hmac.compare_digest(x_internal_key.encode(), CLE.encode()):
        raise HTTPException(401)
    # SQL équivalent : SELECT ... WHERE updated_at > :updated_since ORDER BY event_id LIMIT :limit OFFSET :cursor
    # Tous les statuts de publication, archivés compris : c'est ainsi que l'index apprend une suppression.
    modifies = sorted((e for e in EVENEMENTS.values() if datetime.fromisoformat(e["updated_at"]) > updated_since), key=lambda e: e["event_id"])
    debut = int(cursor or 0)
    fin = debut + limit
    return {"items": modifies[debut:fin], "next_cursor": str(fin) if fin < len(modifies) else None}


@app.post("/demo/archiver/{event_id}")
def archiver(event_id: str):
    """Simule une dépublication dans le back-office."""
    EVENEMENTS[event_id] |= {"publication_status": "archived", "updated_at": datetime.now(timezone.utc).isoformat()}
    return {"archived": event_id}


# ── 2. Ce que le backend demande au service IA ──────────────────────

def appeler_ia(route: str, corps: dict) -> dict:
    try:
        r = httpx.post(SERVICE_IA + route, json=corps, headers={"X-Internal-Key": CLE}, timeout=10)
    except httpx.HTTPError as e:
        raise HTTPException(503, "Service IA indisponible") from e      # l'écran propose de réessayer
    if r.status_code >= 400:
        raise HTTPException(r.status_code if r.status_code == 422 else 503, r.json().get("error"))
    return r.json()


@app.exception_handler(HTTPException)
async def erreur(_: Request, e: HTTPException):
    return JSONResponse({"error": e.detail}, e.status_code)


def carte(event_id: str) -> dict:
    """Le service IA renvoie des identifiants ; c'est la base du backend qui fait foi pour l'affichage."""
    e = EVENEMENTS[event_id]
    return {k: e.get(k) for k in ("event_id", "title", "event_type", "event_format", "start_date", "end_date", "city", "country_code",
                                  "themes", "event_status", "verification_status")}


@app.get("/api/v1/events")
def rechercher(q: str, limit: int = 20):
    r = appeler_ia("/v1/search", {"query": q, "top_k": limit})
    return {"items": [carte(x["event_id"]) for x in r["results"]], "next_cursor": None}      # le score n'est pas transmis


@app.post("/api/v1/recommendations/preview")
def recommander(profil: dict):
    r = appeler_ia("/v1/recommend", {"profile": profil, "limit": 5})
    return {"items": [carte(x["event_id"]) | {"recommendation_reasons": [y["label"] for y in x["reasons"]],
                                               "actions": x["actions"]} for x in r["items"]],
            "relaxed_constraints": r["relaxed_constraints"]}


@app.post("/api/v1/assistant/ask")
def demander(corps: dict):
    r = appeler_ia("/v1/ask", {"question": corps.get("question", ""), "language": corps.get("language", "fr")})
    return {k: r[k] for k in ("answer", "found", "citations", "unverified_cited")}
