"""
Listes fermées partagées par tous les pôles (Annexe B §10 du cahier des charges).

Source unique : on modifie ici, puis on régénère contracts/enums.json avec
    .venv\\Scripts\\python.exe -m outils.exporter_contrats
Toute modification doit être validée par le fondateur (règle de l'Annexe B §12).
"""
from typing import Literal, get_args

# Chaque liste : code -> libellé français (le frontend affiche le libellé).

EVENT_TYPES = {
    "conference": "Conférence",
    "trade_show": "Salon",
    "summit": "Sommet",
    "forum": "Forum",
    "scientific": "Événement scientifique (congrès, colloque)",
    "other": "Autre",
}

EVENT_FORMATS = {
    "in_person": "Présentiel",
    "online": "En ligne",
    "hybrid": "Hybride",
}

THEMES = {
    "ai_ml": "Intelligence artificielle",
    "data": "Données & analytique",
    "cloud_infra": "Cloud & infrastructures",
    "cybersecurity": "Cybersécurité",
    "semiconductors": "Semi-conducteurs & matériel",
    "telecom": "Télécoms & réseaux",
    "robotics": "Robotique & automatisation",
    "quantum": "Quantique",
    "industry_40": "Industrie 4.0",
    "edtech": "Éducation & edtech",
    "space": "Spatial",
    "energy_climate": "Énergie & climat tech",
    "health_biotech": "Santé & biotech",
    "fintech_blockchain": "Fintech & blockchain",
    "mobility": "Mobilité & véhicules autonomes",
    "defense_geopolitics": "Défense & géopolitique tech",
    "digital_policy": "Régulation & gouvernance numérique",
    "venture_capital": "Investissement & capital-risque",
    "startups": "Startups & entrepreneuriat",
    "agritech": "Agritech",
    "dev_software": "Développement logiciel",
}

EVENT_STATUS = ["scheduled", "confirmed", "postponed", "cancelled", "completed"]
VERIFICATION_STATUS = ["verified", "unverified", "needs_review", "rejected"]
PUBLICATION_STATUS = ["draft", "published", "archived"]
DATE_PRECISION = ["day", "month", "quarter", "year", "unknown"]
ACCESS_TYPE = ["open", "registration", "paid", "invitation_only", "members_only"]
AUDIENCE = ["investors", "executives", "researchers", "developers",
            "policy_makers", "startups", "general_public"]
ORG_TYPE = ["company", "institution", "government", "university",
            "ngo", "association", "media", "other"]
SOURCE_KIND = ["official_site", "organizer_press_release", "institution",
               "ticketing", "aggregator", "media", "community_agenda", "reference"]
CONTINENT = ["africa", "asia", "europe", "north_america", "south_america",
             "oceania", "middle_east", "online"]
ACCESS_METHOD = ["api", "json_file", "rss", "ics", "jsonld", "html", "html_js", "pdf", "manual"]

# Types Pydantic correspondants (Literal = « une valeur de cette liste, rien d'autre »).
EventType = Literal[tuple(EVENT_TYPES)]
EventFormat = Literal[tuple(EVENT_FORMATS)]
Theme = Literal[tuple(THEMES)]
EventStatus = Literal[tuple(EVENT_STATUS)]
DatePrecision = Literal[tuple(DATE_PRECISION)]
AccessType = Literal[tuple(ACCESS_TYPE)]
Audience = Literal[tuple(AUDIENCE)]
OrgType = Literal[tuple(ORG_TYPE)]
AccessMethod = Literal[tuple(ACCESS_METHOD)]
Continent = Literal[tuple(CONTINENT)]
VerificationStatus = Literal[tuple(VERIFICATION_STATUS)]
PublicationStatus = Literal[tuple(PUBLICATION_STATUS)]

CONTINENT_LIBELLES = {
    "africa": "Afrique", "asia": "Asie", "europe": "Europe",
    "north_america": "Amérique du Nord", "south_america": "Amérique du Sud",
    "oceania": "Océanie", "middle_east": "Moyen-Orient", "online": "En ligne",
}


def en_json() -> dict:
    """Contenu de contracts/enums.json."""
    return {
        "schema_version": "1.0.0",
        "event_type": EVENT_TYPES,
        "event_format": EVENT_FORMATS,
        "themes": THEMES,
        "event_status": EVENT_STATUS,
        "verification_status": VERIFICATION_STATUS,
        "publication_status": PUBLICATION_STATUS,
        "date_precision": DATE_PRECISION,
        "access_type": ACCESS_TYPE,
        "audience": AUDIENCE,
        "org_type": ORG_TYPE,
        "source_kind": SOURCE_KIND,
        "continent": CONTINENT,
        "access_method": ACCESS_METHOD,
    }


assert len(get_args(Theme)) == 21
