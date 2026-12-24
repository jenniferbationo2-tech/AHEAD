"""
Synchronisation C4 : les événements publiés par Luc entrent dans l'index, les dépubliés en sortent.

Idempotent : rejouer le même lot ne change rien et ne recalcule aucun embedding.
"""
from datetime import datetime, timezone
from typing import Any, Iterable, Protocol

from pydantic import ValidationError

from ahead.contrats import Evenement, ReponseIndex
from ahead.embeddings import Embedder
from ahead.qualification.securite import injections
from ahead.rag.document import evenement_vers_rag_document
from ahead.rag.index import IndexVectoriel


class SourceEvenements(Protocol):
    """Là d'où viennent les événements C3 modifiés depuis une date."""
    def modifies_depuis(self, depuis: datetime) -> Iterable[dict[str, Any]]: ...


class SourceIndisponible(RuntimeError):
    pass


class SourceBackend:
    """La route de Luc : GET /internal/events?updated_since=… (Annexe B §6), pages {items, next_cursor}."""

    def __init__(self, url: str, cle: str = "", client=None):
        import httpx
        self._httpx, self._client = httpx, client or httpx.Client(timeout=20)
        self._url, self._entetes = url.rstrip("/") + "/internal/events", {"X-Internal-Key": cle} if cle else {}

    def modifies_depuis(self, depuis):
        curseur = None
        while True:
            params = {"updated_since": depuis.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "limit": 200}
            if curseur:
                params["cursor"] = curseur
            try:
                r = self._client.get(self._url, params=params, headers=self._entetes)
                r.raise_for_status()
                page = r.json()
                yield from page["items"]
            except (self._httpx.HTTPError, KeyError, ValueError) as e:
                raise SourceIndisponible(f"backend : {type(e).__name__}") from e
            curseur = page.get("next_cursor")
            if not curseur:
                return


def _refus(e: Evenement) -> str | None:
    if e.verification_status in ("needs_review", "rejected"):
        return f"verification_status = {e.verification_status} : jamais indexé"
    # Titre, résumé... : un texte piégé ne doit pas atteindre l'assistant.
    libres = [e.title, e.short_description, e.why_important, e.venue_name, *e.keywords,
              *(o.name for o in e.organizers), *(f"{s.name} {s.title or ''} {s.organization or ''}" for s in e.speakers)]
    if any(injections(t) for t in libres):
        return "prompt_injection : texte suspect, à faire relire"
    return None


def indexer(evenements: Iterable[Evenement | dict[str, Any]], index: IndexVectoriel, embedder: Embedder) -> ReponseIndex:
    recus, supprimes, inchanges, refuses, a_vectoriser = 0, 0, 0, [], []
    connus = index.empreintes()
    for brut in evenements:
        recus += 1
        try:
            e = brut if isinstance(brut, Evenement) else Evenement.model_validate(brut)
        except ValidationError as err:
            # Un message non conforme n'empêche pas les autres d'entrer.
            detail = "; ".join(f"{'.'.join(map(str, x['loc']))} : {x['msg']}" for x in err.errors()[:3])
            identifiant = brut.get("event_id") if isinstance(brut, dict) else None
            refuses.append({"event_id": str(identifiant), "reason": detail})
            continue
        motif = None if e.publication_status != "published" else _refus(e)
        if e.publication_status != "published" or motif:
            supprimes += index.supprimer(e.event_id)
            if motif:
                refuses.append({"event_id": str(e.event_id), "reason": motif})
            continue
        doc = evenement_vers_rag_document(e)
        if connus.get(doc.chunk_id) == doc.text_hash:
            ancien, _ = index.lire(doc.chunk_id)
            index.ajouter(doc.model_copy(update={n: getattr(ancien, n) for n in ("embedding_model", "embedding_dim", "indexed_at")}), e)
            inchanges += 1    # métadonnées rafraîchies, vecteur conservé
        else:
            a_vectoriser.append((doc, e))
    if a_vectoriser:
        vecteurs = embedder.encoder([d.text for d, _ in a_vectoriser], "passage")
        maintenant = datetime.now(timezone.utc)
        for (doc, e), v in zip(a_vectoriser, vecteurs):
            index.ajouter(doc.model_copy(update={"embedding": v.tolist(), "embedding_model": embedder.nom,
                                                 "embedding_dim": embedder.dimension, "indexed_at": maintenant}), e)
    return ReponseIndex(received=recus, indexed=len(a_vectoriser), unchanged=inchanges, deleted=supprimes,
                        rejected=refuses, chunks_total=index.nombre())
