"""
Contrats de données du pôle IA (Annexe B du cahier des charges).

- C1 `RawAnnouncement` : l'annonce brute que nous recevons d'Élie (entrée de la chaîne).
- C2 `EventCandidate`  : la fiche candidate que nous livrons à Luc (sortie de la chaîne).

Ces classes sont la source unique. Les schémas JSON partagés avec les autres pôles
(contracts/*.schema.json) en sont générés par :
    .venv\\Scripts\\python.exe -m outils.exporter_contrats

Règle d'or du C2 : chaque champ extrait est {value, evidence, confidence, method}.
Pas de preuve -> value = null. Le code refuse une valeur sans preuve.
"""
from datetime import date, datetime
from typing import Annotated, Any, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from ahead.enums import (AccessMethod, AccessType, Audience, Continent, DatePrecision, EventFormat,
                         EventStatus, EventType, OrgType, Theme, VerificationStatus)

SCHEMA_VERSION = "1.0.0"

Confiance = Annotated[float, Field(ge=0, le=1)]
CodePays = Annotated[str, Field(pattern=r"^[A-Z]{2}$", description="ISO 3166-1 alpha-2")]
CodeDevise = Annotated[str, Field(pattern=r"^[A-Z]{3}$", description="ISO 4217")]
CodeLangue = Annotated[str, Field(pattern=r"^[a-z]{2}$", description="ISO 639-1")]
Heure = Annotated[str, Field(pattern=r"^\d{2}:\d{2}$", description="Heure locale HH:MM")]


class Strict(BaseModel):
    # extra="forbid" : un champ inconnu (faute de frappe, champ inventé) est refusé.
    model_config = ConfigDict(extra="forbid")


# ════════════════════════════════════════════════════════════════════
# C1 — Élie -> IA : l'annonce brute
# ════════════════════════════════════════════════════════════════════

class Attachment(Strict):
    url: str
    type: str
    ref: str | None = None


class RawAnnouncement(Strict):
    """Annonce telle que collectée, jamais modifiée (Annexe B §3)."""
    schema_version: str = SCHEMA_VERSION
    raw_id: UUID
    source_id: str
    source_url: HttpUrl
    canonical_url: HttpUrl | None = None
    access_method: AccessMethod
    collected_at: datetime
    http_status: int | None = None
    language: CodeLangue | None = None
    raw_title: str | None = None
    raw_text: str | None = None
    structured_data: dict[str, Any] | None = Field(
        None, description="JSON-LD schema.org/Event, item d'API ou RSS/ICS, tel quel")
    raw_html_ref: str | None = None
    attachments: list[Attachment] = []
    content_hash: str
    previous_raw_id: UUID | None = None
    collector_version: str
    robots_allowed: bool

    @model_validator(mode="after")
    def au_moins_un_contenu(self):
        if not self.raw_text and not self.structured_data:
            raise ValueError("il faut raw_text ou structured_data (au moins un des deux)")
        return self


# ════════════════════════════════════════════════════════════════════
# C2 — IA (Jennifer) -> Backend (Luc) : la fiche candidate
# ════════════════════════════════════════════════════════════════════

T = TypeVar("T")


class Champ(Strict, Generic[T]):
    """Un champ extrait, toujours accompagné de sa preuve."""
    value: T | None = None
    evidence: str | None = Field(None, description="Extrait exact de la source qui prouve la valeur")
    confidence: Confiance = 0.0
    method: Literal["structured_data", "rule", "llm", "human"] | None = None

    @model_validator(mode="after")
    def pas_de_valeur_sans_preuve(self):
        if self.value is not None and self.value != [] and not self.evidence:
            raise ValueError("valeur sans preuve : evidence est obligatoire quand value est remplie")
        if self.value is not None and self.method is None:
            raise ValueError("method est obligatoire quand value est remplie")
        return self


class Organizer(Strict):
    name: str
    org_type: OrgType | None = None
    country_code: CodePays | None = None
    url: str | None = None


class Speaker(Strict):
    name: str
    title: str | None = None
    organization: str | None = None
    source_url: str = Field(description="Page qui annonce l'intervenant (RGPD : obligatoire)")


class Fields(Strict):
    """Champs extraits (noms et niveaux : Annexe A §3).
    O = obligatoire pour publier, R = recommandé, F = facultatif."""
    # Identité
    title: Champ[str] = Champ()                            # O
    title_original: Champ[str] = Champ()                   # F
    acronym: Champ[str] = Champ()                          # F
    edition_year: Champ[int] = Champ()                     # R
    edition_number: Champ[int] = Champ()                   # F
    event_format: Champ[EventFormat] = Champ()             # O
    event_status: Champ[EventStatus] = Champ()             # O (défaut publié : scheduled)
    official_url: Champ[str] = Champ()                     # O
    languages: Champ[list[CodeLangue]] = Champ()           # F
    # Dates
    start_date: Champ[date] = Champ()                      # O
    end_date: Champ[date] = Champ()                        # R
    date_precision: Champ[DatePrecision] = Champ()         # O
    date_text_raw: Champ[str] = Champ()                    # F
    start_time: Champ[Heure] = Champ()                     # F
    end_time: Champ[Heure] = Champ()                       # F
    timezone: Champ[str] = Champ()                         # R (nom IANA)
    registration_deadline: Champ[date] = Champ()           # R
    early_bird_deadline: Champ[date] = Champ()             # F
    cfp_deadline: Champ[date] = Champ()                    # F
    # Lieu
    venue_name: Champ[str] = Champ()                       # R
    address: Champ[str] = Champ()                          # F
    city: Champ[str] = Champ()                             # O sauf en ligne
    region: Champ[str] = Champ()                           # F
    country_code: Champ[CodePays] = Champ()                # O sauf en ligne
    online_url: Champ[str] = Champ()                       # F
    # Écosystème et contenu
    organizers: Champ[list[Organizer]] = Champ()           # R
    keywords: Champ[list[str]] = Champ()                   # F
    audience: Champ[list[Audience]] = Champ()              # F
    speakers: Champ[list[Speaker]] = Champ()               # F
    expected_attendance: Champ[int] = Champ()              # F
    # Accès et prix
    access_type: Champ[AccessType] = Champ()               # R
    is_free: Champ[bool] = Champ()                         # R
    price_min: Champ[float] = Champ()                      # F
    price_max: Champ[float] = Champ()                      # F
    currency: Champ[CodeDevise] = Champ()                  # F (obligatoire si prix)
    registration_url: Champ[str] = Champ()                 # R


class Triage(Strict):
    is_event: Literal["yes", "no", "uncertain"]
    in_scope: bool
    reason: str = Field(min_length=1)


class Check(Strict):
    rule: str
    status: Literal["pass", "fail", "warn"]
    detail: str | None = None


class ValeurClassee(Strict):
    value: EventType
    confidence: Confiance


class ThemeClasse(Strict):
    code: Theme
    confidence: Confiance


class Classification(Strict):
    event_type: ValeurClassee
    themes: list[ThemeClasse] = Field(min_length=1, max_length=3)


class DedupMatch(Strict):
    event_id: UUID
    similarity: Confiance
    method: Literal["rule", "embedding", "human"]


class Dedup(Strict):
    status: Literal["new", "duplicate", "possible_duplicate"] = "new"
    matches: list[DedupMatch] = []
    series_id: UUID | None = None


Flag = Literal["low_confidence", "missing_required", "conflict", "possible_duplicate",
               "out_of_scope_uncertain", "date_in_past", "url_unreachable"]


class Generated(Strict):
    """Textes reformulés uniquement à partir des sources."""
    short_description: str | None = Field(None, max_length=300)
    why_important: str | None = None
    evidence_raw_ids: list[UUID] = []


class EventCandidate(Strict):
    """Fiche candidate (Annexe B §4)."""
    schema_version: str = SCHEMA_VERSION
    candidate_id: UUID
    raw_ids: list[UUID] = Field(min_length=1)
    pipeline_version: str
    processed_at: datetime
    triage: Triage
    fields: Fields = Fields()
    checks: list[Check] = []
    classification: Classification | None = None
    dedup: Dedup = Dedup()
    flags: list[Flag] = []
    generated: Generated = Generated()
    routing: Literal["auto_publish", "needs_review", "rejected"]

    @model_validator(mode="after")
    def coherence(self):
        if self.triage.is_event == "no" and self.routing != "rejected":
            raise ValueError("une annonce triée « pas un événement » doit être rejected")
        if self.routing != "rejected" and self.classification is None:
            raise ValueError("une fiche non rejetée doit avoir une classification")
        if self.routing == "auto_publish":
            if self.flags:
                raise ValueError("auto_publish impossible avec des drapeaux")
            if any(c.status == "fail" for c in self.checks):
                raise ValueError("auto_publish impossible avec une vérification en échec")
            if self.dedup.status == "possible_duplicate":
                raise ValueError("auto_publish impossible avec un doublon incertain")
        return self


# Champs obligatoires pour publier (Annexe A §4.2). Utilisé par la vérification et le routage.
CHAMPS_OBLIGATOIRES = ["title", "event_format", "start_date", "date_precision",
                       "official_url", "city", "country_code"]
CHAMPS_LIEU = ["city", "country_code"]  # non obligatoires si event_format = online


# ════════════════════════════════════════════════════════════════════
# C3 (sous-ensemble) — l'événement publié, tel que le lit la recommandation
# Le contrat complet appartient à Luc (Annexe B §5). On ne garde ici que les
# champs dont le moteur de pertinence a besoin.
# ════════════════════════════════════════════════════════════════════

class Source(Strict):
    source_id: str
    url: str
    observed_at: datetime
    kind: str


class Evenement(Strict):
    schema_version: str = SCHEMA_VERSION
    event_id: UUID
    title: str
    event_type: EventType
    event_format: EventFormat
    start_date: date
    end_date: date | None = None
    date_precision: DatePrecision = "day"
    city: str | None = None
    country_code: CodePays | None = None
    continent: Continent | None = None
    themes: list[Theme] = Field(min_length=1, max_length=3)
    languages: list[CodeLangue] = []
    official_url: str
    cfp_deadline: date | None = None
    registration_deadline: date | None = None
    event_status: EventStatus = "scheduled"
    verification_status: VerificationStatus = "unverified"
    sources: list[Source] = Field(min_length=1)
