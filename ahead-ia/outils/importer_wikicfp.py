# -*- coding: utf-8 -*-
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

"""
Importe les conferences academiques depuis WikiCFP (http://wikicfp.com) et les convertit
en evenements au format C3 simplifie (ahead.contrats.Evenement).

WikiCFP est la reference mondiale pour les appels a communications (CFP) scientifiques.
Il couvre : IA/ML, cybersecurite, quantique, robotique, fintech, startups, tous continents.
Pas d'API officielle : on scrape le moteur de recherche par mot-cle.

Usage (depuis ahead-ia) :
    .venv\\Scripts\\python.exe -m outils.importer_wikicfp

Sortie : donnees/evenements/wikicfp.jsonl (un evenement par ligne)
         + un bilan affiche dans le terminal.

Regles :
- Polies : pause de 1 s entre chaque requete, User-Agent declare.
- On ne scrape que les conferences a venir (date > aujourd'hui).
- Doublon = meme URL officielle -> une seule fiche gardee.
- Chaque theme vient d'un mot-cle de recherche ou du titre, jamais invente.
"""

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
SORTIE = Path(__file__).resolve().parent.parent / "donnees" / "evenements" / "wikicfp.jsonl"

# ── Paramètres HTTP ─────────────────────────────────────────────────
HEADERS = {"User-Agent": "AHEAD-IA/1.0 (projet académique ; contact : ahead-ia@example.com)"}
TIMEOUT = 20       # secondes par requête
PAUSE   = 1.2      # secondes entre chaque requête (politesse)
BASE    = "http://wikicfp.com"

# ── Mots-clés WikiCFP → thème AHEAD ─────────────────────────────────
# Chaque entrée : (mot-clé de recherche WikiCFP, thème AHEAD principal).
# On fait plusieurs recherches : chaque résultat peut hériter de plusieurs thèmes.
REQUETES = [
    # Académique / recherche — PRIORITÉ 1
    ("artificial intelligence",        "ai_ml"),
    ("machine learning",               "ai_ml"),
    ("deep learning",                  "ai_ml"),
    ("natural language processing",    "ai_ml"),
    ("computer vision",                "ai_ml"),
    ("cybersecurity",                  "cybersecurity"),
    ("information security",           "cybersecurity"),
    ("data science",                   "data"),
    ("big data",                       "data"),
    ("cloud computing",                "cloud_infra"),
    ("quantum computing",              "quantum"),
    ("robotics",                       "robotics"),
    ("internet of things",             "industry_40"),
    ("semiconductor",                  "semiconductors"),
    ("telecommunications",             "telecom"),
    ("health informatics",             "health_biotech"),
    ("bioinformatics",                 "health_biotech"),
    ("edtech",                         "edtech"),
    ("digital education",              "edtech"),
    ("space technology",               "space"),
    ("energy systems",                 "energy_climate"),
    ("climate technology",             "energy_climate"),
    # Investissement / startups — PRIORITÉ 2
    ("fintech",                        "fintech_blockchain"),
    ("blockchain",                     "fintech_blockchain"),
    ("startup",                        "startups"),
    ("venture capital",                "venture_capital"),
    ("entrepreneurship",               "startups"),
    # Mobilité / industrie
    ("autonomous vehicles",            "mobility"),
    ("industry 4.0",                   "industry_40"),
    ("digital policy",                 "digital_policy"),
    ("defense technology",             "defense_geopolitics"),
]

# Thème supplémentaire détecté dans le titre (regex, insensible à la casse).
THEME_PAR_MOT = [
    (r"\b(AI|LLM|GenAI|Artificial Intelligence|Machine Learning|NLP)\b",   "ai_ml"),
    (r"\b(Robotics?)\b",                                                     "robotics"),
    (r"\b(Cyber\w*|Security|InfoSec)\b",                                     "cybersecurity"),
    (r"\b(Quantum)\b",                                                        "quantum"),
    (r"\b(Cloud|Kubernetes|DevOps)\b",                                        "cloud_infra"),
    (r"\b(Data|Analytics|Big Data)\b",                                        "data"),
    (r"\b(Fintech|Blockchain|Crypto|DeFi)\b",                                "fintech_blockchain"),
    (r"\b(Startups?|Founders?|Entrepreneur\w*)\b",                            "startups"),
    (r"\b(Venture Capital|VC|Investor)\b",                                    "venture_capital"),
    (r"\b(Semiconductor|Chip)\b",                                             "semiconductors"),
    (r"\b(Telecom\w*|5G|6G|Network)\b",                                       "telecom"),
    (r"\b(IoT|Industry 4\.0|IIoT)\b",                                         "industry_40"),
    (r"\b(Health\w*|Medical|Biotech|Bioinformatics)\b",                        "health_biotech"),
    (r"\b(Edtech|E-learning|Education Tech)\b",                                "edtech"),
    (r"\b(Space|Aerospace|Satellite)\b",                                       "space"),
    (r"\b(Energy|Climate|Green Tech|Cleantech)\b",                             "energy_climate"),
    (r"\b(Mobility|Autonomous|Self-Driving)\b",                                "mobility"),
    (r"\b(Defense|Military|Geopolit\w*)\b",                                    "defense_geopolitics"),
    (r"\b(Digital Policy|Governance|Regulation)\b",                            "digital_policy"),
    (r"\b(Agri\w*|Precision Farming)\b",                                       "agritech"),
]

# Pays extraits du texte WikiCFP → (code ISO 3166-1 alpha-2, continent AHEAD).
PAYS = {
    # Europe
    "france": ("FR", "europe"), "germany": ("DE", "europe"), "united kingdom": ("GB", "europe"),
    "uk": ("GB", "europe"), "spain": ("ES", "europe"), "italy": ("IT", "europe"),
    "netherlands": ("NL", "europe"), "switzerland": ("CH", "europe"), "sweden": ("SE", "europe"),
    "norway": ("NO", "europe"), "finland": ("FI", "europe"), "denmark": ("DK", "europe"),
    "poland": ("PL", "europe"), "portugal": ("PT", "europe"), "austria": ("AT", "europe"),
    "belgium": ("BE", "europe"), "czech republic": ("CZ", "europe"), "hungary": ("HU", "europe"),
    "romania": ("RO", "europe"), "greece": ("GR", "europe"), "serbia": ("RS", "europe"),
    "turkey": ("TR", "europe"), "ireland": ("IE", "europe"), "croatia": ("HR", "europe"),
    # Amérique du Nord
    "usa": ("US", "north_america"), "united states": ("US", "north_america"),
    "u.s.a.": ("US", "north_america"), "canada": ("CA", "north_america"),
    "mexico": ("MX", "north_america"),
    # Amérique du Sud
    "brazil": ("BR", "south_america"), "argentina": ("AR", "south_america"),
    "chile": ("CL", "south_america"), "colombia": ("CO", "south_america"),
    # Asie
    "china": ("CN", "asia"), "japan": ("JP", "asia"), "india": ("IN", "asia"),
    "south korea": ("KR", "asia"), "singapore": ("SG", "asia"), "taiwan": ("TW", "asia"),
    "hong kong": ("HK", "asia"), "thailand": ("TH", "asia"), "vietnam": ("VN", "asia"),
    "indonesia": ("ID", "asia"), "malaysia": ("MY", "asia"), "pakistan": ("PK", "asia"),
    "bangladesh": ("BD", "asia"), "nepal": ("NP", "asia"), "sri lanka": ("LK", "asia"),
    "philippines": ("PH", "asia"),
    # Moyen-Orient
    "united arab emirates": ("AE", "middle_east"), "uae": ("AE", "middle_east"),
    "saudi arabia": ("SA", "middle_east"), "israel": ("IL", "middle_east"),
    "jordan": ("JO", "middle_east"), "qatar": ("QA", "middle_east"),
    "iran": ("IR", "middle_east"), "kuwait": ("KW", "middle_east"),
    # Afrique
    "nigeria": ("NG", "africa"), "kenya": ("KE", "africa"), "south africa": ("ZA", "africa"),
    "ghana": ("GH", "africa"), "ethiopia": ("ET", "africa"), "tanzania": ("TZ", "africa"),
    "egypt": ("EG", "africa"), "morocco": ("MA", "africa"), "tunisia": ("TN", "africa"),
    "senegal": ("SN", "africa"), "cameroon": ("CM", "africa"), "ivory coast": ("CI", "africa"),
    "rwanda": ("RW", "africa"), "uganda": ("UG", "africa"),
    # Océanie
    "australia": ("AU", "oceania"), "new zealand": ("NZ", "oceania"),
}


# ── Scraping ─────────────────────────────────────────────────────────

def _get(url: str) -> BeautifulSoup | None:
    """Requête HTTP avec pause polie. Retourne None en cas d'erreur."""
    time.sleep(PAUSE)
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        return BeautifulSoup(r.text, "html.parser")
    except Exception as exc:
        print(f"  ⚠ Impossible de charger {url} : {exc}")
        return None


def _chercher_page(mot_cle: str, page: int) -> list[str]:
    """Retourne les URLs de fiches de conférence trouvées sur une page de résultats."""
    skip = page * 10
    url = f"{BASE}/cfp/call?conference={requests.utils.quote(mot_cle)}&skip={skip}&per=10"
    soup = _get(url)
    if soup is None:
        return []
    liens = []
    for a in soup.select("a[href]"):
        href = a["href"]
        if re.match(r"^/cfp/servlet/event\.showcfp\?eventid=\d+", href):
            liens.append(BASE + href)
    # Diagnostic : si aucun lien showcfp trouvé, on cherche d'autres patterns
    if not liens:
        # WikiCFP peut aussi utiliser /cfp/servlet/event.showcfp ou des liens directs
        for a in soup.select("a[href]"):
            href = a["href"]
            if "showcfp" in href or ("eventid=" in href):
                if href.startswith("/"):
                    liens.append(BASE + href)
                elif href.startswith("http"):
                    liens.append(href)
    return list(dict.fromkeys(liens))


def _parser_date(texte: str) -> date | None:
    """Parse une date WikiCFP, par exemple 'Dec 10, 2026' ou 'N/A'."""
    if not texte or texte.strip().upper() in ("N/A", "TBD", ""):
        return None
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texte.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _extraire_pays_ville(lieu: str) -> tuple[str | None, str | None, str | None, str | None]:
    """
    Tente d'extraire ville, pays, code ISO et continent depuis une chaîne de lieu libre.
    Exemple : 'Paris, France'  →  ('Paris', 'France', 'FR', 'europe')
    """
    if not lieu or "online" in lieu.lower() or "virtual" in lieu.lower():
        return None, None, None, None
    # Cherche un pays connu dans la chaîne (en fin de chaîne, après la virgule)
    lieu_lower = lieu.lower()
    for nom_pays, (code, continent) in PAYS.items():
        if re.search(r"\b" + re.escape(nom_pays) + r"\b", lieu_lower):
            # Essaie d'extraire la ville : tout ce qui précède la première virgule
            parties = lieu.split(",")
            ville = parties[0].strip() if len(parties) > 1 else None
            return ville, nom_pays.title(), code, continent
    # Aucun pays reconnu : retourne juste la première partie comme ville
    parties = lieu.split(",")
    return parties[0].strip() if parties else None, None, None, None


def _themes_depuis_titre(titre: str, theme_requete: str) -> list[str]:
    """Combine le thème de la requête avec ceux détectés dans le titre."""
    trouves = [theme_requete]
    for motif, theme in THEME_PAR_MOT:
        if re.search(motif, titre, re.I) and theme not in trouves:
            trouves.append(theme)
    return trouves[:3]


def scraper_fiche(url_fiche: str, theme_requete: str, aujourd_hui: date,
                  observe_le: datetime) -> Evenement | None:
    soup = _get(url_fiche)
    if soup is None:
        return None

    # Titre dans <h2> sur WikiCFP (pas <h1>)
    h = soup.find("h2") or soup.find("h1")
    titre = h.get_text(strip=True) if h else None
    if not titre:
        return None

    # La table gglu a une seule colonne : lignes alternees cle/valeur
    # row 0: When, row 1: N/A, row 2: Submission Deadline, row 3: Dec 27, 2026...
    infos: dict[str, str] = {}
    cles_connues = {"when", "where", "submission deadline",
                    "abstract registration due", "notification due", "final version due"}

    rows_gglu = soup.select("table.gglu tr")
    # Format 2 colonnes (cle | valeur)
    for row in rows_gglu:
        cellules = row.find_all("td")
        if len(cellules) >= 2:
            cle = cellules[0].get_text(strip=True).lower().rstrip(":")
            val = cellules[1].get_text(" ", strip=True)
            if cle:
                infos[cle] = val

    # Format 1 colonne : on parse le texte brut de la table
    if not infos:
        # Methode 1 : lignes alternees cle/valeur
        textes = [row.find("td").get_text(strip=True)
                  for row in rows_gglu if row.find("td")]
        for i in range(0, len(textes) - 1, 2):
            cle = textes[i].lower().rstrip(":")
            val = textes[i + 1]
            if cle in cles_connues:
                infos[cle] = val

        # Methode 2 : texte brut de toute la table avec regex
        if not infos:
            texte_table = " ".join(t.get_text(" ", strip=True)
                                   for t in soup.select("table.gglu td"))
            for motif_cle, cle_norm in [
                (r"When\s+(.+?)(?=Where|Submission|Notification|Final|$)", "when"),
                (r"Where\s+(.+?)(?=When|Submission|Notification|Final|$)", "where"),
                (r"Submission Deadline\s+(.+?)(?=When|Where|Notification|Final|$)", "submission deadline"),
            ]:
                m = re.search(motif_cle, texte_table, re.I | re.S)
                if m:
                    infos[cle_norm] = m.group(1).strip()

    # URL officielle
    url_officielle = None
    for a in soup.select("a[href]"):
        texte_lien = a.get_text(strip=True).lower()
        if "event website" in texte_lien or "link:" in texte_lien:
            url_officielle = a["href"]
            break
    if not url_officielle:
        for a in soup.select("a[href^='http']"):
            if "wikicfp" not in a["href"] and "google" not in a["href"]:
                url_officielle = a["href"]
                break
    if not url_officielle:
        url_officielle = url_fiche

    # Dates
    when_raw = infos.get("when", "")
    debut = fin = None

    if when_raw and when_raw.strip().upper() not in ("N/A", "TBD", ""):
        m = re.search(r"(\w+)\s+(\d{1,2})\s*[-–]\s*(\d{1,2}),?\s*(\d{4})", when_raw)
        if m:
            debut = _parser_date(f"{m.group(1)} {m.group(2)}, {m.group(4)}")
            fin   = _parser_date(f"{m.group(1)} {m.group(3)}, {m.group(4)}")
        else:
            parties = re.split(r"\s*[-–]\s*", when_raw, maxsplit=1)
            debut = _parser_date(parties[0].strip())
            if len(parties) > 1:
                fin = _parser_date(parties[1].strip())

    if not debut:
        return None
    if debut < aujourd_hui:
        return None

    # Lieu
    where_raw = infos.get("where", "")
    est_en_ligne = "online" in where_raw.lower() or "virtual" in where_raw.lower()
    ville, _pays_txt, code_pays, continent = _extraire_pays_ville(where_raw)
    fmt = "online" if est_en_ligne else "in_person"
    if est_en_ligne:
        continent = "online"

    # CFP deadline
    cfp_raw = infos.get("submission deadline", infos.get("abstract registration due", ""))
    cfp_deadline = _parser_date(cfp_raw)
    if cfp_deadline and cfp_deadline < aujourd_hui:
        cfp_deadline = None

    # Type
    if re.search(r"\bWorkshop\b", titre, re.I):
        event_type = "conference"
    elif re.search(r"\bSummit\b", titre, re.I):
        event_type = "summit"
    elif re.search(r"\bSymposium\b|\bCongress\b|\bConference\b|\bJournal\b|\bACM\b|\bIEEE\b",
                   titre, re.I):
        event_type = "scientific"
    else:
        event_type = "conference"

    liste_themes = _themes_depuis_titre(titre, theme_requete)
    if not liste_themes:
        return None
    try:
        return Evenement(
            event_id=uuid.uuid5(uuid.NAMESPACE_URL, url_officielle + str(debut)),
            title=titre,
            event_type=event_type,
            event_format=fmt,
            start_date=debut,
            end_date=fin,
            city=ville,
            country_code=code_pays,
            continent=continent if not est_en_ligne else "online",
            themes=liste_themes,
            official_url=url_officielle,
            cfp_deadline=cfp_deadline,
            verification_status="unverified",
            sources=[Source(
                source_id="src_wikicfp",
                url=url_fiche,
                observed_at=observe_le,
                kind="community_agenda",
            )],
        )
    except Exception as exc:
        print(f"  ⚠ Fiche ignorée ({titre[:60]}) : {exc}")
        return None


# ── Collecte principale ───────────────────────────────────────────────

def collecter(max_pages_par_requete: int = 3) -> list[Evenement]:
    """
    Lance toutes les requêtes de REQUETES, scrape les fiches de conférence,
    dédoublonne par URL officielle et retourne la liste des événements valides.
    """
    aujourd_hui = date.today()
    observe_le = datetime.now(timezone.utc).replace(microsecond=0)

    vus: dict[str, Evenement] = {}
    bilan = Counter()

    # Test rapide sur une seule fiche pour diagnostiquer le parsing
    print(f"[diagnostic] Date du jour : {aujourd_hui}")
    test_url = "http://wikicfp.com/cfp/servlet/event.showcfp?eventid=183223"
    soup_test = _get(test_url)
    if soup_test:
        h1 = soup_test.find("h1")
        print(f"[diagnostic] Titre test : {h1.get_text(strip=True) if h1 else 'PAS DE H1'}")
        infos_test = {}
        for row in soup_test.select("table.gglu tr"):
            cells = row.find_all("td")
            if len(cells) >= 2:
                infos_test[cells[0].get_text(strip=True).lower()] = cells[1].get_text(" ", strip=True)
        print(f"[diagnostic] Clés table gglu : {list(infos_test.keys())}")
        print(f"[diagnostic] when = {infos_test.get('when', 'ABSENT')}")
        # Essai sans gglu
        if not infos_test:
            for row in soup_test.select("table tr"):
                cells = row.find_all("td")
                if len(cells) >= 2:
                    cle = cells[0].get_text(strip=True).lower().rstrip(":")
                    if "when" in cle or "where" in cle:
                        print(f"[diagnostic] table générique — {cle}: {cells[1].get_text(' ', strip=True)}")
    print()

    for mot_cle, theme in REQUETES:
        print(f"\n> Recherche : [{mot_cle}] (theme : {theme})")
        for page in range(max_pages_par_requete):
            liens = _chercher_page(mot_cle, page)
            if not liens:
                break
            print(f"  page {page + 1} : {len(liens)} fiches trouvées")
            for url_fiche in liens:
                bilan["tentées"] += 1
                e = scraper_fiche(url_fiche, theme, aujourd_hui, observe_le)
                if e is None:
                    bilan["ignorées"] += 1
                    continue
                if e.official_url in vus:
                    bilan["doublons"] += 1
                    existant = vus[e.official_url]
                    themes_fusionnes = list(dict.fromkeys(existant.themes + e.themes))[:3]
                    vus[e.official_url] = existant.model_copy(
                        update={"themes": themes_fusionnes}
                    )
                else:
                    vus[e.official_url] = e
                    bilan["gardées"] += 1

    print(f"\n── Bilan ──────────────────────────────────────────")
    for cle, n in sorted(bilan.items()):
        print(f"  {cle} : {n}")
    return list(vus.values())


# ── Point d'entrée ────────────────────────────────────────────────────

def main():
    print("WikiCFP → AHEAD (format C3)")
    print("Patience : environ 1 s entre chaque requête pour ne pas surcharger WikiCFP.\n")

    evenements = collecter(max_pages_par_requete=3)

    # Tri par date
    evenements.sort(key=lambda e: e.start_date)

    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    with SORTIE.open("w", encoding="utf-8") as f:
        for e in evenements:
            f.write(e.model_dump_json() + "\n")

    print(f"\nÉvénements écrits : {len(evenements)} → {SORTIE}")
    print("Thèmes :", Counter(t for e in evenements for t in e.themes).most_common())
    continents = Counter(e.continent for e in evenements if e.continent)
    print("Continents :", continents.most_common())


if __name__ == "__main__":
    main()
