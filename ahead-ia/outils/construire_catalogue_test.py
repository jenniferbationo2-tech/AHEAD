"""
Fige un catalogue d'événements C3 pour tester la recherche, l'assistant et la recommandation.

    python -m outils.construire_catalogue_test

Contenu : donnees/evenements/confs_tech.jsonl + les pages officielles du jeu de référence que notre chaîne
sait lire entièrement (dont des événements africains et en ligne, absents de Confs.tech).
Aucune de ces fiches n'a été validée par un humain : toutes restent « unverified ». C'est un catalogue de TEST,
à ne pas publier. La date du jour est figée avec lui (JOUR_TEST), sinon les résultats changeraient chaque matin.
"""
import uuid

from ahead.embeddings import embedder_par_defaut
from ahead.evaluation.golden import lire_annonces
from ahead.evaluation.mesures import CATALOGUE_SOURCE, CATALOGUE_TEST, JOUR_TEST, lire_catalogue
from ahead.qualification.classification import SEUIL_THEME
from ahead.qualification.doublons import meme_site
from ahead.qualification.orchestrateur import Chaine
from outils.simulateur_luc import NonPubliable, publier


def main():
    evenements = [e for e in lire_catalogue(CATALOGUE_SOURCE) if e.start_date >= JOUR_TEST]
    chaine = Chaine(embedder=embedder_par_defaut(), aujourd_hui=lambda: JOUR_TEST, catalogue=list(evenements))
    ajoutes = 0
    for raw in lire_annonces().values():
        fiche = chaine.qualifier(raw)
        # Drapeau « low_confidence » accepté (catalogue de test) ; conflit, date passée ou champ manquant : non.
        if raw.access_method == "json_file" or fiche.triage.is_event != "yes" or set(fiche.flags) - {"low_confidence"} \
                or fiche.dedup.status != "new" or max(t.confidence for t in fiche.classification.themes) < SEUIL_THEME:
            continue
        try:
            e = publier(fiche, raw, "test")
        except NonPubliable:
            continue
        if any(meme_site(e.official_url, x.official_url) and e.start_date == x.start_date for x in evenements):
            continue
        e = e.model_copy(update={
            "event_id": uuid.uuid5(raw.raw_id, "catalogue_test"), "verification_status": "unverified", "validated_by": None,
            "validated_at": None, "created_at": raw.collected_at, "updated_at": raw.collected_at,
            "themes": [t.code for t in fiche.classification.themes if t.confidence >= SEUIL_THEME]})
        evenements.append(e)
        chaine.catalogue.append(e)
        ajoutes += 1
    evenements.sort(key=lambda e: (e.start_date, e.title))
    CATALOGUE_TEST.write_text("".join(e.model_dump_json() + "\n" for e in evenements), encoding="utf-8", newline="\n")
    print(f"{len(evenements)} événements ({ajoutes} lus sur des pages officielles) -> {CATALOGUE_TEST.name}")


if __name__ == "__main__":
    main()
