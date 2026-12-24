"""Métriques C7. Fonctions pures : des listes entrent, un nombre sort (ou None = « non mesurable »)."""
from dataclasses import dataclass
from typing import Any, Hashable, Iterable

from ahead.referentiels import meme_nom_de_ville
from ahead.texte import titre_normalise


def rapport(numerateur: float, denominateur: float) -> float | None:
    return numerateur / denominateur if denominateur else None


def precision_rappel(vrais: Iterable[bool], predits: Iterable[bool]) -> tuple[float | None, float | None]:
    paires = list(zip(vrais, predits, strict=True))
    vp = sum(v and p for v, p in paires)
    return rapport(vp, sum(p for _, p in paires)), rapport(vp, sum(v for v, _ in paires))


def f1(attendus: set[Hashable], trouves: set[Hashable]) -> float | None:
    """F1 sur des ensembles (paires de doublons, par exemple). Rien à trouver et rien trouvé = non mesurable."""
    if not attendus and not trouves:
        return None
    return 2 * len(attendus & trouves) / (len(attendus) + len(trouves))


def f1_macro(attendus: list[set[str]], trouves: list[set[str]]) -> tuple[float | None, dict[str, float]]:
    """Moyenne des F1 de chaque thème présent dans la référence ou les prédictions : un thème rare compte autant."""
    par_code = {}
    for code in sorted(set().union(*attendus, *trouves)) if attendus else []:
        par_code[code] = f1({i for i, a in enumerate(attendus) if code in a}, {i for i, t in enumerate(trouves) if code in t})
    return rapport(sum(par_code.values()), len(par_code)), par_code


def f1_micro(attendus: list[set[str]], trouves: list[set[str]]) -> float | None:
    """F1 sur toutes les étiquettes ensemble : plus stable que le macro quand certains thèmes n'ont qu'un ou deux exemples."""
    return f1({(i, c) for i, a in enumerate(attendus) for c in a}, {(i, c) for i, t in enumerate(trouves) for c in t})


def meme_valeur(champ: str, attendu: Any, obtenu: Any) -> bool:
    if attendu is None or obtenu is None:
        return attendu is obtenu
    if champ == "title":
        # Même titre à l'année, la ponctuation et la casse près, ou l'un contient l'autre mot pour mot.
        a, b = f" {titre_normalise(attendu)} ", f" {titre_normalise(obtenu)} "
        return a == b or (min(len(a.split()), len(b.split())) >= 2 and (a in b or b in a))
    if champ == "city":
        return meme_nom_de_ville(attendu, obtenu)
    if champ == "official_url":
        # Même site : la page d'accueil et la page de l'édition mènent toutes deux chez l'organisateur.
        propre = lambda u: u.split("://")[-1].removeprefix("www.").split("/")[0].lower()
        return propre(attendu) == propre(obtenu)
    return attendu == obtenu


def rappel_a_k(attendus: list[set[str]], listes: list[list[str]], k: int) -> float | None:
    """Part des bons résultats retrouvés dans les k premiers, en moyenne sur les requêtes."""
    notes = [len(a & set(l[:k])) / min(len(a), k) for a, l in zip(attendus, listes, strict=True) if a]
    return rapport(sum(notes), len(notes))


def rang_reciproque_moyen(attendus: list[set[str]], listes: list[list[str]]) -> float | None:
    notes = [next((1 / i for i, x in enumerate(l, 1) if x in a), 0.0) for a, l in zip(attendus, listes, strict=True) if a]
    return rapport(sum(notes), len(notes))


@dataclass(frozen=True)
class Seuil:
    cle: str
    libelle: str
    minimum: float
    exact: bool = False    # True : la valeur doit être exactement celle-ci (0 champ sans preuve)


SEUILS = [
    Seuil("triage_precision", "Tri : précision", 0.90),
    Seuil("triage_recall", "Tri : rappel", 0.85),
    Seuil("fields_required_accuracy", "Champs obligatoires corrects", 0.90),
    Seuil("fields_without_evidence", "Champs sans preuve", 0, exact=True),
    Seuil("event_type_accuracy", "Type d'événement correct", 0.90),
    Seuil("classification_themes_f1_macro", "Thèmes : F1 macro", 0.80),
    Seuil("dedup_pair_f1", "Doublons : F1 sur les paires", 0.90),
    Seuil("reco_precision_at_5", "Recommandation : précision@5", 0.60),
    Seuil("reco_constraint_violations", "Recommandation : contraintes violées", 0, exact=True),
    Seuil("search_recall_at_10", "Recherche : Recall@10", 0.80),
    Seuil("rag_faithfulness", "RAG : fidélité", 0.90),
    Seuil("rag_citation_accuracy", "RAG : citations exactes", 1.0),
    Seuil("rag_correct_refusals", "RAG : refus corrects", 1.0),
]


def verdict(seuil: Seuil, valeur: float | None) -> str:
    """Compare la valeur BRUTE : 0,8999 n'atteint pas 0,90, même s'il s'affiche « 0,90 »."""
    if valeur is None:
        return "non mesuré"
    return "atteint" if (valeur == seuil.minimum if seuil.exact else valeur >= seuil.minimum) else "non atteint"
