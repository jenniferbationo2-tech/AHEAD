"""
Petit simulateur du backend de Luc, pour nos tests et la démonstration : C2 -> C3.
Le vrai backend garde la main sur ce contrat ; ceci n'est pas à déployer.
"""
import uuid
from datetime import datetime, timezone

from ahead.contrats import EventCandidate, Evenement, RawAnnouncement
from ahead.qualification.verification import champs_manquants
from ahead.referentiels import CONTINENT_DU_PAYS

RECOMMANDES = ["end_date", "timezone", "registration_deadline", "venue_name", "organizers", "access_type", "is_free", "registration_url"]
_COPIES = [n for n in ("title acronym edition_year event_format start_date end_date date_precision timezone venue_name city country_code "
                       "keywords audience languages access_type is_free price_min price_max currency official_url registration_url "
                       "cfp_deadline registration_deadline early_bird_deadline").split()]


class NonPubliable(ValueError):
    pass


def publier(fiche: EventCandidate, raw: RawAnnouncement, validateur: str | None = None,
            maintenant: datetime | None = None) -> Evenement:
    """Aplatit la fiche. Sans validateur, seule une fiche auto_publish passe, et elle reste « non vérifiée »."""
    if fiche.routing == "rejected":
        raise NonPubliable("fiche rejetée")
    if fiche.routing == "needs_review" and not validateur:
        raise NonPubliable("fiche à relire : il faut un validateur")
    if manquants := champs_manquants(fiche.fields):
        raise NonPubliable("champs obligatoires manquants : " + ", ".join(manquants))
    maintenant = maintenant or datetime.now(timezone.utc).replace(microsecond=0)
    v = {n: getattr(fiche.fields, n).value for n in _COPIES}
    listes = {n: v.pop(n) or [] for n in ("keywords", "audience", "languages")}
    en_ligne = v["event_format"] == "online"
    return Evenement(
        **v, **listes, event_id=uuid.uuid5(fiche.candidate_id, "event"),
        event_type=fiche.classification.event_type.value, themes=[t.code for t in fiche.classification.themes],
        continent="online" if en_ligne else CONTINENT_DU_PAYS.get(v["country_code"] or ""),
        organizers=fiche.fields.organizers.value or [], short_description=fiche.generated.short_description,
        why_important=fiche.generated.why_important,
        speakers=[s.model_dump() for s in fiche.fields.speakers.value or []], series_id=fiche.dedup.series_id,
        event_status=fiche.fields.event_status.value or "scheduled",
        verification_status="verified" if validateur else "unverified", validated_by=validateur,
        validated_at=maintenant if validateur else None,
        sources=[{"source_id": raw.source_id, "url": str(raw.source_url), "observed_at": raw.collected_at,
                  "kind": "community_agenda" if raw.access_method == "json_file" else "official_site"}],
        missing_fields=[n for n in RECOMMANDES if getattr(fiche.fields, n).value in (None, [])],
        created_at=maintenant, updated_at=maintenant, last_checked_at=raw.collected_at)
