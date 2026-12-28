"""
Moteur de pertinence (contrat C6, Annexe B §8).

Entrée : un profil (les 3 questions facultatives : thèmes, lieu, types) + les événements publiés.
Sortie : les événements recommandés, chacun avec des RAISONS EN MOTS.

Les règles de l'Annexe B §8.2 :
  1. Contraintes d'abord (filtre strict) : date future, événement non annulé, lieu, type, format.
  2. Puis classement : thèmes communs, proximité de la date, statut vérifié en bonus.
     (La similarité sémantique via /v1/embed de Jaurès viendra s'ajouter ici.)
  3. Raisons : uniquement des faits vrais, avec un code et une phrase.
  4. Le score interne NE SORT JAMAIS vers l'utilisateur (pas de pourcentage).
  5. Trop peu de résultats : on relâche une contrainte et on le dit (relaxed_constraints).
"""
from datetime import date

from pydantic import BaseModel, Field

from ahead.contrats import Evenement, Strict
from ahead.enums import (CONTINENT_LIBELLES, EVENT_FORMATS, EVENT_TYPES, THEMES, Continent,
                         EventFormat, EventType, Theme)

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]

# Poids du classement. Volontairement simples et lisibles ; à calibrer sur le jeu d'évaluation.
POIDS_THEME = 3        # par thème commun avec le profil
POIDS_BIENTOT = 2      # commence dans les 60 jours
POIDS_CETTE_ANNEE = 1  # commence dans les 180 jours
POIDS_VERIFIE = 1      # fiche vérifiée par l'équipe
POIDS_CFP = 1          # appel à intervenants encore ouvert (dans les 45 jours)

# Ordre dans lequel on relâche les contraintes si les résultats sont trop peu nombreux.
ORDRE_RELACHEMENT = ["location", "format", "type", "themes"]


# ── Entrée : le profil ──────────────────────────────────────────────

class Profil(Strict):
    """Les 3 questions du rapport UX. Tout est facultatif : profil vide = sélection générale."""
    themes: list[Theme] = []
    continents: list[Continent] = []
    event_types: list[EventType] = []
    event_formats: list[EventFormat] = []
    language: str = "fr"


# ── Sortie : les recommandations ────────────────────────────────────

class Raison(BaseModel):
    code: str   # theme_match, location_match, type_match, format_match, date_soon, deadline_soon, online_access
    texte: str  # la phrase affichée par Steve


class Recommandation(BaseModel):
    event_id: str
    title: str
    rank: int
    reasons: list[Raison] = Field(min_length=1)


class Resultat(BaseModel):
    recommendations: list[Recommandation]
    relaxed_constraints: list[str] = []


# ── Petits outils d'affichage ───────────────────────────────────────

def date_en_lettres(d: date) -> str:
    jour = "1er" if d.day == 1 else str(d.day)
    return f"{jour} {MOIS[d.month - 1]} {d.year}"


def periode(e: Evenement) -> str:
    if e.end_date and e.end_date != e.start_date:
        return f"du {date_en_lettres(e.start_date)} au {date_en_lettres(e.end_date)}"
    return f"le {date_en_lettres(e.start_date)}"


# ── Étape 1 : les contraintes ───────────────────────────────────────

def respecte(e: Evenement, p: Profil, aujourd_hui: date, relachees: set) -> bool:
    if e.start_date < aujourd_hui or e.event_status in ("cancelled", "completed"):
        return False  # jamais relâché
    if p.continents and "location" not in relachees:
        # Un événement en ligne est accessible depuis n'importe quel continent.
        if e.event_format != "online" and e.continent not in p.continents:
            return False
    if p.event_types and "type" not in relachees and e.event_type not in p.event_types:
        return False
    if p.event_formats and "format" not in relachees and e.event_format not in p.event_formats:
        return False
    if p.themes and "themes" not in relachees and not set(e.themes) & set(p.themes):
        return False
    return True


# ── Étape 2 et 3 : le classement et les raisons ─────────────────────

def evaluer(e: Evenement, p: Profil, aujourd_hui: date) -> tuple[int, list[Raison]]:
    """Renvoie (score interne, raisons). Chaque point de score correspond à une raison vraie."""
    score, raisons = 0, []

    communs = [t for t in e.themes if t in p.themes]
    if communs:
        score += POIDS_THEME * len(communs)
        libelles = ", ".join(THEMES[t] for t in communs)
        raisons.append(Raison(code="theme_match", texte=f"Correspond à vos thèmes : {libelles}."))

    if p.continents and e.event_format != "online" and e.continent in p.continents:
        lieu = f"{e.city}, " if e.city else ""
        raisons.append(Raison(code="location_match",
                              texte=f"A lieu dans votre zone : {lieu}{CONTINENT_LIBELLES[e.continent]}."))
    elif p.continents and e.event_format == "online":
        raisons.append(Raison(code="online_access", texte="En ligne : accessible depuis chez vous."))

    if p.event_types and e.event_type in p.event_types:
        raisons.append(Raison(code="type_match", texte=f"Type recherché : {EVENT_TYPES[e.event_type].lower()}."))
    if p.event_formats and e.event_format in p.event_formats:
        raisons.append(Raison(code="format_match", texte=f"Format recherché : {EVENT_FORMATS[e.event_format].lower()}."))

    jours = (e.start_date - aujourd_hui).days
    if jours <= 60:
        score += POIDS_BIENTOT
        raisons.append(Raison(code="date_soon", texte=f"C'est bientôt : {periode(e)}."))
    elif jours <= 180:
        score += POIDS_CETTE_ANNEE

    if e.cfp_deadline and 0 <= (e.cfp_deadline - aujourd_hui).days <= 45:
        score += POIDS_CFP
        raisons.append(Raison(code="deadline_soon",
                              texte=f"Appel à intervenants ouvert jusqu'au {date_en_lettres(e.cfp_deadline)}."))

    if e.verification_status == "verified":
        score += POIDS_VERIFIE

    if not raisons:  # profil vide : on explique quand même pourquoi l'événement est là
        raisons.append(Raison(code="date_soon", texte=f"Prochain événement du domaine : {periode(e)}."))
    return score, raisons


def recommander(p: Profil, evenements: list[Evenement], aujourd_hui: date, k: int = 5) -> Resultat:
    relachees: set = set()
    candidats = [e for e in evenements if respecte(e, p, aujourd_hui, relachees)]

    # Trop peu de résultats : on relâche les contraintes une par une, dans l'ordre prévu.
    for contrainte in ORDRE_RELACHEMENT:
        if len(candidats) >= k:
            break
        actives = {"location": p.continents, "format": p.event_formats,
                   "type": p.event_types, "themes": p.themes}[contrainte]
        if actives:
            relachees.add(contrainte)
            candidats = [e for e in evenements if respecte(e, p, aujourd_hui, relachees)]

    # Dédoublonnage par URL officielle : deux fiches de sources différentes
    # peuvent pointer vers le même événement.
    vus_urls: set = set()
    candidats_uniques = []
    for e in candidats:
        url_norm = e.official_url.rstrip("/").lower()
        if url_norm not in vus_urls:
            vus_urls.add(url_norm)
            candidats_uniques.append(e)
    candidats = candidats_uniques

    notes = [(evaluer(e, p, aujourd_hui), e) for e in candidats]
    # Tri : score décroissant, puis date la plus proche en cas d'égalité.
    notes.sort(key=lambda x: (-x[0][0], x[1].start_date))

    return Resultat(
        recommendations=[
            Recommandation(event_id=str(e.event_id), title=e.title, rank=i + 1, reasons=raisons)
            for i, ((_, raisons), e) in enumerate(notes[:k])
        ],
        relaxed_constraints=[c for c in ORDRE_RELACHEMENT if c in relachees],
    )
