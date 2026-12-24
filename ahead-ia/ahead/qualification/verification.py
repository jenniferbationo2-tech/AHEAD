"""Étape 3 — Vérification par le code. Aucune valeur n'est corrigée ici : on constate, on signale."""
from datetime import date
from typing import Any, Callable

from ahead.contrats import CHAMPS_LIEU, CHAMPS_OBLIGATOIRES, Check, Fields
from ahead.qualification.securite import injections
from ahead.qualification.source import SourceAnnonce
from ahead.referentiels import CODES_ISO, DEVISES, VILLES, sans_accents

# Reçoit une URL, renvoie le code HTTP ou None si le site ne répond pas. Remplaçable dans les tests.
Joindre = Callable[[str], int | None]


def joindre_http(url: str) -> int | None:
    import httpx
    from ahead.config import utiliser_certificats_du_systeme
    utiliser_certificats_du_systeme()
    entetes = {"User-Agent": "AHEAD-Bot/0.1"}   # générique : aucune adresse personnelle (Annexe A §6.1)
    try:
        with httpx.Client(follow_redirects=True, timeout=8, headers=entetes) as client:
            with client.stream("GET", url) as r:   # on lit l'en-tête, pas la page
                return r.status_code
    except httpx.HTTPError:
        return None


def champs_manquants(champs: Fields) -> list[str]:
    en_ligne = champs.event_format.value == "online"
    return [n for n in CHAMPS_OBLIGATOIRES
            if getattr(champs, n).value is None and not (en_ligne and n in CHAMPS_LIEU)]


def verifier(champs: Fields, source: SourceAnnonce, aujourd_hui: date, journal: dict[str, Any],
             joindre: Joindre | None = None) -> tuple[list[Check], set[str]]:
    checks, drapeaux = [], set()

    def noter(regle, etat, detail=None, drapeau=None):
        checks.append(Check(rule=regle, status=etat, detail=detail))
        if drapeau:
            drapeaux.add(drapeau)

    debut, fin = champs.start_date.value, champs.end_date.value
    if journal["retires"]:
        noter("evidence_in_source", "warn", "valeurs retirées, preuve introuvable : " + ", ".join(journal["retires"]))
    else:
        noter("evidence_in_source", "pass")
    if journal["refus_llm"]:
        noter("llm_values_proven", "warn", "propositions du LLM refusées : " + ", ".join(journal["refus_llm"]))

    manquants = champs_manquants(champs)
    if champs.date_precision.value not in (None, "day", "month"):
        manquants.append("date_precision (au moins le mois)")   # Annexe A §4.2, règle 4
    noter("required_fields", "fail" if manquants else "pass", ", ".join(manquants) or None,
          "missing_required" if manquants else None)

    if debut and fin:
        ok = fin >= debut
        noter("end_after_start", "pass" if ok else "fail", None if ok else f"{fin} avant {debut}", None if ok else "conflict")
        if ok and (fin - debut).days > 31:
            noter("duration_plausible", "warn", f"{(fin - debut).days} jours", "low_confidence")
    if debut:
        # Précision au mois : « mars 2027 » n'est passé qu'une fois le mois fini.
        passe = (debut.year, debut.month) < (aujourd_hui.year, aujourd_hui.month) \
            if champs.date_precision.value == "month" else (fin if fin and fin >= debut else debut) < aujourd_hui
        noter("start_in_future", "fail" if passe else "pass", f"{debut}" if passe else None, "date_in_past" if passe else None)
    if journal["conflit"]:
        noter("sources_agree_on_dates", "fail", journal["conflit"], "conflict")

    pays = champs.country_code.value
    if pays:
        ok = pays in CODES_ISO
        noter("country_iso_valid", "pass" if ok else "fail", None if ok else pays, None if ok else "conflict")
        connue = VILLES.get(sans_accents(champs.city.value or "").lower())
        if ok and connue and connue[1] != pays:
            # « Paris, Texas » existe : on prévient, on ne corrige pas.
            noter("city_matches_country", "warn", f"{champs.city.value} est connue en {connue[1]}, fiche en {pays}", "conflict")
    if champs.price_min.value is not None or champs.price_max.value is not None:
        devise = champs.currency.value
        noter("currency_if_price", "pass" if devise in DEVISES else "fail", None if devise in DEVISES else f"devise : {devise}")
    if fin or debut:
        for nom in ("registration_deadline", "early_bird_deadline", "cfp_deadline"):
            limite = getattr(champs, nom).value
            if limite and limite > (fin or debut):
                noter("deadline_before_end", "fail", f"{nom} = {limite}, après l'événement", "conflict")

    url = champs.official_url.value
    if url:
        if joindre is None:
            noter("official_url_reachable", "warn", "non testé")
        else:
            code = joindre(url)
            ok = code is not None and code < 400
            noter("official_url_reachable", "pass" if ok else "fail", f"HTTP {code}" if code else "aucune réponse",
                  None if ok else "url_unreachable")
    if not source.raw.robots_allowed:
        noter("robots_allowed", "fail", "collecte non autorisée par robots.txt")
    suspects = injections(source.texte) or injections(str(source.donnees))
    if suspects:
        noter("prompt_injection", "fail", f"texte suspect : « {suspects[0]} »", "low_confidence")
    return checks, drapeaux
