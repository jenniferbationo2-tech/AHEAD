"""
Importe les conférences tech de events.fru.dev au format C3 simplifié (ahead.contrats.Evenement).

events.fru.dev (https://events.fru.dev) agrège les dates issues des sites officiels des
organisateurs et de l'annuaire ouvert derrière confs.tech. Les données sont publiées sous
licence CC BY 4.0 : réutilisation commerciale autorisée avec attribution par un lien retour
vers https://events.fru.dev (voir donnees/evenements/LICENCE_fru_dev.md).

Usage (depuis ahead-ia) :
    .venv\\Scripts\\python.exe -m outils.importer_fru_dev

Sortie : donnees/evenements/fru_dev.jsonl (un événement par ligne)
"""
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import httpx

from ahead.config import utiliser_certificats_du_systeme
from ahead.contrats import Evenement, Source
from ahead.qualification.classification import SEUIL_THEME, choisir_themes, indices_themes, type_evenement
from ahead.referentiels import CONTINENT_DU_PAYS, code_pays

SORTIE = Path(__file__).resolve().parent.parent / "donnees" / "evenements" / "fru_dev.jsonl"
URL_SOURCE = "https://events.fru.dev/api/events"
LICENCE = "CC BY 4.0 — https://events.fru.dev"
HEADERS = {"User-Agent": "AHEAD-IA/1.0 (https://events.fru.dev, CC BY 4.0)"}
TIMEOUT = 60

# Sujets events.fru.dev -> thèmes AHEAD (les sujets trop génériques comme « Enterprise »
# ou « Research » ne sont pas traduits : le titre et la description décident).
THEME_PAR_SUJET = {
    "AI": "ai_ml",
    "Data": "data",
    "Cloud": "cloud_infra",
    "Infrastructure": "cloud_infra",
    "Security": "cybersecurity",
    "Developer": "dev_software",
    "Startups": "startups",
}

CONTINENT_PAR_REGION = {
    "North America": "north_america",
    "Europe": "europe",
    "Asia Pacific": "asia",
    "Middle East & Africa": "middle_east",
    "Latin America": "south_america",
    "Online": "online",
}

FORMAT = {"in-person": "in_person", "online": "online", "hybrid": "hybrid"}


def _date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val[:10])
    except ValueError:
        return None


def _continent(pays: str | None, code: str | None, region: str, fmt: str) -> str | None:
    if fmt == "online" or region == "Online":
        return "online"
    if code and code in CONTINENT_DU_PAYS:
        return CONTINENT_DU_PAYS[code]
    return CONTINENT_PAR_REGION.get(region)


def _themes(titre: str, description: str, sujets: list[str]) -> list[str]:
    annuaire = [THEME_PAR_SUJET[s] for s in sujets if s in THEME_PAR_SUJET]
    indices = indices_themes(titre, description[:1500], annuaire)
    return [i.code for i in choisir_themes(indices) if i.confiance >= SEUIL_THEME]


def convertir(evt: dict, aujourd_hui: date, observe_le: datetime) -> Evenement | None:
    titre = (evt.get("name") or "").strip()
    debut = _date(evt.get("start"))
    url = (evt.get("url") or "").strip()
    if not titre or not debut or debut < aujourd_hui or not url:
        return None

    description = (evt.get("description") or "").strip()
    sujets = evt.get("topics") or []
    themes = _themes(titre, description, sujets)
    if not themes:
        return None

    fmt = FORMAT.get(evt.get("format", ""), "online" if evt.get("continent") == "Online" else "in_person")
    fin = _date(evt.get("end"))
    code = code_pays(evt.get("country") or "")
    code = code if code else None
    type_code, _ = type_evenement(titre, description[:1500])

    return Evenement(
        event_id=uuid5(NAMESPACE_URL, url + str(debut)),
        title=titre,
        event_type=type_code,
        event_format=fmt,
        start_date=debut,
        end_date=fin if fin and fin != debut else None,
        city=evt.get("city") or None,
        country_code=code,
        continent=_continent(evt.get("country"), code, evt.get("continent") or "", fmt),
        short_description=description[:300] or None,
        themes=themes,
        official_url=url,
        verification_status="unverified",  # un annuaire n'est pas la source officielle (Annexe A §1)
        sources=[Source(
            source_id="src_fru_dev",
            url=URL_SOURCE,
            observed_at=observe_le,
            kind="community_agenda",
        )],
    )


def main():
    aujourd_hui = date.today()
    observe_le = datetime.now(timezone.utc).replace(microsecond=0)

    utiliser_certificats_du_systeme()  # avant tout import TLS (certificats antivirus Windows)
    print(f"events.fru.dev ({LICENCE}) -> AHEAD (format C3)")
    print(f"Téléchargement de {URL_SOURCE} ...")

    try:
        with httpx.Client(headers=HEADERS, timeout=TIMEOUT) as client:
            r = client.get(URL_SOURCE)
            r.raise_for_status()
            brut = r.json().get("events", [])
    except Exception as exc:
        print(f"Erreur : {type(exc).__name__} : {exc}")
        return

    bilan = Counter()
    evenements = []
    vus = set()

    for evt in brut:
        bilan["lues"] += 1
        if evt.get("status") != "published":
            bilan["non publiées"] += 1
            continue
        try:
            e = convertir(evt, aujourd_hui, observe_le)
        except Exception as exc:
            bilan[f"ignorées ({type(exc).__name__})"] += 1
            continue
        if e is None:
            bilan["écartées (passées, incomplètes ou sans thème AHEAD)"] += 1
            continue
        if e.event_id in vus:
            bilan["doublons"] += 1
            continue
        vus.add(e.event_id)
        evenements.append(e)
        bilan["gardées"] += 1

    evenements.sort(key=lambda e: e.start_date)
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    with SORTIE.open("w", encoding="utf-8") as f:
        for e in evenements:
            f.write(e.model_dump_json() + "\n")

    print("\n-- Bilan --")
    for cle, n in sorted(bilan.items()):
        print(f"  {cle} : {n}")
    print(f"\nÉvénements écrits : {len(evenements)} -> {SORTIE.name}")
    print("Thèmes    :", Counter(t for e in evenements for t in e.themes).most_common())
    print("Continents:", Counter(e.continent for e in evenements if e.continent).most_common())


if __name__ == "__main__":
    main()
