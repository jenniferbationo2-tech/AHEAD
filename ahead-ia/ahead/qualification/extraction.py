"""
Étape 2 — Extraction avec preuve.

Ordre : données structurées, puis règles, puis LLM pour les champs importants encore vides.
Le LLM ne peut ni écraser une valeur lue par le code, ni faire entrer une valeur que le code
ne retrouve pas dans l'extrait qu'il cite.
"""
import re
from datetime import date
from typing import Any

from ahead.contrats import Champ, Fields
from ahead.llm import LLM, LLMIndisponible
from ahead.modeles import contexte
from ahead.qualification.dates import trouver_dates
from ahead.qualification.regles import date_de_l_evenement, extraire_regles
from ahead.qualification.source import SourceAnnonce, champ, retirer_sans_preuve
from ahead.qualification.structure import extraire_structure
from ahead.referentiels import VILLES, code_pays, pays_dans, sans_accents
from ahead.texte import mots, normaliser

CONFIANCE_LLM = 0.75   # sous le seuil d'auto-publication : une fiche lue par le LLM passe toujours par un humain
CHAMPS_LLM = {
    "title": "nom officiel de l'événement",
    "start_date": "premier jour, au format AAAA-MM-JJ",
    "end_date": "dernier jour, au format AAAA-MM-JJ",
    "city": "ville",
    "country": "nom du pays",
    "venue_name": "nom du bâtiment ou du lieu",
    "event_format": "in_person, online ou hybrid",
    "organizer": "nom de l'organisateur",
}
_ESSENTIELS = ("title", "start_date", "city", "country_code", "event_format")
_UN_CHAMP = {"type": "object", "required": ["value", "evidence"],
             "properties": {"value": {"type": ["string", "null"]}, "evidence": {"type": ["string", "null"]}}}


def _schema(noms: list[str]) -> dict[str, Any]:
    return {"type": "object", "required": noms, "properties": {n: _UN_CHAMP for n in noms}}


def _consignes(noms: list[str]) -> str:
    liste = "\n".join(f"- {n} : {CHAMPS_LLM[n]}" for n in noms)
    return ("Tu extrais des informations d'une annonce d'événement.\n" + liste +
            "\nPour chaque champ : value = la valeur, evidence = la citation EXACTE, copiée mot pour mot, qui la prouve."
            "\nSi le texte ne donne pas l'information : value = null et evidence = null. N'invente rien, ne déduis rien.")


def valeur_llm(nom: str, valeur: str, preuve: str) -> tuple[str, Any] | None:
    """Contrôle une proposition du LLM : la valeur doit se lire DANS la preuve. Renvoie (champ C2, valeur) ou None."""
    if nom in ("start_date", "end_date"):
        try:
            jour = date.fromisoformat(valeur)
        except ValueError:
            return None
        lues = trouver_dates(preuve)
        bornes = {b for d in lues if d.precision == "day"
                  for b in ((d.debut, d.fin) if nom == "start_date" else (d.fin or d.debut,)) if b}
        return (nom, jour) if jour in bornes else None
    if nom == "country":
        code = code_pays(valeur)
        prouve = code and (code in {code_pays(p[0]) for p in pays_dans(preuve)})
        return ("country_code", code) if prouve else None
    if nom == "event_format":
        indices = {"online": r"online|virtual|en ligne|webina", "hybrid": r"hybrid",
                   "in_person": r"person|pr[ée]sentiel|on-?site|venue|cent(?:er|re)|h[ôo]tel|hall|palais|universit"}
        return (nom, valeur) if valeur in indices and re.search(indices[valeur], preuve, re.I) else None
    if len(valeur) > 200 or normaliser(valeur) not in normaliser(preuve):
        return None
    if nom == "organizer":
        return "organizers", [{"name": valeur.strip()}]
    if nom == "title" and len(mots(valeur)) == 0:
        return None
    return nom, valeur.strip()


def completer_par_llm(champs: Fields, source: SourceAnnonce, llm: LLM) -> tuple[Fields, list[str]]:
    """Demande au LLM les seuls champs vides. Renvoie aussi les propositions refusées par le code."""
    correspond = {"country": "country_code", "organizer": "organizers"}
    vides = [n for n in CHAMPS_LLM if getattr(champs, correspond.get(n, n)).value is None]
    reponse = llm.generer_json(_consignes(vides), source.texte[:contexte("texte_max_caracteres")], _schema(vides))
    ajouts, refus = {}, []
    for nom in vides:
        r = reponse.get(nom)
        valeur, preuve = (r.get("value"), r.get("evidence")) if isinstance(r, dict) else (None, None)
        if not isinstance(valeur, str) or not valeur.strip() or valeur.strip().lower() in ("null", "none"):
            continue
        accepte = valeur_llm(nom, valeur.strip(), preuve) if isinstance(preuve, str) and source.contient(preuve) else None
        if accepte is None:
            refus.append(nom)
            continue
        ajouts[accepte[0]] = champ(accepte[1], preuve, CONFIANCE_LLM, "llm")
    if "start_date" in ajouts and champs.date_precision.value is None:
        ajouts["date_precision"] = champ("day", ajouts["start_date"].evidence, CONFIANCE_LLM, "rule")
        ajouts["edition_year"] = champ(ajouts["start_date"].value.year, ajouts["start_date"].evidence, CONFIANCE_LLM, "rule")
    if "city" in ajouts and champs.timezone.value is None:
        connue = VILLES.get(sans_accents(ajouts["city"].value).lower())
        if connue:
            ajouts["timezone"] = champ(connue[2], ajouts["city"].evidence, CONFIANCE_LLM, "rule")
    return fusionner(champs, Fields(**ajouts)), refus


def fusionner(prioritaire: Fields, complement: Fields) -> Fields:
    def choisir(nom) -> Champ:
        premier = getattr(prioritaire, nom)
        return premier if premier.value is not None else getattr(complement, nom)
    return Fields(**{nom: choisir(nom) for nom in Fields.model_fields})


def _completer_lieu_et_format(champs: Fields) -> Fields:
    """Déductions sûres à partir de champs déjà prouvés (fuseau d'une ville connue, présentiel si adresse)."""
    ajouts = {}
    connue = VILLES.get(sans_accents(champs.city.value or "").lower())
    if connue and champs.country_code.value in (None, connue[1]):
        if champs.timezone.value is None:
            ajouts["timezone"] = champ(connue[2], champs.city.evidence, 0.9, "rule")
        if champs.country_code.value is None:
            ajouts["country_code"] = champ(connue[1], champs.city.evidence, min(0.85, champs.city.confidence), "rule")
    if champs.event_format.value is None and champs.city.value is not None:
        # Même règle que l'exemple de l'Annexe B §4.3 : un lieu physique annoncé, aucune diffusion mentionnée.
        ajouts["event_format"] = champ("in_person", champs.city.evidence, min(0.85, champs.city.confidence), "rule")
    return fusionner(champs, Fields(**ajouts))


def dates_en_conflit(structure: Fields, source: SourceAnnonce) -> str | None:
    """Le texte et les données structurées annoncent-ils des dates différentes ?"""
    officielle = structure.start_date.value
    meilleure, candidates = date_de_l_evenement(source)
    if officielle is None:
        # Deux intervalles différents dans le même texte : lequel est le bon ?
        intervalles = {(d.debut, d.fin) for d in candidates if d.fin and d.debut >= source.raw.collected_at.date()}
        return f"plusieurs intervalles de dates dans le texte ({len(intervalles)})" if len(intervalles) > 1 else None
    if meilleure is None or meilleure.precision != "day":
        return None
    fin = structure.end_date.value or officielle
    compatibles = [d for d in candidates if d.precision == "day" and officielle <= d.debut <= max(fin, officielle)]
    if compatibles or not meilleure.fin:
        return None
    return f"données structurées : {officielle} ; texte : « {meilleure.extrait} »"


def extraire(source: SourceAnnonce, llm: LLM | None = None) -> tuple[Fields, dict[str, Any]]:
    """Renvoie (champs prouvés, journal) ; le journal alimente les vérifications et les drapeaux."""
    structure = extraire_structure(source)
    regles = extraire_regles(source)
    conflit = dates_en_conflit(structure, source)
    champs = _completer_lieu_et_format(fusionner(structure, regles))
    if champs.event_format.value == "online" and champs.city.method == "rule":
        # Une ville citée dans la page d'un événement en ligne n'est pas son lieu.
        champs = champs.model_copy(update={n: Champ() for n in ("city", "country_code", "timezone")})
    if conflit:
        pourvu = champs.start_date
        if pourvu.value:
            champs = champs.model_copy(update={"start_date": champ(pourvu.value, pourvu.evidence, 0.5, pourvu.method)})

    refus, llm_etat = [], "non utilisé"
    lieu_requis = champs.event_format.value != "online"
    manque = [n for n in _ESSENTIELS if getattr(champs, n).value is None
              and (lieu_requis or n not in ("city", "country_code"))]
    if manque and llm and source.corps.strip():
        try:
            champs, refus = completer_par_llm(champs, source, llm)
            champs, llm_etat = _completer_lieu_et_format(champs), "utilisé"
        except LLMIndisponible as e:
            llm_etat = f"indisponible ({e})"
    champs, retires = retirer_sans_preuve(champs, source)
    return champs, {"conflit": conflit, "refus_llm": refus, "retires": retires, "llm": llm_etat}
