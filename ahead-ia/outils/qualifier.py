"""
Qualifie une ou plusieurs annonces brutes : C1 -> C2.

    python -m outils.qualifier samples/raw/1_exemple_fictif.json
    python -m outils.qualifier annonces.jsonl --sortie fiches.jsonl
    python -m outils.qualifier annonce.json --sans-llm --sans-reseau     # aucun appel extérieur

Une annonce non conforme au contrat C1 est refusée (code de sortie 1) sans arrêter les autres.
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

import jsonschema
from pydantic import ValidationError

from ahead.config import RACINE
from ahead.contrats import Evenement, RawAnnouncement
from ahead.embeddings import embedder_par_defaut
from ahead.llm import llm_par_defaut
from ahead.qualification.orchestrateur import Chaine
from ahead.qualification.verification import joindre_http


def main():
    p = argparse.ArgumentParser(description="Annonce brute C1 -> fiche candidate C2")
    p.add_argument("fichier", type=Path)
    p.add_argument("--sortie", type=Path, help="fichier de sortie (sinon : écran)")
    p.add_argument("--catalogue", type=Path, help="événements C3 déjà publiés (.jsonl), pour les doublons")
    p.add_argument("--sans-llm", action="store_true")
    p.add_argument("--sans-reseau", action="store_true", help="ne teste pas les liens")
    p.add_argument("--auto-publication", action="store_true", help="autorise auto_publish (désactivé tant que les seuils C7 ne sont pas atteints)")
    p.add_argument("--date", type=date.fromisoformat, default=date.today(), help="date du jour, pour rejouer un test")
    a = p.parse_args()

    texte = a.fichier.read_text(encoding="utf-8-sig")
    entrees = [l for l in texte.splitlines() if l.strip()] if a.fichier.suffix == ".jsonl" else [texte]
    catalogue = [Evenement.model_validate_json(l) for l in a.catalogue.read_text(encoding="utf-8").splitlines() if l.strip()] if a.catalogue else []
    chaine = Chaine(embedder=embedder_par_defaut(), llm=None if a.sans_llm else llm_par_defaut(), catalogue=catalogue,
                    joindre=None if a.sans_reseau else joindre_http, auto_publication=a.auto_publication, aujourd_hui=lambda: a.date)
    schema = json.loads((RACINE / "contracts" / "event_candidate.schema.json").read_text(encoding="utf-8"))
    valideur = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())

    sorties, refus = [], 0
    for n, entree in enumerate(entrees, 1):
        try:
            raw = RawAnnouncement.model_validate_json(entree)
        except ValidationError as e:
            refus += 1
            print(f"annonce {n} refusée (contrat C1) : " + "; ".join(
                f"{'.'.join(map(str, x['loc'])) or 'message'} : {x['msg']}" for x in e.errors()[:5]), file=sys.stderr)
            continue
        fiche = json.loads(chaine.qualifier(raw).model_dump_json())
        valideur.validate(fiche)
        sorties.append(fiche)
    rendu = "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in sorties) if a.fichier.suffix == ".jsonl" else \
        "".join(json.dumps(f, ensure_ascii=False, indent=2) + "\n" for f in sorties)
    if a.sortie:
        a.sortie.write_text(rendu, encoding="utf-8", newline="\n")
        print(f"{len(sorties)} fiche(s) conforme(s) au contrat C2 -> {a.sortie}", file=sys.stderr)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(rendu, end="")
    sys.exit(1 if refus else 0)


if __name__ == "__main__":
    main()
