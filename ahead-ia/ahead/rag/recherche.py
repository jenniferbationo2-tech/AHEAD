"""Recherche hybride : filtres exacts, puis vecteurs + mots-clés fusionnés (Reciprocal Rank Fusion)."""
from datetime import date

from ahead.contrats import DemandeRecherche, Filtres, RagDocument, ReponseRecherche, ResultatRecherche
from ahead.embeddings import Embedder
from ahead.rag.document import citation
from ahead.rag.index import IndexVectoriel, filtres_par_defaut
from ahead.rag.question import comprendre

LARGEUR = 20   # candidats pris dans chaque liste avant fusion
K_RRF = 60     # constante usuelle de la méthode


def hybride(requete: str, filtres: Filtres, index: IndexVectoriel, embedder: Embedder, k: int,
            themes: list[str] = ()) -> list[tuple[str, float]]:
    """Un document bien classé dans PLUSIEURS listes passe devant un document premier dans une seule.
    `themes` : thèmes reconnus dans la requête ; ils forment une troisième liste, ils ne cachent rien."""
    vecteur = embedder.encoder([requete], "query")[0]
    listes = [index.par_vecteur(vecteur, filtres, max(LARGEUR, k)), index.par_mots(requete, filtres, max(LARGEUR, k))]
    if themes and not filtres.themes:
        listes.append(index.par_vecteur(vecteur, filtres.model_copy(update={"themes": list(themes)}), max(LARGEUR, k)))
    notes: dict[str, float] = {}
    for liste in listes:
        for rang, (chunk, _) in enumerate(liste):
            notes[chunk] = notes.get(chunk, 0) + 1 / (K_RRF + rang + 1)
    return sorted(notes.items(), key=lambda x: (-x[1], x[0]))[:k]


def completer_filtres(demandes: Filtres, requete: str, aujourd_hui: date) -> Filtres:
    """Ajoute les filtres lus dans la phrase (date, lieu, type, format, gratuité), sans écraser ceux de l'appelant.
    Le thème n'est PAS filtré ici : il guide le classement, une étiquette imprécise ne doit rien cacher."""
    lus = comprendre(requete, aujourd_hui).filtres
    ajouts = {}
    if not demandes.date_from and not demandes.date_to:
        ajouts |= {"date_from": lus.date_from, "date_to": lus.date_to}
    if not (demandes.city or demandes.country_code or demandes.continent):
        ajouts |= {n: getattr(lus, n) for n in ("city", "country_code", "continent")}
    for n in ("event_type", "event_format"):
        if not getattr(demandes, n):
            ajouts[n] = getattr(lus, n)
    if demandes.is_free is None:
        ajouts["is_free"] = lus.is_free
    return filtres_par_defaut(demandes.model_copy(update=ajouts), aujourd_hui)


def passage(doc: RagDocument) -> str:
    return doc.text.removeprefix("passage: ")


def rechercher(demande: DemandeRecherche, index: IndexVectoriel, embedder: Embedder, aujourd_hui: date) -> ReponseRecherche:
    filtres = completer_filtres(demande.filters, demande.query, aujourd_hui)
    resultats, themes = [], comprendre(demande.query, aujourd_hui).filtres.themes
    for chunk, note in hybride(demande.query, filtres, index, embedder, demande.top_k, themes):
        doc, _ = index.lire(chunk)
        resultats.append(ResultatRecherche(
            event_id=doc.event_id, score=round(note, 5), chunk_type=doc.chunk_type, title=doc.metadata.title,
            start_date=doc.metadata.start_date, verification_status=doc.metadata.verification_status,
            passage=passage(doc), citation=citation(doc)))
    return ReponseRecherche(results=resultats, model=embedder.nom,
                            applied_filters=filtres.model_dump(mode="json", exclude_defaults=True))
