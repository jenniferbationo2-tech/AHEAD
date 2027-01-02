"""
Importe les conférences de Confs.tech (dépôt GitHub tech-conferences/conference-data,
licence MIT) et les convertit en événements au format C3 simplifié (ahead.contrats.Evenement).

En attendant les collectes d'Élie.

Usage (depuis ahead-ia) :
    git clone --depth 1 https://github.com/tech-conferences/conference-data.git <dossier>
    .venv\\Scripts\\python.exe -m outils.importer_confs_tech <dossier>

Sortie : donnees/evenements/confs_tech.jsonl (un événement par ligne)
         + un bilan de ce qui a été gardé, fusionné ou écarté.

Toutes les règles sont explicites (pas de LLM) : chaque thème vient d'un mot du titre, ou du sujet
Confs.tech quand la conférence n'en a qu'un.
"""
import json
import re
import sys
import uuid
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from ahead.contrats import Evenement
from ahead.qualification.classification import SEUIL_THEME, choisir_themes, indices_themes

SORTIE = Path(__file__).resolve().parent.parent / "donnees" / "evenements" / "confs_tech.jsonl"

# Sujet Confs.tech -> thème AHEAD. Les sujets absents (javascript, java, ux...) n'ont pas
# d'équivalent dans la liste fermée.
THEME_PAR_SUJET = {
    "data": "data",
    "security": "cybersecurity",
    "devops": "cloud_infra",
    "sre": "cloud_infra",
    "networking": "telecom",
    "iot": "industry_40",
    "javascript": "dev_software",
    "java": "dev_software",
    "python": "dev_software",
    "frontend": "dev_software",
    "backend": "dev_software",
    "php": "dev_software",
    "ruby": "dev_software",
    "golang": "dev_software",
    "rust": "dev_software",
    "ux": "dev_software",
}

# Pays (tels qu'écrits par Confs.tech) -> code ISO + continent.
PAYS = {
    "Germany": ("DE", "europe"), "U.S.A.": ("US", "north_america"), "U.K.": ("GB", "europe"),
    "Netherlands": ("NL", "europe"), "France": ("FR", "europe"), "India": ("IN", "asia"),
    "Singapore": ("SG", "asia"), "Switzerland": ("CH", "europe"), "Spain": ("ES", "europe"),
    "South Korea": ("KR", "asia"), "Turkey": ("TR", "europe"), "Italy": ("IT", "europe"),
    "United Arab Emirates": ("AE", "middle_east"), "Finland": ("FI", "europe"),
    "Czech Republic": ("CZ", "europe"), "Portugal": ("PT", "europe"), "Tunisia": ("TN", "africa"),
    "Poland": ("PL", "europe"), "Australia": ("AU", "oceania"), "Nepal": ("NP", "asia"),
    "Brazil": ("BR", "south_america"), "Serbia": ("RS", "europe"), "Canada": ("CA", "north_america"),
    "Belgium": ("BE", "europe"), "Denmark": ("DK", "europe"), "Austria": ("AT", "europe"),
    "Sweden": ("SE", "europe"), "Norway": ("NO", "europe"), "Ireland": ("IE", "europe"),
    "Japan": ("JP", "asia"), "Nigeria": ("NG", "africa"), "Kenya": ("KE", "africa"),
    "South Africa": ("ZA", "africa"), "Morocco": ("MA", "africa"), "Egypt": ("EG", "africa"),
}


def type_evenement(nom):
    if re.search(r"\bSummit\b", nom, re.I):
        return "summit"
    if re.search(r"\bForum\b", nom, re.I):
        return "forum"
    if re.search(r"\b(Expo|GITEX)\b", nom, re.I):
        return "trade_show"
    if re.search(r"\bInternational Conference on\b", nom, re.I):
        return "scientific"
    return "conference"


def format_evenement(conf):
    if conf.get("online") and conf.get("city"):
        return "hybrid"
    if conf.get("online"):
        return "online"
    return "in_person"


def themes(nom, sujets, embedder=None):
    """Même classement que la chaîne : le titre d'abord. Un sujet d'annuaire ne suffit que s'il est le SEUL sujet
    (« DevOpsCon », classée à la fois data, devops et sre, n'est pas un événement de données)."""
    annuaire = [THEME_PAR_SUJET.get(s, f"sans equivalent : {s}") for s in sorted(sujets)]
    return [t.code for t in choisir_themes(indices_themes(nom, "", annuaire, embedder)) if t.confiance >= SEUIL_THEME]


def charger(depot, aujourd_hui):
    """Lit tous les fichiers et fusionne une même conférence présente sous plusieurs sujets."""
    confs = {}
    for fichier in sorted((depot / "conferences").glob("*/*.json")):
        for c in json.loads(fichier.read_text(encoding="utf-8")):
            if c["startDate"] < aujourd_hui.isoformat():
                continue
            cle = (c["name"].strip().lower(), c["startDate"])   # règle de doublon simple
            if cle in confs:
                confs[cle]["_sujets"].add(fichier.stem)
            else:
                confs[cle] = {**c, "_sujets": {fichier.stem}}
    return list(confs.values())


def convertir(c, observe_le):
    pays = PAYS.get(c.get("country"))
    fmt = format_evenement(c)
    return Evenement(
        event_id=uuid.uuid5(uuid.NAMESPACE_URL, c["url"] + c["startDate"]),
        title=c["name"].strip(),
        event_type=type_evenement(c["name"]),
        event_format=fmt,
        start_date=c["startDate"],
        end_date=c.get("endDate"),
        city=c.get("city"),
        country_code=pays[0] if pays else None,
        continent=pays[1] if pays else ("online" if fmt == "online" else None),
        themes=themes(c["name"], c["_sujets"]),
        languages=[l.strip().lower() for l in c.get("locales", "").split(",") if l.strip()],
        official_url=c["url"],
        cfp_deadline=c.get("cfpEndDate"),
        # Un annuaire n'est pas la source officielle : rien n'est « vérifié » (Annexe A §1).
        verification_status="unverified",
        sources=[{"source_id": "src_confs_tech", "kind": "community_agenda", "observed_at": observe_le,
                  "url": "https://github.com/tech-conferences/conference-data"}],
    )


def main():
    depot = Path(sys.argv[1])
    aujourd_hui = date.today()
    observe_le = datetime.now(timezone.utc).replace(microsecond=0)
    bilan = Counter()
    sans_theme = Counter()
    pays_inconnus = Counter()
    evenements = []

    brut = charger(depot, aujourd_hui)
    for c in brut:
        if c.get("country") and c["country"] not in PAYS:
            pays_inconnus[c["country"]] += 1
        if len(c["_sujets"]) > 1:
            bilan["fusionnés (même conférence sous plusieurs sujets)"] += 1
        if not themes(c["name"], c["_sujets"]):
            bilan["écartés : aucun thème AHEAD"] += 1
            sans_theme.update(c["_sujets"])
            continue
        evenements.append(convertir(c, observe_le))

    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    with SORTIE.open("w", encoding="utf-8") as f:
        for e in sorted(evenements, key=lambda e: e.start_date):
            f.write(e.model_dump_json() + "\n")

    print(f"Conférences à venir lues : {len(brut)}")
    for cle, n in bilan.items():
        print(f"  {cle} : {n}")
    print(f"Événements gardés : {len(evenements)} -> {SORTIE.name}")
    print("Thèmes :", Counter(t for e in evenements for t in e.themes).most_common())
    print("Sujets sans thème AHEAD :", sans_theme.most_common())
    if pays_inconnus:
        print("Pays à ajouter à la table PAYS :", pays_inconnus.most_common())


if __name__ == "__main__":
    main()
