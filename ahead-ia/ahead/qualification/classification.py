"""
Étape 4 — Classification : 1 type et 1 à 3 thèmes de la liste fermée.

Thèmes, du signal le plus fort au plus faible :
  1. un mot du thème dans le titre (de l'événement ou de la page) ;
  2. si le titre ne dit rien : un texte SATURÉ de mots du thème. Presque toutes les pages de conférences
     de développeurs citent l'IA quelques fois ; cela n'en fait pas des événements d'IA ;
  3. la similarité sémantique entre l'annonce et la description du thème.
Le sujet attribué par un annuaire (Confs.tech classe « DevOpsCon » dans « data ») n'est qu'un indice :
il ne suffit plus à lui seul quand le titre dit autre chose.
"""
import re
from dataclasses import dataclass

import numpy as np

from ahead.contrats import Classification
from ahead.embeddings import Embedder
from ahead.referentiels import DESCRIPTION_THEMES, MOTIFS_THEMES

SEUIL_THEME = 0.6        # en dessous, le thème n'est qu'une suggestion pour le validateur
DENSITE_FORTE = 0.04     # 4 mots du thème pour 100 mots de texte (réglé sur le lot dev du jeu de référence)
_CODES = list(DESCRIPTION_THEMES)
_cache_descriptions: dict[str, np.ndarray] = {}


@dataclass(frozen=True)
class Indice:
    code: str
    confiance: float
    origine: str   # titre, texte, annuaire, sens


def type_evenement(titre: str, texte: str = "") -> tuple[str, float]:
    regles = [
        (r"\b(international conference on|symposium|congr[èe]s|congress|colloque)\b", "scientific"),
        (r"\b(summit|sommet)\b", "summit"),
        (r"\bforum\b", "forum"),
        (r"\b(expo|salon|gitex|trade ?show|exhibition|foire|fair)\b", "trade_show"),
        (r"(conf\b|\bconf\w*|con\b|\bconference|\bconf[ée]rence|\bdays?\b|\bcamp\b|\btage\b)", "conference"),
    ]
    for motif, code in regles[:4]:
        if re.search(motif, titre, re.I):
            return code, 0.92
    conference_en_titre = re.search(regles[4][0], titre, re.I)
    tete = texte[:800]
    # Des articles soumis et évalués : le signe d'un congrès scientifique, même titré « Conference ».
    articles = len(re.findall(r"\b(?:papers?|proceedings|peer[- ]review\w*|abstracts?|actes)\b", texte[:3000], re.I))
    if articles >= 3:
        return "scientific", 0.7
    if conference_en_titre:
        return "conference", 0.92
    for motif, code in regles[:4]:
        if re.search(motif, tete, re.I):
            return code, 0.65
    # « Conférence » est le cas général d'AHEAD ; la confiance basse envoie la fiche à un humain.
    return "conference", 0.7 if re.search(r"\bconf[eé]rence", tete, re.I) else 0.5


def similarites_themes(texte: str, embedder: Embedder) -> dict[str, float]:
    """Similarité CENTRÉE : e5 donne 0,75 à 0,90 à tout le monde, seul l'écart à la moyenne informe."""
    if embedder.nom not in _cache_descriptions:
        _cache_descriptions[embedder.nom] = embedder.encoder([DESCRIPTION_THEMES[c] for c in _CODES], "passage")
    notes = _cache_descriptions[embedder.nom] @ embedder.encoder([texte], "query")[0]
    ecarts = (notes - notes.mean()) / (notes.std() or 1)
    return dict(zip(_CODES, map(float, ecarts)))


def indices_themes(titre: str, texte: str = "", annuaire: list[str] = (), embedder: Embedder | None = None) -> list[Indice]:
    meilleurs: dict[str, Indice] = {}

    def retenir(code, confiance, origine):
        if code not in meilleurs or meilleurs[code].confiance < confiance:
            meilleurs[code] = Indice(code, round(confiance, 2), origine)

    for code, motif in MOTIFS_THEMES.items():
        if motif.search(titre):
            retenir(code, 0.92, "titre")
    dans_titre = bool(meilleurs)
    tete = texte[:1500]
    longueur = max(len(tete.split()), 60)
    for code, motif in MOTIFS_THEMES.items():
        n = len(motif.findall(tete))
        if n:
            forte = n >= 4 and n / longueur >= DENSITE_FORTE and not dans_titre
            retenir(code, 0.7 if forte else 0.5 if n >= 3 else 0.4, "texte")
    for code in annuaire:
        if code not in MOTIFS_THEMES:
            continue       # sujet de l'annuaire sans équivalent dans la liste fermée
        if code in meilleurs and meilleurs[code].origine != "titre":
            retenir(code, 0.75, "annuaire")      # deux indices faibles concordants
        elif not dans_titre:
            retenir(code, 0.6 if len(set(annuaire)) == 1 else 0.45, "annuaire")
    if embedder and (titre or texte):
        ecarts = similarites_themes(f"{titre}. {texte[:500]}".strip(), embedder)
        for code, z in ecarts.items():
            if code in meilleurs and z > 1 and meilleurs[code].origine != "titre":
                # Le sens confirme un indice du texte ; il ne contredit pas un titre explicite.
                retenir(code, min(meilleurs[code].confiance + (0.05 if dans_titre else 0.1), 0.85), meilleurs[code].origine)
        if not any(i.confiance >= SEUIL_THEME for i in meilleurs.values()):
            code = max(ecarts, key=ecarts.get)
            retenir(code, 0.3, "sens")           # à confirmer par un humain
    return sorted(meilleurs.values(), key=lambda i: -i.confiance)


def choisir_themes(indices: list[Indice]) -> list[Indice]:
    surs = [i for i in indices if i.confiance >= SEUIL_THEME]
    return surs[:3] or indices[:1]


def classer(titre: str, texte: str, embedder: Embedder, annuaire: list[str] = ()) -> Classification:
    code_type, confiance_type = type_evenement(titre, texte)
    themes = choisir_themes(indices_themes(titre, texte, annuaire, embedder))
    return Classification.model_validate({
        "event_type": {"value": code_type, "confidence": confiance_type},
        "themes": [{"code": t.code, "confidence": t.confiance} for t in themes]})
