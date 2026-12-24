"""
Prépare la relecture humaine des réponses de l'assistant (métrique « fidélité »).

    python -m outils.preparer_jugements_rag

Écrit evaluation/jugements_rag.csv : la question, la réponse, les fiches citées. Une personne met 1 dans « fidele »
si CHAQUE phrase de la réponse est soutenue par la fiche citée, 0 sinon, puis relance outils.evaluer.
Les jugements déjà rendus sont gardés tant que la réponse n'a pas changé.
"""
import csv

from ahead.contrats import DemandeQuestion
from ahead.embeddings import embedder_par_defaut
from ahead.evaluation import mesures as me
from ahead.rag.index import IndexSQLite
from ahead.rag.recherche import passage
from ahead.rag.reponse import Assistant
from ahead.rag.synchro import indexer


def main():
    embedder = embedder_par_defaut()
    index = IndexSQLite(modele=embedder.nom)
    indexer(me.lire_catalogue(), index, embedder)
    assistant, juges, lignes = Assistant(index, embedder), me.lire_jugements_rag(), []
    for c in me.lire_cas(me.QUESTIONS):
        if c.must_refuse:
            continue
        r = assistant.repondre(DemandeQuestion(question=c.question), me.JOUR_TEST)
        fiches = "\n---\n".join(passage(index.lire(f"{x.event_id}:card:0")[0]) for x in r.citations)
        lignes.append({"id": c.id, "fidele": juges.get((c.id, r.answer), ""), "question": c.question, "reponse": r.answer, "fiches": fiches})
    with me.JUGEMENTS_RAG.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lignes[0]), delimiter=";")
        w.writeheader()
        w.writerows(lignes)
    print(f"{len(lignes)} réponses, {sum(l['fidele'] == '' for l in lignes)} à juger -> evaluation/{me.JUGEMENTS_RAG.name}")


if __name__ == "__main__":
    main()
