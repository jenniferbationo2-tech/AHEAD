"""
Moteur de pertinence (contrat C6, Annexe B §8).

Entrée : un profil (les 3 questions facultatives : thèmes, lieu, types) + les événements publiés.
Sortie : les événements recommandés, chacun avec des RAISONS EN MOTS.

Les règles de l'Annexe B §8.2 :
  1. Contraintes d'abord (filtre strict) : date future, événement non annulé, lieu, type, format.
  2. Puis classement : thèmes communs, proximité de la date, statut vérifié en bonus.
     La similarité sémantique (embeddings) départage les événements, sans jamais dépasser un thème commun.
  3. Raisons : uniquement des faits vrais, avec un code et une phrase.
  4. Le score interne NE SORT JAMAIS vers l'utilisateur (pas de pourcentage).
  5. Trop peu de résultats : on relâche une contrainte et on le dit (relaxed_constraints).
  6. Actions : s'inscrire, proposer une intervention, ou préparer. Toute date limite citée vient de la fiche.
"""
from datetime import date
from uuid import UUID

import numpy as np
from pydantic import BaseModel, Field

from ahead.contrats import (ActionC6, CodePays, DemandeRecommandation, Evenement, RaisonC6, RecommandationC6,
                             ReponseRecommandation, Strict)
from ahead.embeddings import Embedder
from ahead.enums import (CONTINENT_LIBELLES, EVENT_FORMATS, EVENT_TYPES, THEMES, Continent,
                         EventFormat, EventType, Theme)
from ahead.rag.document import texte_a_vectoriser
from ahead.referentiels import NOM_PAYS_FR, meme_nom_de_ville
from ahead.texte import date_en_lettres, periode_en_lettres

VERSION_MODELE = "reco@1.0.0"

# Poids du classement. Volontairement simples et lisibles ; à calibrer sur le jeu d'évaluation.
POIDS_THEME = 3        # par thème commun avec le profil
POIDS_BIENTOT = 2      # commence dans les 60 jours
POIDS_CETTE_ANNEE = 1  # commence dans les 180 jours
POIDS_VERIFIE = 1      # fiche vérifiée par l'équipe
POIDS_CFP = 1          # appel à intervenants encore ouvert (dans les 45 jours)
POIDS_SENS = 2         # proximité de sens entre le profil et l'événement (0 à 1, multipliée par ce poids)

# Ordre dans lequel on relâche les contraintes si les résultats sont trop peu nombreux.
ORDRE_RELACHEMENT = ["location", "format", "type", "themes"]


# ── Entrée : le profil ──────────────────────────────────────────────

class Profil(Strict):
    """Les 3 questions du rapport UX. Tout est facultatif : profil vide = sélection générale."""
    themes: list[Theme] = []
    continents: list[Continent] = []
    countries: list[CodePays] = []
    cities: list[str] = []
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
    actions: list[ActionC6] = Field(min_length=1)


class Resultat(BaseModel):
    recommendations: list[Recommandation]
    relaxed_constraints: list[str] = []


# ── Petits outils d'affichage ───────────────────────────────────────

def periode(e: Evenement) -> str:
    return periode_en_lettres(e.start_date, e.end_date, e.date_precision)


def lieu_en_mots(e: Evenement) -> str:
    morceaux = [e.city, NOM_PAYS_FR.get(e.country_code or "") or (CONTINENT_LIBELLES[e.continent] if e.continent else None)]
    return ", ".join(m for m in morceaux if m)


# ── Étape 1 : les contraintes ───────────────────────────────────────

def dans_la_zone(e: Evenement, p: Profil) -> bool:
    """Continents, pays et villes demandés s'additionnent : il suffit que l'un corresponde."""
    return (e.continent in p.continents or e.country_code in p.countries
            or any(meme_nom_de_ville(e.city or "", v) for v in p.cities))


def lieu_demande(p: Profil) -> bool:
    return bool(p.continents or p.countries or p.cities)


def respecte(e: Evenement, p: Profil, aujourd_hui: date, relachees: set) -> bool:
    if e.start_date < aujourd_hui or e.event_status in ("cancelled", "completed"):
        return False  # jamais relâché
    if lieu_demande(p) and "location" not in relachees:
        # Un événement en ligne est accessible depuis n'importe où.
        if e.event_format != "online" and not dans_la_zone(e, p):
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

    if e.event_format != "online" and dans_la_zone(e, p):
        raisons.append(Raison(code="location_match", texte=f"A lieu dans votre zone : {lieu_en_mots(e)}."))
    elif lieu_demande(p) and e.event_format == "online":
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
        raisons.append(Raison(code="upcoming", texte=f"Prochain événement du domaine : {periode(e)}."))
    return score, raisons


# ── Étape 4 : quoi faire maintenant ─────────────────────────────────

def actions(e: Evenement, aujourd_hui: date) -> list[ActionC6]:
    """Au plus trois actions, la plus urgente d'abord. Rien n'est supposé : pas de date dans la fiche, pas de date affichée."""
    if e.event_status == "postponed":
        return [ActionC6(code="prepare", label="Événement reporté : vérifiez la nouvelle date sur le site officiel.")]
    trouvees = []
    if e.registration_deadline and e.registration_deadline >= aujourd_hui:
        trouvees.append(ActionC6(code="register", deadline=e.registration_deadline,
                                 label=f"S'inscrire avant le {date_en_lettres(e.registration_deadline)}, sur le site officiel."))
    if e.cfp_deadline and e.cfp_deadline >= aujourd_hui:
        trouvees.append(ActionC6(code="submit_talk", deadline=e.cfp_deadline,
                                 label=f"Proposer une intervention avant le {date_en_lettres(e.cfp_deadline)}."))
    if trouvees:
        return sorted(trouvees, key=lambda a: a.deadline)
    if e.registration_deadline:
        return [ActionC6(code="prepare", label="Les inscriptions sont closes depuis le "
                                               f"{date_en_lettres(e.registration_deadline)} : si vous êtes inscrit, préparez votre venue.")]
    verbe = "votre participation en ligne" if e.event_format == "online" else "votre venue"
    return [ActionC6(code="prepare", label=f"Préparer {verbe}, {periode(e)} ; date limite d'inscription à confirmer "
                                           "sur le site officiel.")]


# ── Similarité de sens (facultative) ────────────────────────────────

def similarites(p: Profil, evenements: list[Evenement], embedder: Embedder,
                vecteurs: dict[UUID, np.ndarray] | None = None) -> dict[str, float]:
    """Proximité profil / événement, ramenée entre 0 et 1 SUR CE LOT. Sans thème demandé, rien à comparer.
    `vecteurs` : ceux de l'index RAG. Les réutiliser évite de vectoriser tout le catalogue à chaque demande."""
    if not p.themes or not evenements:
        return {}
    profil = embedder.encoder([", ".join(THEMES[t] for t in p.themes)], "query")[0]
    connus = dict(vecteurs or {})
    if nouveaux := [e for e in evenements if e.event_id not in connus]:
        connus |= zip([e.event_id for e in nouveaux], embedder.encoder([texte_a_vectoriser(e) for e in nouveaux], "passage"))
    notes = np.stack([connus[e.event_id] for e in evenements]) @ profil
    ecart = float(notes.max() - notes.min())
    if ecart < 1e-6:
        return {}
    return {str(e.event_id): float((n - notes.min()) / ecart) for e, n in zip(evenements, notes)}


def recommander(p: Profil, evenements: list[Evenement], aujourd_hui: date, k: int = 5,
                sens: dict[str, float] | None = None) -> Resultat:
    """`sens` : similarités calculées par similarites() ; absent, le classement ne repose que sur les règles."""
    sens = sens or {}
    relachees: set = set()
    candidats = [e for e in evenements if respecte(e, p, aujourd_hui, relachees)]

    # Trop peu de résultats : on relâche les contraintes une par une, dans l'ordre prévu.
    for contrainte in ORDRE_RELACHEMENT:
        if len(candidats) >= k:
            break
        actives = {"location": lieu_demande(p), "format": p.event_formats,
                   "type": p.event_types, "themes": p.themes}[contrainte]
        if actives:
            relachees.add(contrainte)
            candidats = [e for e in evenements if respecte(e, p, aujourd_hui, relachees)]

    # Dédoublonnage par URL officielle ET date : deux fiches de sources différentes peuvent pointer vers
    # le même événement, mais une même adresse sert aussi à plusieurs éditions (2026, 2027...).
    vus_urls: set = set()
    candidats_uniques = []
    for e in candidats:
        url_norm = (e.official_url.rstrip("/").lower(), e.start_date)
        if url_norm not in vus_urls:
            vus_urls.add(url_norm)
            candidats_uniques.append(e)
    candidats = candidats_uniques

    notes = [(evaluer(e, p, aujourd_hui), e) for e in candidats]
    # Tri : score décroissant, puis date la plus proche en cas d'égalité.
    notes.sort(key=lambda x: (-(x[0][0] + POIDS_SENS * sens.get(str(x[1].event_id), 0)), x[1].start_date, x[1].title))

    return Resultat(
        recommendations=[
            Recommandation(event_id=str(e.event_id), title=e.title, rank=i + 1, reasons=raisons,
                           actions=actions(e, aujourd_hui))
            for i, ((_, raisons), e) in enumerate(notes[:k])
        ],
        # On n'annonce un élargissement que si un résultat affiché en dépend vraiment.
        relaxed_constraints=[c for c in ORDRE_RELACHEMENT if c in relachees
                             and any(not respecte(e, p, aujourd_hui, relachees - {c}) for _, e in notes[:k])],
    )


# ── Contrat C6 : ce que Luc appelle ─────────────────────────────────

def repondre_c6(demande: DemandeRecommandation, evenements: list[Evenement], aujourd_hui: date,
                embedder: Embedder | None = None, vecteurs: dict[UUID, np.ndarray] | None = None) -> ReponseRecommandation:
    """Traduit le contrat C6 vers le moteur, et le résultat vers le contrat. Le score n'y figure pas."""
    d, exclus = demande.profile, set(demande.exclude_event_ids)
    profil = Profil(themes=d.themes, continents=d.locations.continents, countries=d.locations.countries,
                    cities=d.locations.cities, event_types=d.event_types, event_formats=d.formats, language=demande.language)
    a_partir_de = max(demande.date_from or aujourd_hui, aujourd_hui)
    candidats = [e for e in evenements if e.event_id not in exclus and e.publication_status == "published"
                 and e.start_date >= a_partir_de]
    sens = {}
    if embedder:
        # Seuls les événements encore possibles sont comparés : la similarité reste rapide.
        sens = similarites(profil, [e for e in candidats if respecte(e, profil, aujourd_hui, set(ORDRE_RELACHEMENT[:3]))],
                           embedder, vecteurs)
    resultat = recommander(profil, candidats, aujourd_hui, demande.limit, sens)
    return ReponseRecommandation(
        model_version=VERSION_MODELE, relaxed_constraints=resultat.relaxed_constraints,
        items=[RecommandationC6(event_id=r.event_id, rank=r.rank, actions=r.actions,
                                reasons=[RaisonC6(code=x.code, label=x.texte) for x in r.reasons])
               for r in resultat.recommendations])
