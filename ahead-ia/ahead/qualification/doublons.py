"""
Étape 5 — Doublons : la règle d'abord (titre normalisé + dates + ville), puis la similarité de sens.

- duplicate          : même titre, dates qui se chevauchent, même ville. Fusion sûre.
- possible_duplicate : très proche, mais un élément diffère ou manque. Un humain tranche.
- new                : tout le reste. Une autre année du même événement est une nouvelle édition.
"""
import uuid
from datetime import date, timedelta
from urllib.parse import urlparse

from ahead.contrats import Dedup, DedupMatch, Evenement, Fields
from ahead.embeddings import Embedder
from ahead.modeles import seuil_doublons
from ahead.referentiels import meme_nom_de_ville
from ahead.texte import titre_normalise

_VIDES = {"the", "conference", "conf", "summit", "of", "on", "and", "in", "for", "de", "la", "le", "et"}


def meme_ville(a: str | None, b: str | None) -> bool | None:
    """None = on ne sait pas (l'une des deux manque)."""
    if not a or not b:
        return None
    return meme_nom_de_ville(a, b)


def meme_site(a: str | None, b: str | None) -> bool:
    hote = lambda u: urlparse(u or "").netloc.lower().removeprefix("www.")
    return bool(hote(a)) and hote(a) == hote(b)


def se_chevauchent(d1: date, f1: date | None, d2: date, f2: date | None, marge: int = 0) -> bool:
    m = timedelta(days=marge)
    return d1 <= (f2 or d2) + m and d2 <= (f1 or d1) + m


def serie(titre: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, "ahead:serie:" + titre_normalise(titre))


def _mots_utiles(titre: str) -> set[str]:
    return set(titre_normalise(titre).split()) - _VIDES


def _proches(t1: str, t2: str) -> bool:
    """Un titre contient tous les mots utiles de l'autre (« Dutch AI Conference » / « The Dutch AI Conference Amsterdam »)."""
    a, b = _mots_utiles(t1), _mots_utiles(t2)
    return bool(a and b) and (a <= b or b <= a) and len(a & b) >= min(2, len(a), len(b))


def dedoublonner(champs: Fields, catalogue: list[Evenement], embedder: Embedder | None = None,
                 seuil: float | None = None) -> Dedup:
    if seuil is None:
        seuil = seuil_doublons(embedder.nom if embedder else "")   # propre à chaque modèle : voir modeles.toml
    titre, debut, fin = champs.title.value, champs.start_date.value, champs.end_date.value
    if not titre:
        return Dedup()
    norme, sures, possibles, series = titre_normalise(titre), [], [], None
    voisins = []
    for e in catalogue:
        meme_titre = titre_normalise(e.title) == norme
        if meme_titre:
            series = serie(titre)     # le même nom existe déjà : édition d'une série
        if not debut:
            if meme_titre or (meme_site(champs.official_url.value, e.official_url) and _proches(titre, e.title)):
                possibles.append(DedupMatch(event_id=e.event_id, similarity=0.7, method="rule"))
            continue
        ville = meme_ville(champs.city.value, e.city)
        if champs.date_precision.value == "month" or e.date_precision == "month":
            memes_dates = (debut.year, debut.month) == (e.start_date.year, e.start_date.month)
            exactes = False
        else:
            memes_dates = exactes = se_chevauchent(debut, fin, e.start_date, e.end_date)
        en_ligne = champs.event_format.value == "online" and e.event_format == "online"
        if meme_titre and exactes and (ville or en_ligne):
            sures.append(DedupMatch(event_id=e.event_id, similarity=1, method="rule"))
        elif meme_titre and memes_dates:
            possibles.append(DedupMatch(event_id=e.event_id, similarity=0.9, method="rule"))
        elif memes_dates and ville is not False and _proches(titre, e.title):
            possibles.append(DedupMatch(event_id=e.event_id, similarity=0.85, method="rule"))
        elif memes_dates and ville is not False and meme_site(champs.official_url.value, e.official_url):
            possibles.append(DedupMatch(event_id=e.event_id, similarity=0.85, method="rule"))
        elif memes_dates and (ville or en_ligne):
            voisins.append(e)

    if voisins and embedder and not sures:
        vecteurs = embedder.encoder([titre] + [e.title for e in voisins], "passage")
        for e, note in zip(voisins, vecteurs[1:] @ vecteurs[0]):
            if note >= seuil:
                possibles.append(DedupMatch(event_id=e.event_id, similarity=min(1, round(float(note), 3)), method="embedding"))
    if sures:
        return Dedup(status="duplicate", matches=sures, series_id=series)
    if possibles:
        possibles.sort(key=lambda m: -m.similarity)
        return Dedup(status="possible_duplicate", matches=possibles[:5], series_id=series)
    return Dedup(series_id=series)
