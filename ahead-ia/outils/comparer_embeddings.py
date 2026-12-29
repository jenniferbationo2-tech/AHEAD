"""
Choisir le modèle d'embeddings sur des mesures (Annexe A §9) : mêmes requêtes, plusieurs modèles.

    python -m outils.comparer_embeddings                                       # le modèle actuel et MiniLM
    python -m outils.comparer_embeddings local:intfloat/multilingual-e5-small ollama:all-minilm

Pour chaque modèle : Recall@10 et rang réciproque moyen sur evaluation/requetes_recherche.jsonl, avec la recherche
complète puis avec les vecteurs SEULS (les filtres et les mots-clés masquent sinon les différences), et la vitesse.
Le seuil de doublons conseillé sépare au mieux les vrais couples de titres du jeu de référence des faux.
"""
import json
import sys
import time

import numpy as np

from ahead.contrats import Filtres
from ahead.embeddings import EmbedderIndisponible, creer_embedder
from ahead.evaluation import mesures as me
from ahead.evaluation import metriques as m
from ahead.modeles import lire_adresse, modele_embeddings
from ahead.rag.index import IndexSQLite
from ahead.rag.synchro import indexer
from ahead.texte import titre_normalise
from outils.construire_golden import PREANNOTATIONS


def couples_de_titres() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Vrais couples : le nom de l'annuaire et une écriture voisine du même titre. Faux : événements différents."""
    noms = [p["reference"]["name"] for p in json.loads(PREANNOTATIONS.read_text(encoding="utf-8")).values() if p.get("reference")]
    variantes = [(n, titre_normalise(n)) for n in noms if titre_normalise(n) != n]
    return variantes, [(a, b) for a, b in zip(noms, noms[1:]) if titre_normalise(a) != titre_normalise(b)]


def seuil_conseille(embedder) -> tuple[float, float]:
    vrais, faux = couples_de_titres()
    notes = lambda couples: (embedder.encoder([a for a, _ in couples], "passage") * embedder.encoder([b for _, b in couples], "passage")).sum(axis=1)
    v, f = notes(vrais), notes(faux)
    # Un doublon « possible » part seulement en relecture, mais trop d'alertes lassent : au plus 1 % de faux couples.
    return float(np.ceil(max(np.quantile(f, 0.99), 0) * 100) / 100), float((v >= np.quantile(f, 0.99)).mean())


def mesurer(adresse: str) -> dict:
    embedder = creer_embedder(lire_adresse(adresse, permis={"local"}))
    cas, catalogue = me.lire_cas(me.REQUETES), me.lire_catalogue()
    index = IndexSQLite(modele=embedder.nom, dimension=embedder.dimension)
    debut = time.perf_counter()
    indexer(catalogue, index, embedder)
    duree = time.perf_counter() - debut
    complet, _ = me.mesurer_recherche(cas, catalogue, embedder, me.JOUR_TEST)
    attendus = [set(c.expected_event_ids) for c in cas]
    seuls = [[k.split(":")[0] for k, _ in index.par_vecteur(v, Filtres(date_from=me.JOUR_TEST), 10)]
             for v in embedder.encoder([c.question for c in cas], "query")]
    seuil, rappel = seuil_conseille(embedder)
    return {"modele": adresse, "dim": embedder.dimension, "recall": complet["search_recall_at_10"], "mrr": complet["search_mrr"],
            "recall_seul": m.rappel_a_k(attendus, seuls, 10), "mrr_seul": m.rang_reciproque_moyen(attendus, seuls),
            "fiches_s": len(catalogue) / duree, "seuil": seuil, "rappel_seuil": rappel}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    adresses = sys.argv[1:] or [str(modele_embeddings()), "local:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"]
    print(f"{'modèle':68} {'dim':>5} | recherche complète | vecteurs seuls  | fiches/s | seuil doublons")
    print(f"{'':68} {'':>5} | R@10    MRR        | R@10    MRR     |          | (vrais couples retrouvés)")
    for a in dict.fromkeys(adresses):
        try:
            r = mesurer(a)
        except EmbedderIndisponible as e:
            print(f"{a:68} indisponible : {e}")
            continue
        print(f"{a:68} {r['dim']:5} | {r['recall']:.3f}   {r['mrr']:.3f}      | {r['recall_seul']:.3f}   {r['mrr_seul']:.3f}   | "
              f"{r['fiches_s']:8.0f} | {r['seuil']:.2f} ({r['rappel_seuil']:.0%})")
    print("\nRequêtes et réponses attendues proposées par une IA, à relire : résultat indicatif.")


if __name__ == "__main__":
    main()
