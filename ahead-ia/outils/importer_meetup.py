# -*- coding: utf-8 -*-
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

"""
Importe les evenements tech depuis Meetup.com au format C3 simplifie.

Meetup.com couvre : startups, VC, fintech, blockchain, IA appliquée, tech business.
Technique : la page de recherche Meetup est une app Next.js qui embarque le cache GraphQL
complet dans un tag <script id="__NEXT_DATA__">. On lit ce tag sans navigateur,
on déréférence les pointeurs Apollo (__ref) et on extrait les événements.
Pas de compte, pas de clé API, pas de Playwright.

Usage (depuis ahead-ia) :
    .venv\\Scripts\\python.exe -m outils.importer_meetup

Sortie : donnees/evenements/meetup.jsonl (un événement par ligne)
         + un bilan affiché dans le terminal.

Règles :
- Polies : pause de 1 s entre chaque requête, User-Agent déclaré.
- On ne garde que les événements à venir alignés sur nos 20 thèmes.
- Doublon = même event_id Meetup → une seule fiche gardée.
"""

import json
import re
import time
import uuid
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from ahead.contrats import Evenement, Source

# ── Sortie ──────────────────────────────────────────────────────────
SORTIE = Path(__file__).resolve().parent.parent / "donnees" / "evenements" / "meetup.jsonl"

# ── Paramètres HTTP ─────────────────────────────────────────────────
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
TIMEOUT = 20
PAUSE   = 1.2
BASE    = "https://www.meetup.com"

# ── Mots-clés → thème AHEAD ─────────────────────────────────────────
# Priorité 1 : investissement / VC / startups
# Priorité 2 : thèmes tech généraux
# Chaque entrée : (mot-clé Meetup, thème AHEAD principal)
REQUETES = [
    # Priorité 1 — Investissement / VC / Startups
    ("venture capital",          "venture_capital"),
    ("startup pitch",            "startups"),
    ("demo day",                 "startups"),
    ("angel investor",           "venture_capital"),
    ("fintech",                  "fintech_blockchain"),
    ("blockchain",               "fintech_blockchain"),
    ("crypto",                   "fintech_blockchain"),
    ("startup founders",         "startups"),
    ("entrepreneurship",         "startups"),
    # Priorité 2 — Thèmes tech
    ("artificial intelligence",  "ai_ml"),
    ("machine learning",         "ai_ml"),
    ("data science",             "data"),
    ("cybersecurity",            "cybersecurity"),
    ("cloud computing",          "cloud_infra"),
    ("robotics",                 "robotics"),
    ("health tech",              "health_biotech"),
    ("edtech",                   "edtech"),
    ("climate tech",             "energy_climate"),
    ("quantum computing",        "quantum"),
    ("semiconductor",            "semiconductors"),
]

# Villes cibles (keyword Meetup, code pays, continent).
# On lance chaque mot-clé dans plusieurs villes pour la couverture mondiale.
VILLES = [
    # Amérique du Nord
    ("New York, NY",        "US", "north_america"),
    ("San Francisco, CA",   "US", "north_america"),
    ("Austin, TX",          "US", "north_america"),
    ("Toronto, ON",         "CA", "north_america"),
    # Europe
    ("London, UK",          "GB", "europe"),
    ("Berlin, Germany",     "DE", "europe"),
    ("Paris, France",       "FR", "europe"),
    ("Amsterdam, NL",       "NL", "europe"),
    # Asie
    ("Singapore",           "SG", "asia"),
    ("Bangalore, India",    "IN", "asia"),
    ("Tokyo, Japan",        "JP", "asia"),
    ("Dubai, UAE",          "AE", "middle_east"),
    # Afrique
    ("Lagos, Nigeria",      "NG", "africa"),
    ("Nairobi, Kenya",      "KE", "africa"),
    # Amérique du Sud
    ("São Paulo, Brazil",   "BR", "south_america"),
    # Océanie
    ("Sydney, Australia",   "AU", "oceania"),
]

# Thème détecté dans le titre (regex, insensible à la casse).
THEME_PAR_MOT = [
    (r"\b(AI|LLM|GenAI|Artificial Intelligence|Machine Learning)\b",  "ai_ml"),
    (r"\b(Robotics?)\b",                                               "robotics"),
    (r"\b(Cyber\w*|Security|InfoSec)\b",                               "cybersecurity"),
    (r"\b(Quantum)\b",                                                  "quantum"),
    (r"\b(Cloud|DevOps)\b",                                             "cloud_infra"),
    (r"\b(Data|Analytics)\b",                                           "data"),
    (r"\b(Fintech|Blockchain|Crypto|DeFi|Web3)\b",                     "fintech_blockchain"),
    (r"\b(Startup|Founder|Entrepreneur\w*|Pitch)\b",                   "startups"),
    (r"\b(Venture Capital|VC|Investor|Angel|Demo Day)\b",              "venture_capital"),
    (r"\b(Semiconductor|Chip)\b",                                       "semiconductors"),
    (r"\b(Health\w*|Medical|Biotech)\b",                                "health_biotech"),
    (r"\b(Edtech|Education Tech)\b",                                    "edtech"),
    (r"\b(Space|Aerospace)\b",                                          "space"),
    (r"\b(Energy|Climate|GreenTech|Cleantech)\b",                       "energy_climate"),
    (r"\b(Mobility|Autonomous)\b",                                      "mobility"),
]

PAYS_VERS_CONTINENT = {
    "US": "north_america", "CA": "north_america", "MX": "north_america",
    "GB": "europe", "DE": "europe", "FR": "europe", "NL": "europe",
    "ES": "europe", "IT": "europe", "SE": "europe", "CH": "europe",
    "PT": "europe", "BE": "europe", "PL": "europe", "NO": "europe",
    "SG": "asia", "IN": "asia", "JP": "asia", "CN": "asia",
    "KR": "asia", "TW": "asia", "TH": "asia", "PH": "asia",
    "AE": "middle_east", "SA": "middle_east", "IL": "middle_east",
    "NG": "africa", "KE": "africa", "ZA": "africa", "GH": "africa",
    "EG": "africa", "MA": "africa", "TN": "africa",
    "BR": "south_america", "AR": "south_america", "CO": "south_america",
    "AU": "oceania", "NZ": "oceania",
}


# ── Scraping ─────────────────────────────────────────────────────────

def _get_next_data(mot_cle: str, ville: str) -> dict | None:
    """
    Charge la page de recherche Meetup et extrait le cache Apollo depuis __NEXT_DATA__.
    URL : https://www.meetup.com/find/?keywords=<mot_cle>&location=<ville>&source=EVENTS
    """
    time.sleep(PAUSE)
    url = f"{BASE}/find/"
    params = {"keywords": mot_cle, "location": ville, "source": "EVENTS"}
    try:
        r = requests.get(url, headers=HEADERS, params=params, timeout=TIMEOUT)
        r.raise_for_status()
    except Exception as exc:
        print(f"  ⚠ {url} ({ville}) : {exc}")
        return None

    soup = BeautifulSoup(r.text, "html.parser")
    tag = soup.find("script", id="__NEXT_DATA__")
    if not tag or not tag.string:
        return None

    try:
        data = json.loads(tag.string)
        return data.get("props", {}).get("pageProps", {}).get("__APOLLO_STATE__")
    except json.JSONDecodeError:
        return None


def _deref(apollo: dict, valeur) -> dict:
    """Résout un pointeur Apollo (__ref) ou retourne le dict tel quel."""
    if isinstance(valeur, dict) and "__ref" in valeur:
        return apollo.get(valeur["__ref"]) or {}
    return valeur if isinstance(valeur, dict) else {}


def _extraire_evenements(apollo: dict) -> list[dict]:
    """
    Trouve la clé ROOT_QUERY qui commence par 'eventSearch' et extrait les événements.
    Retourne une liste de dicts événement déréférencés.
    """
    root = apollo.get("ROOT_QUERY", {})
    # La clé de recherche ressemble à : eventSearch:{"filter":{"city":...}}
    cle_recherche = next(
        (k for k in root if k.startswith("eventSearch")), None
    )
    if not cle_recherche:
        return []

    edges = root[cle_recherche].get("edges", [])
    resultats = []
    for edge in edges:
        node = _deref(apollo, edge.get("node", {}))
        if not node:
            continue
        # Résoudre le groupe
        groupe = _deref(apollo, node.get("group", {}))
        # Résoudre le lieu
        venue = _deref(apollo, node.get("venue", {}))
        resultats.append({"event": node, "group": groupe, "venue": venue})
    return resultats


def _parse_dt(texte: str | None) -> date | None:
    if not texte:
        return None
    try:
        return datetime.fromisoformat(texte).date()
    except ValueError:
        return None


def _themes(titre: str, theme_requete: str) -> list[str]:
    trouves = [theme_requete]
    for motif, theme in THEME_PAR_MOT:
        if re.search(motif, titre, re.I) and theme not in trouves:
            trouves.append(theme)
    return trouves[:3]


def _convertir(item: dict, theme_requete: str, code_pays_hub: str, continent_hub: str,
               aujourd_hui: date, observe_le: datetime) -> Evenement | None:
    evt   = item["event"]
    venue = item["venue"]

    titre = (evt.get("title") or evt.get("name") or "").strip()
    if not titre:
        return None

    debut = _parse_dt(evt.get("dateTime") or evt.get("date_time"))
    if not debut or debut < aujourd_hui:
        return None

    fin = _parse_dt(evt.get("endTime") or evt.get("end_time"))

    # Lieu
    est_en_ligne = evt.get("isOnline") or evt.get("eventType") == "online"
    ville     = (venue.get("city") or "").strip() or None
    code_pays = (venue.get("country") or code_pays_hub or "").strip().upper() or None
    continent = "online" if est_en_ligne else (
        PAYS_VERS_CONTINENT.get(code_pays, continent_hub) if code_pays else continent_hub
    )
    fmt = "online" if est_en_ligne else "in_person"

    # URL officielle
    event_url = evt.get("eventUrl") or evt.get("link") or ""
    if not event_url:
        return None

    # Thèmes
    liste_themes = _themes(titre, theme_requete)

    try:
        return Evenement(
            event_id=uuid.uuid5(uuid.NAMESPACE_URL, event_url + str(debut)),
            title=titre,
            event_type="conference",
            event_format=fmt,
            start_date=debut,
            end_date=fin if fin and fin != debut else None,
            city=ville,
            country_code=code_pays,
            continent=continent,
            themes=liste_themes,
            official_url=event_url,
            verification_status="unverified",
            sources=[Source(
                source_id="src_meetup",
                url=event_url,
                observed_at=observe_le,
                kind="community_agenda",
            )],
        )
    except Exception as exc:
        print(f"  ⚠ Fiche ignorée ({titre[:60]}) : {exc}")
        return None


# ── Collecte principale ───────────────────────────────────────────────

def collecter() -> list[Evenement]:
    aujourd_hui = date.today()
    observe_le  = datetime.now(timezone.utc).replace(microsecond=0)

    vus: dict[str, Evenement] = {}   # event_url → événement
    bilan = Counter()

    for mot_cle, theme in REQUETES:
        print(f"\n→ « {mot_cle} » (thème : {theme})")
        for ville_txt, code_pays, continent in VILLES:
            apollo = _get_next_data(mot_cle, ville_txt)
            if not apollo:
                continue

            items = _extraire_evenements(apollo)
            if not items:
                continue

            nouveaux = 0
            for item in items:
                bilan["tentées"] += 1
                e = _convertir(item, theme, code_pays, continent, aujourd_hui, observe_le)
                if e is None:
                    bilan["ignorées"] += 1
                    continue
                if e.official_url in vus:
                    bilan["doublons"] += 1
                    ex = vus[e.official_url]
                    merged = list(dict.fromkeys(ex.themes + e.themes))[:3]
                    vus[e.official_url] = ex.model_copy(update={"themes": merged})
                else:
                    vus[e.official_url] = e
                    bilan["gardées"] += 1
                    nouveaux += 1

            if nouveaux:
                print(f"  {ville_txt} : +{nouveaux}")

    print(f"\n── Bilan ───────────────────────────────────────────")
    for cle, n in sorted(bilan.items()):
        print(f"  {cle} : {n}")

    return list(vus.values())


# ── Point d'entrée ────────────────────────────────────────────────────

def main():
    print("Meetup.com → AHEAD (format C3)")
    print("Priorité : investissement, VC, startups, fintech, puis tech général.\n")

    evenements = collecter()
    evenements.sort(key=lambda e: e.start_date)

    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    with SORTIE.open("w", encoding="utf-8") as f:
        for e in evenements:
            f.write(e.model_dump_json() + "\n")

    print(f"\nÉvénements écrits : {len(evenements)} → {SORTIE}")
    print("Thèmes    :", Counter(t for e in evenements for t in e.themes).most_common())
    print("Continents:", Counter(e.continent for e in evenements if e.continent).most_common())


if __name__ == "__main__":
    main()
