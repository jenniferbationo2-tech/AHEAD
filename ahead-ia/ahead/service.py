"""
Le service HTTP du pôle IA : une seule application pour les routes de Jaurès (RAG) et de Jennifer (recommandation).

    python -m uvicorn ahead.service:app --port 8001        # documentation interactive : /docs

Le frontend ne l'appelle jamais : Steve -> API de Luc -> ce service, avec l'en-tête X-Internal-Key.
"""
import hmac
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date
from typing import Callable
from uuid import UUID

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ahead import contrats as c
from ahead.config import RACINE, charger_env, reglage
from ahead.embeddings import Embedder, embedder_par_defaut
from ahead.llm import LLM, GeminiLLM, llm_par_defaut
from ahead.rag.index import IndexSQLite, IndexVectoriel
from ahead.rag.recherche import rechercher
from ahead.rag.reponse import Assistant
from ahead.rag.synchro import SourceBackend, SourceEvenements, SourceIndisponible, indexer
from ahead.recommandation import VERSION_MODELE, repondre_c6


@dataclass
class Moteurs:
    """Tout ce dont le service a besoin. Les tests fournissent des versions factices."""
    embedder: Embedder
    index: IndexVectoriel
    llm: LLM | None = None
    source: SourceEvenements | None = None
    cle: str = ""
    aujourd_hui: Callable[[], date] = field(default=date.today)


def moteurs_par_defaut() -> Moteurs:
    charger_env()
    embedder = embedder_par_defaut()
    chemin = reglage("AHEAD_INDEX", str(RACINE / "donnees" / "index" / "rag.sqlite"))
    backend, cle = reglage("AHEAD_BACKEND_URL"), reglage("AHEAD_INTERNAL_KEY")
    # Rédaction par LLM : « auto » = seulement avec Gemini. Un modèle local sur processeur dépasse les 8 s du MVP.
    choix, llm = reglage("AHEAD_ASK_LLM", "auto").lower(), None
    if choix == "oui":
        llm = llm_par_defaut()
    elif choix == "auto" and reglage("GEMINI_API_KEY") and reglage("AHEAD_LLM", "auto") in ("auto", "gemini"):
        llm = GeminiLLM(reglage("GEMINI_API_KEY"), reglage("AHEAD_GEMINI_MODELE", "gemini-flash-latest"), delai_s=7)
    return Moteurs(embedder=embedder, index=IndexSQLite(chemin, embedder.nom, embedder.dimension), llm=llm,
                   source=SourceBackend(backend, cle) if backend else None, cle=cle)


class ErreurAPI(Exception):
    def __init__(self, statut: int, code: str, message: str, reessayer: bool = False):
        self.statut, self.code, self.message, self.reessayer = statut, code, message, reessayer


def _erreur(statut, code, message, reessayer=False, details=()):
    """Format d'erreur unique de l'Annexe B §9."""
    return JSONResponse({"error": {"code": code, "message": message, "details": list(details), "retryable": reessayer}}, statut)


def creer_app(moteurs: Moteurs | None = None) -> FastAPI:
    @asynccontextmanager
    async def vie(app: FastAPI):
        app.state.moteurs = moteurs or moteurs_par_defaut()   # le modèle est chargé une fois, au démarrage
        yield

    app = FastAPI(title="AHEAD — service IA", version="1.0.0", lifespan=vie)

    def m(request: Request) -> Moteurs:
        return request.app.state.moteurs

    def autorise(request: Request, moteurs: Moteurs = Depends(m)) -> Moteurs:
        recue = request.headers.get("X-Internal-Key", "")
        if moteurs.cle and not hmac.compare_digest(recue.encode(), moteurs.cle.encode()):
            raise ErreurAPI(401, "UNAUTHORIZED", "En-tête X-Internal-Key absent ou incorrect.")
        return moteurs

    @app.exception_handler(ErreurAPI)
    async def _(request, e: ErreurAPI):
        return _erreur(e.statut, e.code, e.message, e.reessayer)

    @app.exception_handler(RequestValidationError)
    async def _(request, e: RequestValidationError):
        details = [{"field": ".".join(str(x) for x in err["loc"] if x != "body"), "issue": err["msg"]} for err in e.errors()]
        return _erreur(422, "VALIDATION_ERROR", "La requête ne respecte pas le contrat.", details=details)

    @app.exception_handler(Exception)
    async def _(request, e: Exception):
        return _erreur(500, "INTERNAL_ERROR", "Erreur interne du service IA.", True)   # jamais la trace ni un secret

    @app.get("/v1/health")
    def health(moteurs: Moteurs = Depends(m)):
        return {"status": "ok", "embedding_model": moteurs.embedder.nom, "embedding_dim": moteurs.embedder.dimension,
                "chunks": moteurs.index.nombre(), "llm": moteurs.llm.nom if moteurs.llm else None,
                "recommendation_model": VERSION_MODELE, "schema_version": c.SCHEMA_VERSION}

    @app.post("/v1/embed")
    def embed(demande: c.DemandeEmbed, moteurs: Moteurs = Depends(autorise)) -> c.ReponseEmbed:
        return c.ReponseEmbed(model=moteurs.embedder.nom, dim=moteurs.embedder.dimension,
                              vectors=moteurs.embedder.encoder(demande.texts, demande.kind).tolist())

    @app.post("/v1/rag/index")
    def index(demande: c.DemandeIndex, moteurs: Moteurs = Depends(autorise)) -> c.ReponseIndex:
        if demande.events is not None:
            return indexer(demande.events, moteurs.index, moteurs.embedder)
        if moteurs.source is None:
            raise ErreurAPI(503, "BACKEND_NOT_CONFIGURED", "AHEAD_BACKEND_URL n'est pas défini : envoyer events.")
        try:
            return indexer(moteurs.source.modifies_depuis(demande.updated_since), moteurs.index, moteurs.embedder)
        except SourceIndisponible as e:
            raise ErreurAPI(503, "BACKEND_UNAVAILABLE", str(e), True) from e

    @app.delete("/v1/rag/index/{event_id}", status_code=204)
    def retirer(event_id: UUID, moteurs: Moteurs = Depends(autorise)):
        moteurs.index.supprimer(event_id)     # déjà absent = déjà fait

    @app.post("/v1/search")
    def search(demande: c.DemandeRecherche, moteurs: Moteurs = Depends(autorise)) -> c.ReponseRecherche:
        return rechercher(demande, moteurs.index, moteurs.embedder, moteurs.aujourd_hui())

    @app.post("/v1/ask")
    def ask(demande: c.DemandeQuestion, moteurs: Moteurs = Depends(autorise)) -> c.ReponseQuestion:
        return Assistant(moteurs.index, moteurs.embedder, moteurs.llm).repondre(demande, moteurs.aujourd_hui())

    @app.post("/v1/recommend")
    def recommend(demande: c.DemandeRecommandation, moteurs: Moteurs = Depends(autorise)) -> c.ReponseRecommandation:
        if demande.events is not None:     # événements fournis : à vectoriser, donc plus lent
            return repondre_c6(demande, demande.events, moteurs.aujourd_hui(), moteurs.embedder)
        return repondre_c6(demande, moteurs.index.evenements(), moteurs.aujourd_hui(), moteurs.embedder, moteurs.index.vecteurs())

    return app


app = creer_app()
