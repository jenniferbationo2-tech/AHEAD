"""
Événement publié (C3) -> document RAG (C4, Annexe A §7).

Seul ce qui porte le SENS est vectorisé. Exclus : prix détaillés, identifiants internes, validateur,
coordonnées personnelles, et tout intervenant sans page source (RGPD).
"""
import hashlib
import re

from ahead.contrats import Citation, Evenement, RagDocument, RagMetadata
from ahead.enums import EVENT_FORMATS, EVENT_TYPES, THEMES
from ahead.referentiels import NOM_PAYS_FR
from ahead.texte import periode_en_lettres

LIBELLES_PUBLIC = {"investors": "investisseurs", "executives": "dirigeants", "researchers": "chercheurs",
                   "developers": "développeurs", "policy_makers": "décideurs publics", "startups": "startups",
                   "general_public": "grand public"}
LIBELLES_STATUT = {"scheduled": "prévu", "confirmed": "confirmé", "postponed": "reporté", "cancelled": "annulé",
                   "completed": "terminé"}
# Un téléphone commence par + ou 0 : « 2027-03-16 2027-03-17 » n'en est pas un.
_COORDONNEES = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|(?<![\w.:/-])(?:\+\d{1,3}|0)(?:[ .()-]{0,2}\d){8,12}(?![\w-])")


def sans_coordonnees(texte: str | None) -> str:
    """Retire e-mails et téléphones : l'index n'en contient jamais."""
    return " ".join(_COORDONNEES.sub(" ", texte or "").split())


def texte_a_vectoriser(e: Evenement) -> str:
    """Gabarit de l'Annexe A §7.5. Une ligne dont les champs sont vides est omise, jamais remplie par « null »."""
    lieu = ", ".join(x for x in (e.venue_name, e.city, NOM_PAYS_FR.get(e.country_code or "", e.country_code)) if x)
    intervenants = [s.name + (f" ({', '.join(x for x in (s.title, s.organization) if x)})" if s.title or s.organization else "")
                    for s in e.speakers if s.source_url]
    titre = e.title + (f" ({e.acronym})" if e.acronym else "")
    lignes = [
        f"passage: {titre} — {EVENT_TYPES[e.event_type].split(' (')[0].lower()}, {e.edition_year or e.start_date.year}.",
        f"Dates : {periode_en_lettres(e.start_date, e.end_date, e.date_precision)}."
        + (f" Lieu : {lieu} ({EVENT_FORMATS[e.event_format].lower()})." if lieu else f" Format : {EVENT_FORMATS[e.event_format].lower()}."),
        f"Thèmes : {', '.join(THEMES[t] for t in e.themes)}." + (f" Mots-clés : {', '.join(e.keywords)}." if e.keywords else ""),
        " ".join(x for x in (
            f"Organisé par : {', '.join(o.name for o in e.organizers)}." if e.organizers else "",
            f"Public : {', '.join(LIBELLES_PUBLIC[a] for a in e.audience)}." if e.audience else "") if x),
        f"Résumé : {sans_coordonnees(e.short_description)}" if e.short_description else "",
        f"Pourquoi c'est important : {sans_coordonnees(e.why_important)}" if e.why_important else "",
        f"Intervenants annoncés : {', '.join(intervenants)}." if intervenants else "",
        f"Statut : {LIBELLES_STATUT[e.event_status]} ; "
        + ("vérifié par l'équipe AHEAD." if e.verification_status == "verified" else "non vérifié."),
    ]
    return "\n".join(l for l in lignes if l)


def evenement_vers_rag_document(e: Evenement) -> RagDocument:
    """Un événement = un document « card » (suffisant pour le MVP). L'embedding est ajouté à l'indexation."""
    texte = texte_a_vectoriser(e)
    return RagDocument(
        chunk_id=f"{e.event_id}:card:0", event_id=e.event_id, text=texte,
        text_hash="sha256:" + hashlib.sha256(texte.encode()).hexdigest(),
        metadata=RagMetadata(
            **{n: getattr(e, n) for n in RagMetadata.model_fields if n not in ("source_urls", "observed_at")},
            source_urls=[s.url for s in e.sources], observed_at=max(s.observed_at for s in e.sources)))


def citation(doc: RagDocument, champs: list[str] = ()) -> Citation:
    m = doc.metadata
    return Citation(event_id=doc.event_id, title=m.title, official_url=m.official_url, source_urls=m.source_urls,
                    observed_at=m.observed_at, verification_status=m.verification_status, fields=list(champs))
