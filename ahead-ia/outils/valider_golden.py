"""
Relecture humaine du jeu de référence, dans le terminal.

    python -m outils.valider_golden --nom jennifer             # relire les lignes to_review, une par une
    python -m outils.valider_golden --nom jennifer --lot test  # un seul lot
    python -m outils.valider_golden --nom jaures --seconde     # deuxième avis, sans voir le premier (viser 20 % des annonces)
    python -m outils.valider_golden --accord                   # les deux relectures disent-elles la même chose ?
    python -m outils.valider_golden --bilan                    # où en est-on ?
    python -m outils.valider_golden --verifier                 # le fichier est-il conforme ? (code 1 sinon)

Pour chaque annonce : le texte, puis chaque valeur proposée. Entrée = c'est juste ; une autre valeur = correction ;
« vide » = l'annonce ne donne pas l'information ; « ? » = non annoté (ne sera pas mesuré).
Rien n'est validé sans la confirmation finale. La progression est enregistrée après chaque annonce.
"""
import argparse
import json
import sys
from datetime import date

from pydantic import ValidationError

from ahead.enums import EVENT_TYPES, THEMES
from ahead.evaluation.golden import SECONDE, Attendu, ChampsAttendus, LigneGolden, accord, bilan, ecrire, lire, lire_annonces


def corriger(ligne: LigneGolden, reponses: dict, nom: str, jour: date) -> LigneGolden:
    """Applique les réponses de la personne et signe la ligne. Lève ValidationError si une valeur est impossible."""
    d = json.loads(ligne.en_json())
    champs = d["expected"]["fields"]
    for cle, valeur in reponses.items():
        if cle in ChampsAttendus.model_fields:
            if valeur == "?":
                champs.pop(cle, None)
            else:
                champs[cle] = None if valeur == "vide" else valeur
        elif cle == "themes":
            d["expected"]["themes"] = None if valeur == "?" else [] if valeur == "vide" else [t.strip() for t in valeur.split(",")]
        else:
            d["expected"][cle] = None if valeur in ("vide", "?") else valeur
    if d["expected"]["is_event"] == "no":
        d["expected"] |= {"fields": {}, "themes": None, "event_type": None, "in_scope": False}
    # Une seconde relecture s'ajoute à la première : c'est elle qui permet de mesurer l'accord entre annotateurs.
    d |= {"annotation": "validated", "annotated_at": jour.isoformat(),
          "annotators": [a for a in d["annotators"] if a != nom] + [nom]}
    return LigneGolden.model_validate(d)


def relire(nom: str, lot: str | None, seconde: bool = False) -> None:
    annonces = lire_annonces()
    if not annonces:
        sys.exit("evaluation/annonces_c1.jsonl manque : lancer d'abord python -m outils.reconstruire_annonces")
    lignes, enregistrer = lire(), ecrire
    if seconde:
        # Le second relecteur part du pré-remplissage d'origine : on lui cache les corrections du premier.
        faites = lire(SECONDE) if SECONDE.exists() else []
        lues = {l.raw_id for l in faites}
        lignes = faites + [l.model_copy(update={"annotation": "to_review", "annotators": ["prefill:masque"], "expected": Attendu(
            is_event="uncertain", in_scope=True)}) for l in lignes if l.annotation == "validated" and nom not in l.annotators
            and l.raw_id not in lues]
        enregistrer = lambda toutes: ecrire([l for l in toutes if l.annotation == "validated"], SECONDE)
    a_faire = [i for i, l in enumerate(lignes) if l.annotation == "to_review" and lot in (None, l.split) and l.raw_id in annonces]
    print(f"{len(a_faire)} annonce(s) à relire. Ctrl+C pour arrêter, la progression est gardée.")
    for n, i in enumerate(a_faire, 1):
        ligne, raw = lignes[i], annonces[lignes[i].raw_id]
        print("\n" + "=" * 90 + f"\n[{n}/{len(a_faire)}] {raw.raw_title}\n{raw.source_url}\n" + "-" * 90)
        print((raw.raw_text or json.dumps(raw.structured_data, ensure_ascii=False, indent=1))[:1800])
        if ligne.notes:
            print("NOTE :", ligne.notes)
        actuels = {"is_event": ligne.expected.is_event}
        reponses = {}
        r = input(f"\nis_event (yes/no/uncertain) [{actuels['is_event']}] : ").strip()
        if r:
            reponses["is_event"] = r
        if (r or actuels["is_event"]) != "no":
            presents = ligne.expected.fields.model_fields_set
            for cle in ChampsAttendus.model_fields:
                v = getattr(ligne.expected.fields, cle) if cle in presents else "?"
                if r := input(f"  {cle} [{'vide' if v is None else v}] : ").strip():
                    reponses[cle] = r
            if r := input(f"  event_type ({'/'.join(EVENT_TYPES)}) [{ligne.expected.event_type}] : ").strip():
                reponses["event_type"] = r
            print("  thèmes possibles :", ", ".join(THEMES))
            if r := input(f"  themes (virgules) [{', '.join(ligne.expected.themes or []) or 'vide'}] : ").strip():
                reponses["themes"] = r
        if input("Valider cette ligne ? (o/n) ").strip().lower() != "o":
            continue
        try:
            lignes[i] = corriger(ligne, reponses, nom, date.today())
        except ValidationError as e:
            print("  Refusée :", "; ".join(f"{'.'.join(map(str, x['loc']))} : {x['msg']}" for x in e.errors()))
            continue
        enregistrer(lignes)
        print("  Enregistrée.")


def main():
    p = argparse.ArgumentParser(description="Relecture humaine du jeu de référence")
    p.add_argument("--nom")
    p.add_argument("--lot", choices=["dev", "test"])
    p.add_argument("--bilan", action="store_true")
    p.add_argument("--verifier", action="store_true")
    p.add_argument("--seconde", action="store_true")
    p.add_argument("--accord", action="store_true")
    a = p.parse_args()
    if a.accord:
        r = accord(lire(), lire(SECONDE) if SECONDE.exists() else [])
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return
    if a.verifier or a.bilan:
        try:
            lignes, annonces = lire(), lire_annonces()
        except ValidationError as e:
            sys.exit(f"NON CONFORME\n{e}")
        orphelines = [str(l.raw_id) for l in lignes if annonces and l.raw_id not in annonces]
        if not annonces:
            print("annonces_c1.jsonl absent (normal après un clone) : python -m outils.reconstruire_annonces", file=sys.stderr)
        elif orphelines and len(annonces) > len(lignes) / 2:
            print(f"{len(orphelines)} page(s) disparue(s) depuis la constitution du jeu : lignes non mesurées", file=sys.stderr)
            orphelines = []
        doubles = len(lignes) - len({l.raw_id for l in lignes})
        if orphelines or doubles:
            sys.exit(f"NON CONFORME : {len(orphelines)} ligne(s) sans annonce, {doubles} identifiant(s) en double")
        print(json.dumps(bilan(lignes), ensure_ascii=False, indent=2))
        return
    if not a.nom or a.nom.startswith("prefill"):
        p.error("--nom est obligatoire : une relecture est signée par une personne")
    try:
        relire(a.nom, a.lot, a.seconde)
    except (KeyboardInterrupt, EOFError):
        print("\nArrêt. Les annonces validées sont enregistrées.")


if __name__ == "__main__":
    main()
