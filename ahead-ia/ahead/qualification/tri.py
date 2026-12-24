"""Étape 1 — Tri : est-ce un événement, et est-il dans le périmètre d'AHEAD ?"""
import re

from ahead.contrats import Triage
from ahead.llm import LLM, LLMIndisponible
from ahead.qualification.dates import trouver_dates
from ahead.qualification.source import SourceAnnonce
from ahead.qualification.structure import objet_evenement
from ahead.referentiels import MOTIFS_THEMES

# Noms propres d'événements : « DroidCon », « PyCon », « DevFest ». La casse compte : « beacon » n'en est pas un.
_NOM_PROPRE = re.compile(r"\b(?:[A-Z]\w*(?:Con|CON|Conf|CONF|Fest|Nation|DEM)|\w+con)\b(?= \d{2,4}|[^\w]|$)")
_ANNEE = re.compile(r"\b20\d\d\b")
NOM_EVENEMENT = re.compile(
    r"\b(conf[ée]rences?|conf|con|summits?|sommets?|forums?|salons?|expo|symposium|congr[èe]s|congress|colloque|"
    r"meetup|hackathon|webinaire|webinar|workshops?|ateliers?|days?|convention|festival|camp|fair|week|livestream|konferenz|tagung|tage)\b", re.I)
_SIGNES = re.compile(
    r"\b(tickets?|billets?|register|registration|inscriptions?|inscrivez|speakers?|intervenants?|agenda|programme|"
    r"venue|sponsors?|call for (?:papers|proposals|speakers)|cfp|keynotes?|attendees|participants|join us|"
    r"aura lieu|se tiendra|takes? place|réunira)\b", re.I)
_AUTRE_CHOSE = re.compile(
    r"\b(we are hiring|we're hiring|job (?:offer|description|opening|board)|offre d'emploi|(?:en|un|contrat) cd[id]|"
    r"stage de fin d'[ée]tudes|recrut(?:e|ons|ement)|scholarships?|bourses? d'[ée]tudes?|"
    r"promo(?:tion)? de la semaine|soldes|en boutique|add to cart|ajouter au panier|"
    r"recap|retour sur|compte[- ]rendu|release notes|changelog|pull requests?)\b", re.I)

_SCHEMA = {"type": "object", "required": ["is_event", "in_scope", "reason"], "properties": {
    "is_event": {"type": "string", "enum": ["yes", "no", "uncertain"]},
    "in_scope": {"type": "boolean"}, "reason": {"type": "string"}}}
_CONSIGNES = """Tu tries des annonces pour une plateforme d'événements technologiques.
is_event = "yes" si le texte annonce UN événement daté (conférence, salon, sommet, forum, congrès) auquel on peut
assister ; "no" pour une offre d'emploi, une promotion, un article, un compte rendu ou une page d'entreprise ;
"uncertain" si tu hésites. in_scope = true si le sujet est technologique, numérique ou l'investissement tech.
reason = une phrase courte en français."""


def est_technologique(texte: str) -> bool:
    return any(m.search(texte) for m in MOTIFS_THEMES.values()) or bool(
        re.search(r"\b(tech\w*|numérique|digital|software|logiciels?|developers?|développeurs?|programming|javascript|"
                  r"typescript|python|java|php|kotlin|golang|gophers?|rust|react|angular|web|api|open source|droidcon|"
                  r"engineering|computing|informatique|innovation|it)\b", texte, re.I))


def trier(source: SourceAnnonce, llm: LLM | None = None) -> Triage:
    objet, _ = objet_evenement(source.donnees)
    dans_perimetre = est_technologique(source.texte + " " + str((objet or {}).get("name", "")))
    if objet and objet.get("name") and objet.get("startDate"):
        return Triage(is_event="yes", in_scope=dans_perimetre,
                      reason="Données structurées d'événement : nom et date de début présents.")

    texte = source.texte
    # Le titre et le début disent de quoi parle la page ; le bas de page parle de tout.
    tete = f"{source.titre}\n{source.corps[:1500]}"
    autre = _AUTRE_CHOSE.search(tete)
    signes = {m.group(1).lower() for m in _SIGNES.finditer(texte)}
    nom, dates = NOM_EVENEMENT.search(tete) or _NOM_PROPRE.search(source.titre), trouver_dates(texte)
    nom_en_titre = NOM_EVENEMENT.search(source.titre) or _NOM_PROPRE.search(source.titre)

    if autre and not (nom_en_titre and (dates or _ANNEE.search(source.titre))):
        return Triage(is_event="no", in_scope=False, reason=f"Autre type de page : « {autre.group(0)} ».")
    if nom and dates and signes:
        return Triage(is_event="yes", in_scope=dans_perimetre,
                      reason=f"Mot d'événement (« {nom.group(0)} »), date (« {dates[0].extrait} ») et "
                             f"signe d'organisation (« {sorted(signes)[0]} »).")
    if nom_en_titre and _ANNEE.search(source.titre) and (dates or len(signes) >= 2):
        # « JSNation 2027 » + billets + intervenants : un événement, même si sa date n'est pas encore lisible.
        return Triage(is_event="yes", in_scope=dans_perimetre, reason=f"Édition nommée dans le titre : « {source.titre[:80]} ».")
    if not nom and not dates and len(signes) < 2:
        return Triage(is_event="no", in_scope=False, reason="Ni nom d'événement, ni date, ni programme.")

    if llm:
        try:
            r = llm.generer_json(_CONSIGNES, texte[:3000], _SCHEMA)
            # Le LLM seul ne suffit jamais à dire « oui » : sans date trouvée par le code, on reste incertain.
            verdict = r["is_event"] if r["is_event"] != "yes" or dates else "uncertain"
            return Triage(is_event=verdict, in_scope=bool(r["in_scope"]) and verdict != "no",
                          reason=f"Avis du LLM : {str(r['reason'])[:200] or 'sans raison'}")
        except (LLMIndisponible, KeyError, ValueError, TypeError):
            pass
    manque = [m for m, present in (("nom d'événement", nom), ("date", dates), ("signe d'organisation", signes))
              if not present]
    return Triage(is_event="uncertain", in_scope=dans_perimetre, reason=f"Indices incomplets : manque {', '.join(manque)}.")
