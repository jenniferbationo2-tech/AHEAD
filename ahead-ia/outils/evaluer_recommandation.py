"""
Mesure du moteur de pertinence sur les profils types.

Usage (depuis ahead-ia) :
    .venv\\Scripts\\python.exe -m outils.evaluer_recommandation

1er lancement : écrit evaluation/jugements.csv avec le top 5 de chaque profil
                et une colonne « pertinent » vide.
Vous ouvrez ce fichier (Excel) et mettez 1 (pertinent) ou 0 (pas pertinent) sur chaque ligne.
2e lancement  : lit vos jugements et calcule la précision@5 (seuil MVP : 0,6).

Mesures automatiques à chaque lancement :
  - violations de contraintes (seuil : 0) ;
  - temps de calcul par profil ;
  - présence d'au moins une raison et d'aucun pourcentage dans les raisons.
"""
import csv
import time
from datetime import date
from pathlib import Path

import yaml

from ahead.contrats import Evenement
from ahead.enums import THEMES
from ahead.recommandation import Profil, recommander, respecte

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_EVENEMENTS = RACINE / "donnees" / "evenements"
PROFILS = RACINE / "evaluation" / "profils.yaml"
JUGEMENTS = RACINE / "evaluation" / "jugements.csv"
COLONNES = ["profil", "rang", "pertinent", "titre", "dates", "lieu", "format", "themes", "raisons"]


def charger_evenements():
    """Lit tous les fichiers .jsonl présents dans donnees/evenements/ (toutes sources)."""
    evenements = []
    for fichier in sorted(DOSSIER_EVENEMENTS.glob("*.jsonl")):
        avant = len(evenements)
        with fichier.open(encoding="utf-8") as f:
            for ligne in f:
                ligne = ligne.strip()
                if ligne:
                    try:
                        evenements.append(Evenement.model_validate_json(ligne))
                    except Exception:
                        pass
        print(f"  {fichier.name} : {len(evenements) - avant} événements")
    return evenements


def main():
    aujourd_hui = date.today()
    evenements = charger_evenements()
    # Index par event_id — garde la première occurrence (même logique que le moteur)
    par_id = {}
    for e in evenements:
        if str(e.event_id) not in par_id:
            par_id[str(e.event_id)] = e
    profils = yaml.safe_load(PROFILS.read_text(encoding="utf-8"))

    lignes, violations = [], 0
    print(f"\n{len(evenements)} événements au total, {len(profils)} profils, date du jour {aujourd_hui}\n")

    for nom, donnees in profils.items():
        profil = Profil(**{k: v for k, v in donnees.items() if k != "description"})
        debut = time.perf_counter()
        resultat = recommander(profil, evenements, aujourd_hui)
        duree_ms = (time.perf_counter() - debut) * 1000

        print(f"■ {nom} — {donnees['description']}")
        if resultat.relaxed_constraints:
            print(f"  contraintes relâchées : {resultat.relaxed_constraints}")
        for r in resultat.recommendations:
            e = par_id[r.event_id]
            # Contrôle automatique : la recommandation respecte-t-elle les contraintes non relâchées ?
            if not respecte(e, profil, aujourd_hui, set(resultat.relaxed_constraints)):
                violations += 1
                print(f"  !! VIOLATION : {e.title[:50]} | format={e.event_format} continent={e.continent}")
            assert r.reasons and not any("%" in x.texte for x in r.reasons)
            raisons = " | ".join(x.texte for x in r.reasons)
            lieu = f"{e.city or ''} {e.country_code or ''}".strip() or "en ligne"
            print(f"  {r.rank}. {e.title} ({e.start_date}, {lieu})\n     -> {raisons}")
            lignes.append({"profil": nom, "rang": r.rank, "titre": e.title,
                           "dates": f"{e.start_date} -> {e.end_date}", "lieu": lieu,
                           "format": e.event_format, "themes": ", ".join(THEMES[t] for t in e.themes),
                           "raisons": raisons, "pertinent": ""})
        print(f"  temps de calcul : {duree_ms:.1f} ms\n")

    print(f"Violations de contraintes : {violations} (seuil : 0)")

    if JUGEMENTS.exists():
        with JUGEMENTS.open(encoding="utf-8-sig") as f:
            notes = [l for l in csv.DictReader(f, delimiter=";") if l["pertinent"].strip() in ("0", "1")]
        if notes:
            precisions = {}
            for l in notes:
                precisions.setdefault(l["profil"], []).append(int(l["pertinent"]))
            for nom, v in precisions.items():
                print(f"Précision@5 {nom} : {sum(v) / len(v):.2f}")
            moyenne = sum(sum(v) / len(v) for v in precisions.values()) / len(precisions)
            print(f"Précision@5 moyenne : {moyenne:.2f} (seuil MVP : 0,6)")
            return
    with JUGEMENTS.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLONNES, delimiter=";")
        w.writeheader()
        w.writerows(lignes)
    print(f"\nÀ juger : {JUGEMENTS.relative_to(RACINE)} (mettre 1 ou 0 dans la colonne « pertinent »)")


if __name__ == "__main__":
    main()
