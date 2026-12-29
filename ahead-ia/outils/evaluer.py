"""
Rapport qualité C7, en une commande :

    python -m outils.evaluer            # evaluation/rapports/rapport_AAAAMMJJ.json et .md
    python -m outils.evaluer --llm      # utilise aussi le LLM configuré dans .env (plus lent)

Métriques officielles : lignes « validated » du jeu de référence (tous lots) et jugements humains.
Métriques indicatives : pré-remplissage du lot « test », jamais utilisé pour régler la chaîne.
"""
import argparse
import json
from datetime import date

from ahead.config import RACINE
from ahead.embeddings import embedder_par_defaut
from ahead.evaluation import mesures as me
from ahead.evaluation.golden import bilan, lire, lire_annonces
from ahead.evaluation.rapport import construire, en_markdown
from ahead.llm import llm_pour
from ahead.qualification.orchestrateur import VERSION_CHAINE, llms_de_la_chaine
from outils.evaluer_recommandation import JOUR_JUGEMENTS, charger_evenements

RAPPORTS = RACINE / "evaluation" / "rapports"


def evaluer(embedder, avec_llm: bool = False, jour: date | None = None, precedent: dict | None = None) -> dict:
    lignes, annonces, catalogue = lire(), lire_annonces(), me.lire_catalogue()
    if not annonces:
        print("evaluation/annonces_c1.jsonl manque : la chaîne n'est PAS mesurée. Lancer : python -m outils.reconstruire_annonces\n")
    lignes = [l for l in lignes if l.raw_id in annonces]
    requetes, questions = me.lire_cas(me.REQUETES), me.lire_cas(me.QUESTIONS)
    llms, redaction = (llms_de_la_chaine(), llm_pour("redaction")) if avec_llm else (None, None)
    humain = lambda cas: [c for c in cas if c.annotation == "validated"]

    officielles, err_o = me.mesurer_chaine([l for l in lignes if l.annotation == "validated"], annonces, embedder, llms)
    indicatives, err_i = me.mesurer_chaine([l for l in lignes if l.split == "test" and l.annotation == "to_review"], annonces, embedder, llms)
    # La recommandation est jugée par des humains (jugements.csv) : elle compte des deux côtés.
    reco, err_r = me.mesurer_recommandation(charger_evenements(), embedder, JOUR_JUGEMENTS)
    for cible, erreurs, choix in ((officielles, err_o, humain), (indicatives, err_i, list)):
        for valeurs, e in (me.mesurer_recherche(choix(requetes), catalogue, embedder, me.JOUR_TEST),
                           me.mesurer_rag(choix(questions), catalogue, embedder, me.JOUR_TEST, redaction)):
            cible |= valeurs
            erreurs += e
        cible |= reco
    versions = {"pipeline_version": VERSION_CHAINE, "embedding_model": embedder.nom, "llm": f"extraction {llms['llm'].nom}, tri {llms['llm_tri'].nom}, rédaction {redaction.nom}" if avec_llm else "aucun"}
    return construire(officielles, indicatives, (err_o or err_i) + err_r, bilan(lire()), versions, jour or date.today(), precedent)


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--llm", action="store_true")
    options.add_argument("--sans-ecrire", action="store_true", help="affiche sans enregistrer de rapport")
    args = options.parse_args()
    RAPPORTS.mkdir(parents=True, exist_ok=True)
    nom = f"rapport_{date.today():%Y%m%d}"
    anciens = sorted(p for p in RAPPORTS.glob("rapport_*.json") if p.stem < nom)
    precedent = json.loads(anciens[-1].read_text(encoding="utf-8")) if anciens else None
    r = evaluer(embedder_par_defaut(), args.llm, precedent=precedent)
    if not args.sans_ecrire:
        (RAPPORTS / f"{nom}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        (RAPPORTS / f"{nom}.md").write_text(en_markdown(r), encoding="utf-8", newline="\n")
    for l in r["thresholds"]:
        v = lambda x: "     —" if x is None else f"{int(x * 1000) / 1000:6.3f}"
        print(f"{l['label']:38} seuil {l['threshold']:<5} officiel {v(l['official'])} ({l['official_verdict']})   "
              f"indicatif {v(l['indicative'])} ({l['indicative_verdict']})")
    print(f"\n{r['golden_set']['validated']} ligne(s) relue(s) par un humain sur {r['golden_set']['total']}")
    print("Décision :", r["go_no_go"])
    if not args.sans_ecrire:
        print(f"Écrit : evaluation/rapports/{nom}.json et .md")


if __name__ == "__main__":
    main()
