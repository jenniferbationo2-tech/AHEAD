"""
Mesure du moteur de pertinence sur les profils types.

Usage (depuis ahead-ia) :
    python -m outils.evaluer_recommandation

Affiche le top 5 de chaque profil et AJOUTE à evaluation/jugements.csv les lignes jamais jugées.
Mettez 1 (pertinent) ou 0 dans la colonne « pertinent », gardez le format CSV, puis relancez :
la précision@5 (seuil MVP : 0,6) n'est donnée que si les 5 résultats de chaque profil sont jugés.

Contrôles automatiques : contraintes violées (seuil 0), raisons présentes et sans pourcentage, temps de calcul.
Les événements sont TOUS ceux de donnees/evenements/*.jsonl. La date du jour est celle des derniers jugements de
l'équipe (JOUR_JUGEMENTS), pour que la mesure soit rejouable.
"""
import csv
import time
from datetime import date

import yaml

from ahead.config import RACINE
from ahead.contrats import Evenement
from ahead.enums import THEMES
from ahead.rag.document import texte_a_vectoriser
from ahead.recommandation import Profil, recommander, respecte, similarites

PROFILS = RACINE / "evaluation" / "profils.yaml"
JUGEMENTS = RACINE / "evaluation" / "jugements.csv"
COLONNES = ["profil", "rang", "pertinent", "titre", "dates", "lieu", "format", "themes", "raisons"]


JOUR_JUGEMENTS = date(2026, 12, 28)
DOSSIER_EVENEMENTS = RACINE / "donnees" / "evenements"


def charger_evenements(dossier=DOSSIER_EVENEMENTS) -> list[Evenement]:
    """Toutes les sources du dossier. Une fiche malformée est signalée, elle n'arrête rien."""
    par_id = {}
    for fichier in sorted(dossier.glob("*.jsonl")):
        for n, ligne in enumerate(fichier.read_text(encoding="utf-8").splitlines(), 1):
            if ligne.strip():
                try:
                    e = Evenement.model_validate_json(ligne)
                    par_id.setdefault(e.event_id, e)
                except ValueError as erreur:
                    print(f"  fiche ignorée : {fichier.name} ligne {n} ({str(erreur).splitlines()[0]})")
    return list(par_id.values())


def lire_profils() -> dict[str, dict]:
    return yaml.safe_load(PROFILS.read_text(encoding="utf-8"))


def lire_lignes() -> list[dict]:
    if not JUGEMENTS.exists():
        return []
    with JUGEMENTS.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def lire_jugements() -> dict[tuple[str, str], int]:
    """(profil, titre) -> 1 ou 0. Une case vide n'est pas un jugement."""
    return {(l["profil"], l["titre"]): int(l["pertinent"]) for l in lire_lignes() if l["pertinent"].strip() in ("0", "1")}


def classer_profils(evenements, embedder, jour, k=5):
    """Pour chaque profil : (nom, résultat, nombre de contraintes violées, durée en secondes)."""
    par_id = {str(e.event_id): e for e in evenements}
    vecteurs = None
    if embedder:     # comme dans le service : calculés une fois, à l'indexation
        vecteurs = dict(zip([e.event_id for e in evenements], embedder.encoder([texte_a_vectoriser(e) for e in evenements], "passage")))
    for nom, donnees in lire_profils().items():
        profil = Profil(**{c: v for c, v in donnees.items() if c != "description"})
        debut = time.perf_counter()
        sens = similarites(profil, evenements, embedder, vecteurs) if embedder else None
        resultat = recommander(profil, evenements, jour, k, sens)
        duree = time.perf_counter() - debut
        fautes = sum(not respecte(par_id[r.event_id], profil, jour, set(resultat.relaxed_constraints))
                     or any("%" in x.texte for x in r.reasons) for r in resultat.recommendations)
        yield nom, resultat, fautes, duree


def main():
    from ahead.embeddings import embedder_par_defaut
    evenements, embedder = charger_evenements(), embedder_par_defaut()
    embedder.encoder(["chauffe"], "query")
    par_id, profils, juges = {str(e.event_id): e for e in evenements}, lire_profils(), lire_jugements()
    lignes, connues, violations, precisions = lire_lignes(), {(l["profil"], l["titre"]) for l in lire_lignes()}, 0, {}
    print(f"{len(evenements)} événements, {len(profils)} profils, date du jour figée au {JOUR_JUGEMENTS}\n")

    for nom, resultat, fautes, duree in classer_profils(evenements, embedder, JOUR_JUGEMENTS):
        violations += fautes
        print(f"■ {nom} — {profils[nom]['description']}")
        if resultat.relaxed_constraints:
            print(f"  contraintes relâchées : {resultat.relaxed_constraints}")
        avis = [juges.get((nom, r.title)) for r in resultat.recommendations]
        for r, a in zip(resultat.recommendations, avis):
            e = par_id[r.event_id]
            raisons = " | ".join(x.texte for x in r.reasons)
            lieu = f"{e.city or ''} {e.country_code or ''}".strip() or "en ligne"
            print(f"  {r.rank}. [{'à juger' if a is None else a}] {r.title} ({e.start_date}, {lieu})\n     -> {raisons}\n     => {r.actions[0].label}")
            if (nom, r.title) not in connues:
                lignes.append({"profil": nom, "rang": r.rank, "titre": r.title, "dates": f"{e.start_date} -> {e.end_date}", "lieu": lieu,
                               "format": e.event_format, "themes": ", ".join(THEMES[t] for t in e.themes), "raisons": raisons, "pertinent": ""})
        precisions[nom] = None if None in avis or not avis else sum(avis) / len(avis)
        print(f"  temps de calcul (similarité comprise) : {duree * 1000:.0f} ms\n")

    print(f"Violations de contraintes : {violations} (seuil : 0)")
    for nom, p in precisions.items():
        print(f"Précision@5 {nom} : {'non mesurée, il reste des lignes à juger' if p is None else f'{p:.2f}'}")
    if len(lignes) > len(connues):
        with JUGEMENTS.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLONNES, delimiter=";")
            w.writeheader()
            w.writerows(lignes)
        print(f"\n{len(lignes) - len(connues)} ligne(s) à juger ajoutée(s) dans {JUGEMENTS.relative_to(RACINE)}")


if __name__ == "__main__":
    main()
