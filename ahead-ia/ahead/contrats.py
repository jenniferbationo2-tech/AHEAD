"""
Contrats de données du pôle IA (Annexe B du cahier des charges).

- C1 `RawAnnouncement` : l'annonce brute que nous recevons d'Élie (entrée de la chaîne).
- C2 `EventCandidate`  : la fiche candidate que nous livrons à Luc (sortie de la chaîne).
- C3 `Evenement`       : l'événement publié par Luc (entrée du RAG et de la recommandation).
- C4 `RagDocument`     : le document indexé, et les requêtes du service (/v1/embed, /search, /ask).
- C6 `DemandeRecommandation` / `ReponseRecommandation` : profil -> recommandations expliquées.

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
                         EventStatus, EventType, OrgType, PublicationStatus, Theme,
                         VerificationStatus)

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
# C1  : l'annonce brute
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
    event_status: Champ[EventStatus] = Champ()             # O (défaut publié)
    official_url: Champ[str] = Champ()                     # O
    languages: Champ[list[CodeLangue]] = Champ()           # F
    # Dates
    start_date: Champ[date] = Champ()                      # O
    end_date: Champ[date] = Champ()                        # R
    date_precision: Champ[DatePrecision] = Champ()         # O
    date_text_raw: Champ[str] = Champ()                    # F
    start_time: Champ[Heure] = Champ()                     # F
    end_time: Champ[Heure] = Champ()                       # F
    timezone: Champ[str] = Champ()                         # R (nom )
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
# C3 — l'événement publié (Annexe B §5). Le contrat appartient à Luc : nous le
# LISONS (recommandation, RAG). Les champs facultatifs suivent l'exemple §5.1.
# ════════════════════════════════════════════════════════════════════

class Source(Strict):
    source_id: str
    url: str
    observed_at: datetime
    kind: str


class IntervenantPublie(Strict):
    """Intervenant tel que publié. Sans source_url, il n'entre jamais dans le RAG (RGPD)."""
    name: str
    title: str | None = None
    organization: str | None = None
    source_url: str | None = None


class Evenement(Strict):
    schema_version: str = SCHEMA_VERSION
    event_id: UUID
    title: str
    acronym: str | None = None
    edition_year: int | None = None
    series_id: UUID | None = None
    event_type: EventType
    event_format: EventFormat
    short_description: str | None = None
    why_important: str | None = None
    start_date: date
    end_date: date | None = None
    date_precision: DatePrecision = "day"
    timezone: str | None = None
    venue_name: str | None = None
    city: str | None = None
    country_code: CodePays | None = None
    continent: Continent | None = None
    organizers: list[Organizer] = []
    themes: list[Theme] = Field(min_length=1, max_length=3)
    keywords: list[str] = []
    audience: list[Audience] = []
    speakers: list[IntervenantPublie] = []
    languages: list[CodeLangue] = []
    access_type: AccessType | None = None
    is_free: bool | None = None
    price_min: float | None = None
    price_max: float | None = None
    currency: CodeDevise | None = None
    official_url: str
    registration_url: str | None = None
    cfp_deadline: date | None = None
    registration_deadline: date | None = None
    early_bird_deadline: date | None = None
    event_status: EventStatus = "scheduled"
    verification_status: VerificationStatus = "unverified"
    publication_status: PublicationStatus = "published"
    sources: list[Source] = Field(min_length=1)
    missing_fields: list[str] = []
    validated_by: str | None = None
    validated_at: datetime | None = None
    last_checked_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Changement(Strict):
    field: str
    before: Any = None
    after: Any = None
    reason: str | None = None


class DecisionValidation(Strict):
    """Décision humaine enregistrée par Luc (Annexe B §5.2). Elle enrichit le jeu de référence."""
    decision_id: str
    candidate_id: str
    action: Literal["validate", "correct", "merge", "reject"]
    changes: list[Changement] = []
    author: str = Field(min_length=1)
    decided_at: datetime
    resulting_event_id: UUID | None = None
    merged_into_event_id: UUID | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def details_obligatoires(self):
        if self.action == "reject" and not self.reason:
            raise ValueError("un rejet doit donner sa raison")
        if self.action == "merge" and not self.merged_into_event_id:
            raise ValueError("une fusion doit donner merged_into_event_id")
        return self


# ════════════════════════════════════════════════════════════════════
# C4 — le document RAG (Annexe A §7.6) et les routes du service (Annexe A §8)
# ════════════════════════════════════════════════════════════════════

class RagMetadata(Strict):
    title: str
    start_date: date
    end_date: date | None = None
    date_precision: DatePrecision
    city: str | None = None
    country_code: CodePays | None = None
    continent: Continent | None = None
    event_type: EventType
    event_format: EventFormat
    themes: list[Theme]
    verification_status: VerificationStatus
    event_status: EventStatus
    is_free: bool | None = None
    access_type: AccessType | None = None
    languages: list[CodeLangue] = []
    official_url: str
    source_urls: list[str] = []
    observed_at: datetime | None = None
    updated_at: datetime | None = None


class RagDocument(Strict):
    schema_version: str = SCHEMA_VERSION
    chunk_id: str
    event_id: UUID
    chunk_type: Literal["card", "agenda", "speakers"] = "card"
    text: str
    text_hash: str
    metadata: RagMetadata
    embedding_model: str | None = None
    embedding_dim: int | None = None
    embedding: list[float] | None = None
    indexed_at: datetime | None = None


class DemandeEmbed(Strict):
    texts: list[Annotated[str, Field(min_length=1, max_length=20000)]] = Field(min_length=1, max_length=256)
    kind: Literal["query", "passage"] = "passage"


class ReponseEmbed(Strict):
    model: str
    dim: int
    vectors: list[list[float]]


class DemandeIndex(Strict):
    """Soit un lot d'événements C3, soit une date : le service va alors les chercher chez Luc."""
    events: list[Evenement] | None = None
    updated_since: datetime | None = None

    @model_validator(mode="after")
    def exactement_un(self):
        if (self.events is None) == (self.updated_since is None):
            raise ValueError("fournir events OU updated_since (exactement un des deux)")
        return self


class ReponseIndex(Strict):
    received: int
    indexed: int
    unchanged: int
    deleted: int
    rejected: list[dict[str, str]] = Field([], description="Événements refusés : {event_id, reason}")
    chunks_total: int


class Filtres(Strict):
    date_from: date | None = None
    date_to: date | None = None
    continent: list[Continent] = []
    country_code: list[CodePays] = []
    city: list[str] = []
    themes: list[Theme] = []
    event_type: list[EventType] = []
    event_format: list[EventFormat] = []
    is_free: bool | None = None
    verification_status: list[VerificationStatus] = []


class DemandeRecherche(Strict):
    query: str = Field(min_length=1, max_length=500)
    filters: Filtres = Filtres()
    top_k: int = Field(10, ge=1, le=50)


class Citation(Strict):
    event_id: UUID
    title: str
    official_url: str
    verification_status: VerificationStatus
    source_urls: list[str] = []
    observed_at: datetime | None = None
    fields: list[str] = Field([], description="Champs C3 utilisés dans la réponse")


class ResultatRecherche(Strict):
    event_id: UUID
    score: float = Field(description="Tri interne uniquement : ne jamais afficher")
    chunk_type: str
    title: str
    start_date: date
    verification_status: VerificationStatus
    passage: str
    citation: Citation


class ReponseRecherche(Strict):
    results: list[ResultatRecherche]
    applied_filters: dict[str, Any]
    model: str


class ContexteUtilisateur(Strict):
    themes: list[Theme] = []
    country_code: CodePays | None = None


class DemandeQuestion(Strict):
    question: str = Field(min_length=1, max_length=500)
    user_context: ContexteUtilisateur | None = None
    language: Literal["fr", "en"] = "fr"


class ReponseQuestion(Strict):
    answer: str
    citations: list[Citation] = []
    unverified_cited: list[UUID] = []
    found: bool
    mode: Literal["llm", "extractive", "refusal"]
    warnings: list[str] = []
    model: dict[str, str | None]
    latency_ms: int


# ════════════════════════════════════════════════════════════════════
# C6 — Profil -> recommandations (Annexe B §8)
# ════════════════════════════════════════════════════════════════════

class Lieux(Strict):
    continents: list[Continent] = []
    countries: list[CodePays] = []
    cities: list[str] = []


class ProfilC6(Strict):
    themes: list[Theme] = []
    locations: Lieux = Lieux()
    event_types: list[EventType] = []
    formats: list[EventFormat] = []


class DemandeRecommandation(Strict):
    schema_version: str = SCHEMA_VERSION
    profile: ProfilC6 = ProfilC6()
    exclude_event_ids: list[UUID] = []
    date_from: date | None = None
    limit: int = Field(10, ge=1, le=50)
    language: Literal["fr"] = "fr"
    events: list[Evenement] | None = Field(
        None, description="Facultatif : sinon, les événements déjà synchronisés (C4) sont utilisés")


class RaisonC6(Strict):
    code: Literal["theme_match", "location_match", "type_match", "format_match", "deadline_soon",
                  "date_soon", "online_access", "upcoming"]
    label: str = Field(min_length=1)


class ActionC6(Strict):
    """Quoi faire maintenant. deadline est toujours une date présente dans la fiche."""
    code: Literal["register", "submit_talk", "prepare"]
    label: str = Field(min_length=1)
    deadline: date | None = None


class RecommandationC6(Strict):
    event_id: UUID
    rank: int = Field(ge=1)
    reasons: list[RaisonC6] = Field(min_length=1)
    actions: list[ActionC6] = Field(min_length=1)


class ReponseRecommandation(Strict):
    schema_version: str = SCHEMA_VERSION
    model_version: str
    items: list[RecommandationC6]
    relaxed_constraints: list[Literal["location", "format", "type", "themes"]] = []
