"""
Les décisions des validateurs (Annexe B §5.2) deviennent des lignes du jeu de référence (US-12, contrat C7).

    python -m outils.importer_decisions decisions.jsonl fiches_c2.jsonl annonces_c1.jsonl

Le validateur a vu chaque champ à côté de sa preuve : les valeurs gardées ou corrigées sont donc signées par lui.
Un champ VIDE dans la fiche n'a pas forcément été cherché : il reste « non annoté », jamais « absent de l'annonce ».
Une ligne déjà relue à la main n'est pas remplacée.
"""
import sys
from pathlib import Path

from ahead.contrats import DecisionValidation, EventCandidate, RawAnnouncement
from ahead.evaluation.golden import ANNONCES, GOLDEN, ChampsAttendus, LigneGolden, ecrire, lire, lire_annonces


def en_ligne_golden(d: DecisionValidation, fiche: EventCandidate, lot: str) -> LigneGolden:
    corrections = {c.field: c.after for c in d.changes}
    if d.action == "reject":
        attendu = {"is_event": "no" if fiche.triage.is_event != "yes" else "uncertain", "in_scope": False}
    else:
        champs = {n: getattr(fiche.fields, n).value for n in ChampsAttendus.model_fields if getattr(fiche.fields, n).value is not None}
        champs |= {n: v for n, v in corrections.items() if n in ChampsAttendus.model_fields}
        attendu = {"is_event": "yes", "in_scope": True, "fields": champs,
                   "event_type": corrections.get("event_type", fiche.classification.event_type.value),
                   "themes": corrections.get("themes", [t.code for t in fiche.classification.themes]),
                   "duplicate_group": f"grp_{d.merged_into_event_id}" if d.action == "merge" else None}
    return LigneGolden(raw_id=fiche.raw_ids[0], split=lot, annotation="validated", expected=attendu,
                       difficulty_tags=["duplicate"] if d.action == "merge" else [], annotators=[d.author.removeprefix("validator:")],
                       annotated_at=d.decided_at.date(), prefill_origin="décision de validation", notes=d.reason)


def importer(decisions, fiches, annonces, existantes: list[LigneGolden]) -> tuple[list[LigneGolden], list[str]]:
    par_id, connues = {str(f.candidate_id): f for f in fiches}, {l.raw_id: l for l in existantes}
    brutes, messages = {a.raw_id for a in annonces}, []
    for d in decisions:
        fiche = par_id.get(d.candidate_id)
        if fiche is None or fiche.raw_ids[0] not in brutes:
            messages.append(f"{d.decision_id} : fiche ou annonce introuvable, ignorée")
            continue
        ancienne = connues.get(fiche.raw_ids[0])
        if ancienne and ancienne.annotation == "validated":
            messages.append(f"{d.decision_id} : annonce déjà relue, ligne gardée")
            continue
        lot = ancienne.split if ancienne else ("dev" if fiche.raw_ids[0].int % 2 else "test")
        connues[fiche.raw_ids[0]] = en_ligne_golden(d, fiche, lot)
    return list(connues.values()), messages


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    lignes = [[l for l in Path(f).read_text(encoding="utf-8").splitlines() if l.strip()] for f in sys.argv[1:4]]
    decisions = [DecisionValidation.model_validate_json(l) for l in lignes[0]]
    fiches = [EventCandidate.model_validate_json(l) for l in lignes[1]]
    nouvelles = {a.raw_id: a for a in (RawAnnouncement.model_validate_json(l) for l in lignes[2])}
    golden, messages = importer(decisions, fiches, nouvelles.values(), lire() if GOLDEN.exists() else [])
    annonces = (lire_annonces() if ANNONCES.exists() else {})
    annonces |= {l.raw_id: nouvelles[l.raw_id] for l in golden if l.raw_id in nouvelles and l.raw_id not in annonces}
    ANNONCES.write_text("".join(a.model_dump_json() + "\n" for a in annonces.values()), encoding="utf-8", newline="\n")
    ecrire(golden)
    print("\n".join(messages + [f"{sum(l.annotation == 'validated' for l in golden)} ligne(s) validée(s) sur {len(golden)}"]))


if __name__ == "__main__":
    main()
