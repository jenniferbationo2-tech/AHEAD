"""
Recrée evaluation/annonces_c1.jsonl, absent du dépôt public (extraits de pages : droits d'auteur, noms de personnes).

    python -m outils.reconstruire_annonces        # environ 1 minute, demande Internet

Relit une fois chaque page de evaluation/preannotations.json, en respectant robots.txt, et ajoute les entrées Confs.tech.
Les pages vivent : certaines auront changé ou disparu, donc les mesures bougeront un peu d'une reconstruction à l'autre.
Pour comparer deux versions de la chaîne, garder le même fichier.
"""
import json
from concurrent.futures import ThreadPoolExecutor

from ahead.config import utiliser_certificats_du_systeme
from ahead.evaluation.golden import ANNONCES, lire
from outils.collecter_exemples import collecter
from outils.construire_golden import PREANNOTATIONS, annonce_annuaire


def main():
    utiliser_certificats_du_systeme()
    pre = json.loads(PREANNOTATIONS.read_text(encoding="utf-8"))
    entrees = [{"url": u, "source_id": "src_site_officiel" if p["is_event"] == "yes" else "src_hors_sujet"} for u, p in pre.items()]
    annonces = [annonce_annuaire(p["reference"], u) for u, p in pre.items() if p.get("double")]
    with ThreadPoolExecutor(12) as pool:     # un seul appel par site
        for entree, r in pool.map(collecter, entrees):
            if isinstance(r, str):
                print(f"  absente : {entree['url']} ({r})")
            else:
                annonces.append(r)
    ANNONCES.write_text("".join(a.model_dump_json() + "\n" for a in annonces), encoding="utf-8", newline="\n")
    manquantes = {l.raw_id for l in lire()} - {a.raw_id for a in annonces}
    print(f"{len(annonces)} annonces écrites ; {len(manquantes)} ligne(s) du jeu de référence sans annonce (non mesurées)")


if __name__ == "__main__":
    main()
