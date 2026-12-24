"""
L'enchaînement complet : annonce brute C1 -> fiche candidate C2.

    chaine = Chaine(embedder=..., llm=..., catalogue=[...])
    fiche = chaine.qualifier(raw)

Une annonce hors sujet ou incomplète ne fait jamais tomber la chaîne : elle est rejetée ou envoyée en relecture.
"""
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Callable

from ahead.contrats import EventCandidate, Evenement, Fields, Generated, RawAnnouncement
from ahead.embeddings import Embedder, embedder_par_defaut
from ahead.enums import EVENT_TYPES
from ahead.llm import LLM, llm_par_defaut
from ahead.qualification.classification import classer
from ahead.qualification.doublons import dedoublonner
from ahead.qualification.extraction import extraire
from ahead.qualification.routage import router
from ahead.qualification.source import SourceAnnonce
from ahead.qualification.tri import trier
from ahead.qualification.verification import Joindre, joindre_http, verifier
from ahead.texte import periode_en_lettres

VERSION_CHAINE = "ai-pipeline@1.0.0"


def _maintenant() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def resume(champs: Fields, type_: str) -> str | None:
    """Une phrase assemblée à partir des seuls champs prouvés (pas de LLM, donc rien d'inventé)."""
    if not (champs.title.value and champs.start_date.value):
        return None
    ou = {"online": " en ligne"}.get(champs.event_format.value, f" à {champs.city.value}" if champs.city.value else "")
    quand = periode_en_lettres(champs.start_date.value, champs.end_date.value, champs.date_precision.value or "day")
    return f"{EVENT_TYPES[type_].split(' (')[0]}{ou}, {quand}."[:300]


@dataclass
class Chaine:
    embedder: Embedder
    llm: LLM | None = None
    catalogue: list[Evenement] = field(default_factory=list)   # événements déjà publiés, pour les doublons
    joindre: Joindre | None = None                             # None = lien non testé, donc jamais auto_publish
    # Désactivé par défaut : l'Annexe B §4.2 demande de tout faire relire tant que les seuils C7 ne sont pas atteints.
    auto_publication: bool = False
    aujourd_hui: Callable[[], date] = date.today
    maintenant: Callable[[], datetime] = _maintenant

    def qualifier(self, raw: RawAnnouncement) -> EventCandidate:
        source = SourceAnnonce(raw)
        triage = trier(source, self.llm)
        entete = dict(candidate_id=uuid.uuid5(raw.raw_id, VERSION_CHAINE), raw_ids=[raw.raw_id],
                      pipeline_version=VERSION_CHAINE, processed_at=self.maintenant(), triage=triage)
        if triage.is_event == "no":
            return EventCandidate(**entete, routing="rejected")

        champs, journal = extraire(source, self.llm)
        checks, drapeaux = verifier(champs, source, self.aujourd_hui(), journal, self.joindre)
        # Le <title> de la page complète le nom (« SunSecCon | The security conference »).
        titre = " — ".join(dict.fromkeys(x for x in (champs.title.value, source.titre) if x))
        classification = classer(titre, source.corps, self.embedder)
        dedup = dedoublonner(champs, self.catalogue, self.embedder)
        decision, drapeaux = router(triage, champs, checks, classification, dedup, drapeaux, self.auto_publication)
        texte = resume(champs, classification.event_type.value)
        return EventCandidate(
            **entete, fields=champs, checks=checks, classification=classification, dedup=dedup,
            flags=sorted(drapeaux), routing=decision,
            generated=Generated(short_description=texte, evidence_raw_ids=[raw.raw_id] if texte else []))


def qualifier(raw: RawAnnouncement, chaine: Chaine | None = None) -> EventCandidate:
    """Raccourci avec les réglages par défaut (.env). Pour plusieurs annonces, créer une Chaine et la réutiliser."""
    chaine = chaine or Chaine(embedder=embedder_par_defaut(), llm=llm_par_defaut(), joindre=joindre_http)
    return chaine.qualifier(raw)
