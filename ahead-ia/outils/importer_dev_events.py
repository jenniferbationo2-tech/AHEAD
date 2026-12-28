# -*- coding: utf-8 -*-
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

"""
Importe les conferences tech depuis developers.events au format C3 simplifie.

developers.events (https://developers.events) est un agenda communautaire de conferences
tech pour developpeurs : IA, securite, cloud, robotique, fintech, etc.
L'ensemble des evenements est disponible en un seul fichier JSON public.

Usage (depuis ahead-ia) :
    .venv\\Scripts\\python.exe -m outils.importer_dev_events

Sortie : donnees/evenements/dev_events.jsonl (un evenement par ligne)
"""

import re
import uuid
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

import requests

from ahead.contrats import Evenement, Source

# -- Sortie --
SORTIE = Path(__file__).resolve().parent.parent / "donnees" / "evenements" / "dev_events.jsonl"

URL_SOURCE = "https://developers.events/all-events.json"
HEADERS = {"User-Agent": "AHEAD-IA/1.0 (projet academique)"}
TIMEOUT = 30

# Theme detecte dans le titre ou les tags de l'evenement
THEME_PAR_MOT = [
    (r"\b(AI|LLM|GenAI|Artificial Intelligence|Machine Learning|NLP|Deep Learning)\b", "ai_ml"),
    (r"\b(Robotics?)\b",                                                                 "robotics"),
    (r"\b(Cyber\w*|Security|InfoSec|AppSec)\b",                                          "cybersecurity"),
    (r"\b(Quantum)\b",                                                                    "quantum"),
    (r"\b(Cloud|Kubernetes|DevOps|Platform)\b",                                           "cloud_infra"),
    (r"\b(Data|Analytics|Big Data|DataOps)\b",                                            "data"),
    (r"\b(Fintech|Blockchain|Crypto|DeFi|Web3)\b",                                       "fintech_blockchain"),
    (r"\b(Startup|Founder|Entrepreneur\w*|Pitch)\b",                                     "startups"),
    (r"\b(Venture Capital|VC|Investor|Demo Day)\b",                                      "venture_capital"),
    (r"\b(Semiconductor|Chip|VLSI)\b",                                                    "semiconductors"),
    (r"\b(Telecom\w*|5G|6G|Network)\b",                                                   "telecom"),
    (r"\b(IoT|Internet of Things|Industry 4\.0)\b",                                       "industry_40"),
    (r"\b(Health\w*|Medical|Biotech|Bioinformatics)\b",                                   "health_biotech"),
    (r"\b(Edtech|Education|E-learning)\b",                                                "edtech"),
    (r"\b(Space|Aerospace|Satellite)\b",                                                  "space"),
    (r"\b(Energy|Climate|GreenTech|Cleantech|Sustainability)\b",                          "energy_climate"),
    (r"\b(Mobility|Autonomous|Self-Driving)\b",                                           "mobility"),
    (r"\b(Defense|Military|Geopolit\w*)\b",                                               "defense_geopolitics"),
    (r"\b(Agri\w*|Precision Farming)\b",                                                  "agritech"),
    (r"\b(Digital Policy|Governance|Regulation)\b",                                       "digital_policy"),
]

# Tags developers.events -> theme AHEAD
THEME_PAR_TAG = {
    "ai": "ai_ml", "ml": "ai_ml", "llm": "ai_ml", "nlp": "ai_ml",
    "security": "cybersecurity", "cybersecurity": "cybersecurity", "appsec": "cybersecurity",
    "cloud": "cloud_infra", "kubernetes": "cloud_infra", "devops": "cloud_infra",
    "data": "data", "analytics": "data", "bigdata": "data",
    "quantum": "quantum",
    "robotics": "robotics",
    "iot": "industry_40",
    "blockchain": "fintech_blockchain", "crypto": "fintech_blockchain", "web3": "fintech_blockchain",
    "fintech": "fintech_blockchain",
    "startup": "startups", "entrepreneurship": "startups",
    "telecom": "telecom", "5g": "telecom",
    "health": "health_biotech", "biotech": "health_biotech",
    "education": "edtech", "edtech": "edtech",
    "space": "space",
    "energy": "energy_climate", "climate": "energy_climate", "cleantech": "energy_climate",
    "mobility": "mobility", "automotive": "mobility",
}

PAYS = {
    # Europe
    "France": ("FR", "europe"), "Germany": ("DE", "europe"), "United Kingdom": ("GB", "europe"),
    "UK": ("GB", "europe"), "Spain": ("ES", "europe"), "Italy": ("IT", "europe"),
    "Netherlands": ("NL", "europe"), "Switzerland": ("CH", "europe"), "Sweden": ("SE", "europe"),
    "Norway": ("NO", "europe"), "Finland": ("FI", "europe"), "Denmark": ("DK", "europe"),
    "Poland": ("PL", "europe"), "Portugal": ("PT", "europe"), "Austria": ("AT", "europe"),
    "Belgium": ("BE", "europe"), "Czech Republic": ("CZ", "europe"), "Hungary": ("HU", "europe"),
    "Romania": ("RO", "europe"), "Greece": ("GR", "europe"), "Ireland": ("IE", "europe"),
    # Amerique du Nord
    "USA": ("US", "north_america"), "United States": ("US", "north_america"),
    "Canada": ("CA", "north_america"), "Mexico": ("MX", "north_america"),
    # Amerique du Sud
    "Brazil": ("BR", "south_america"), "Argentina": ("AR", "south_america"),
    # Asie
    "China": ("CN", "asia"), "Japan": ("JP", "asia"), "India": ("IN", "asia"),
    "South Korea": ("KR", "asia"), "Singapore": ("SG", "asia"), "Taiwan": ("TW", "asia"),
    "Hong Kong": ("HK", "asia"), "Thailand": ("TH", "asia"),
    "Nepal": ("NP", "asia"), "Bangladesh": ("BD", "asia"), "Pakistan": ("PK", "asia"),
    "Vietnam": ("VN", "asia"), "Indonesia": ("ID", "asia"), "Malaysia": ("MY", "asia"),
    "Philippines": ("PH", "asia"),
    # Moyen-Orient
    "United Arab Emirates": ("AE", "middle_east"), "UAE": ("AE", "middle_east"),
    "Israel": ("IL", "middle_east"),
    # Afrique
    "Nigeria": ("NG", "africa"), "Kenya": ("KE", "africa"), "South Africa": ("ZA", "africa"),
    "Egypt": ("EG", "africa"), "Morocco": ("MA", "africa"),
    # Oceanie
    "Australia": ("AU", "oceania"), "New Zealand": ("NZ", "oceania"),
}


def _themes(titre: str, tags: list) -> list[str]:
    trouves = []
    # D'abord les tags (peuvent etre des strings ou des dicts)
    for tag in tags:
        if isinstance(tag, dict):
            tag = tag.get("name") or tag.get("label") or tag.get("value") or ""
        if not isinstance(tag, str):
            continue
        t = THEME_PAR_TAG.get(tag.lower().strip())
        if t and t not in trouves:
            trouves.append(t)
    # Puis le titre
    for motif, theme in THEME_PAR_MOT:
        if re.search(motif, titre, re.I) and theme not in trouves:
            trouves.append(theme)
    return trouves[:3]


def _parse_date(val) -> date | None:
    """Accepte un timestamp en millisecondes (int) ou une chaine ISO."""
    if val is None:
        return None
    if isinstance(val, (int, float)):
        # Timestamp en millisecondes
        try:
            return datetime.fromtimestamp(val / 1000, tz=timezone.utc).date()
        except (OSError, ValueError, OverflowError):
            return None
    if isinstance(val, str):
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
            try:
                return datetime.strptime(val[:19], fmt).date()
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(val.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    return None


def convertir(evt: dict, aujourd_hui: date, observe_le: datetime) -> Evenement | None:
    titre = (evt.get("name") or evt.get("title") or "").strip()
    if not titre:
        return None

    # Dates : champ "date" est une liste [debut_ms, fin_ms]
    date_field = evt.get("date")
    if isinstance(date_field, list) and len(date_field) >= 1:
        debut = _parse_date(date_field[0])
        fin   = _parse_date(date_field[1]) if len(date_field) > 1 else None
    else:
        debut = _parse_date(date_field or evt.get("startDate") or evt.get("start_date"))
        fin   = _parse_date(evt.get("endDate") or evt.get("end_date"))

    if not debut or debut < aujourd_hui:
        return None

    # URL officielle : champ "hyperlink"
    url_officielle = (evt.get("hyperlink") or evt.get("url") or evt.get("website") or "").strip()
    if not url_officielle:
        return None

    # Lieu
    est_en_ligne = str(evt.get("location", "")).lower() in ("online", "virtual", "")
    ville     = evt.get("city") or None
    pays_txt  = evt.get("country") or None

    code_pays, continent = None, None
    if pays_txt and not est_en_ligne:
        for nom, (code, cont) in PAYS.items():
            if nom.lower() == pays_txt.strip().lower():
                code_pays, continent = code, cont
                break

    fmt = "online" if est_en_ligne else "in_person"
    if est_en_ligne:
        continent = "online"

    # CFP deadline
    cfp = evt.get("cfp") or {}
    cfp_deadline = None
    if isinstance(cfp, dict):
        cfp_deadline = _parse_date(cfp.get("untilDate") or cfp.get("until"))
    if cfp_deadline and cfp_deadline < aujourd_hui:
        cfp_deadline = None

    # Tags + titre + misc pour les themes
    tags = evt.get("tags") or []
    if isinstance(tags, str):
        tags = [tags]
    texte_recherche = titre + " " + (evt.get("misc") or "")
    liste_themes = _themes(texte_recherche, tags)
    if not liste_themes:
        return None  # hors perimetre AHEAD

    # Type
    if re.search(r"\bSummit\b", titre, re.I):
        event_type = "summit"
    elif re.search(r"\bForum\b", titre, re.I):
        event_type = "forum"
    elif re.search(r"\bSymposium\b|\bConference\b|\bCongress\b|\bIEEE\b|\bACM\b", titre, re.I):
        event_type = "scientific"
    else:
        event_type = "conference"

    try:
        return Evenement(
            event_id=uuid.uuid5(uuid.NAMESPACE_URL, url_officielle + str(debut)),
            title=titre,
            event_type=event_type,
            event_format=fmt,
            start_date=debut,
            end_date=fin if fin and fin != debut else None,
            city=ville,
            country_code=code_pays,
            continent=continent,
            themes=liste_themes,
            official_url=url_officielle,
            cfp_deadline=cfp_deadline,
            verification_status="unverified",
            sources=[Source(
                source_id="src_dev_events",
                url=URL_SOURCE,
                observed_at=observe_le,
                kind="community_agenda",
            )],
        )
    except Exception as exc:
        print(f"  ! Fiche ignoree ({titre[:60]}) : {exc}")
        return None


def main():
    aujourd_hui = date.today()
    observe_le  = datetime.now(timezone.utc).replace(microsecond=0)

    print("developers.events -> AHEAD (format C3)")
    print(f"Telechargement de {URL_SOURCE} ...")

    try:
        r = requests.get(URL_SOURCE, headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        donnees = r.json()
    except Exception as exc:
        print(f"Erreur : {exc}")
        return

    # Le fichier peut etre une liste directe ou un dict avec une cle "events"
    if isinstance(donnees, list):
        evenements_bruts = donnees
    else:
        evenements_bruts = donnees.get("events") or donnees.get("data") or []

    print(f"{len(evenements_bruts)} evenements bruts recus.")

    bilan = Counter()
    evenements = []
    vus = set()

    for evt in evenements_bruts:
        bilan["tentees"] += 1
        e = convertir(evt, aujourd_hui, observe_le)
        if e is None:
            bilan["ignorees"] += 1
            continue
        if e.official_url in vus:
            bilan["doublons"] += 1
            continue
        vus.add(e.official_url)
        evenements.append(e)
        bilan["gardees"] += 1

    evenements.sort(key=lambda e: e.start_date)

    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    with SORTIE.open("w", encoding="utf-8") as f:
        for e in evenements:
            f.write(e.model_dump_json() + "\n")

    print(f"\n-- Bilan --")
    for cle, n in sorted(bilan.items()):
        print(f"  {cle} : {n}")
    print(f"\nEvenements ecrits : {len(evenements)} -> {SORTIE.name}")
    print("Themes    :", Counter(t for e in evenements for t in e.themes).most_common(10))
    print("Continents:", Counter(e.continent for e in evenements if e.continent).most_common())


if __name__ == "__main__":
    main()
