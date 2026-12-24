"""Étape 6 — Routage (Annexe B §4.2) : publier, faire relire, ou rejeter."""
from ahead.contrats import CHAMPS_LIEU, CHAMPS_OBLIGATOIRES, Check, Classification, Dedup, Fields, Triage

SEUIL_CONFIANCE = 0.85


def champs_peu_surs(champs: Fields) -> list[str]:
    en_ligne = champs.event_format.value == "online"
    return [n for n in CHAMPS_OBLIGATOIRES if not (en_ligne and n in CHAMPS_LIEU)
            and getattr(champs, n).value is not None and getattr(champs, n).confidence < SEUIL_CONFIANCE]


def router(triage: Triage, champs: Fields, checks: list[Check], classification: Classification | None,
           dedup: Dedup, drapeaux: set[str], auto_publication: bool) -> tuple[str, set[str]]:
    """Renvoie (décision, drapeaux complétés). Au moindre doute : needs_review."""
    if triage.is_event == "no":
        return "rejected", drapeaux
    drapeaux = set(drapeaux)
    if triage.is_event == "uncertain" or not triage.in_scope:
        drapeaux.add("out_of_scope_uncertain")
    if dedup.status == "possible_duplicate":
        drapeaux.add("possible_duplicate")
    if champs_peu_surs(champs) or min([classification.event_type.confidence] +
                                      [t.confidence for t in classification.themes]) < 0.6:
        drapeaux.add("low_confidence")
    # Un lien non testé (« warn ») n'est pas une preuve qu'il répond : pas de publication directe.
    lien_teste = any(c.rule == "official_url_reachable" and c.status == "pass" for c in checks)
    sur = not drapeaux and lien_teste and not any(c.status == "fail" for c in checks)
    return ("auto_publish" if sur and auto_publication else "needs_review"), drapeaux
