"""
Adaptateur : annonces brutes d'Élie (contrat C1 de son dépôt event_pro) -> événements
au format C3 simplifié (ahead.contrats.Evenement), pour le moteur de pertinence.

Usage (depuis ahead-ia) :
    .venv\\Scripts\\python.exe -m outils.importer_elie <dossier>

<dossier> peut contenir :
  - des fichiers .json (une annonce par fichier, ex. event_pro/samples/raw/) ;
  - des fichiers .jsonl (une annonce par ligne, ex. event_pro/data/raw_announcements/).
Le dossier est parcouru en entier (sous-dossiers compris).

Sortie : donnees/evenements/elie.jsonl + un bilan (gardés, doublons, écartés et pourquoi).

Pas de LLM : chaque source a son petit « lecteur » qui va chercher les champs là où
la source les range. Une valeur absente reste vide : on ne devine jamais.
"""
import json
import re
import sys
import uuid
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from ahead.contrats import Evenement
from outils.importer_confs_tech import PAYS, THEME_PAR_SUJET, THEME_PAR_MOT, type_evenement

SORTIE = Path(__file__).resolve().parent.parent / "donnees" / "evenements" / "elie.jsonl"

# Mots-clés français (les agendas OpenAgenda sont en français).
THEME_PAR_MOT_FR = [
    (r"\b(IA|intelligence artificielle)\b", "ai_ml"),
    (r"\b(cyber\w*|cybers[ée]curit[ée])\b", "cybersecurity"),
    (r"\b(donn[ée]es)\b", "data"),
    (r"\b(investisseurs?|lev[ée]e de fonds|VC)\b", "venture_capital"),
    (r"\b(start-?ups?|entrepreneur\w*)\b", "startups"),
    (r"\b(industrie 4\.0|usine du futur)\b", "industry_40"),
]

# Étiquettes « topic » de developers.events -> thème AHEAD.
THEME_PAR_TAG = {**THEME_PAR_SUJET, "cybersecurity": "cybersecurity", "ai": "ai_ml",
                 "machine-learning": "ai_ml", "cloud": "cloud_infra", "blockchain": "fintech_blockchain"}

LANGUES = {"english": "en", "french": "fr", "german": "de", "spanish": "es", "italian": "it",
           "polish": "pl", "norwegian": "no", "dutch": "nl", "portuguese": "pt"}


def jour(valeur):
    """'2026-11-19', '2026-11-26T12:30:00Z' ou un timestamp en millisecondes -> date."""
    if valeur in (None, ""):
        return None
    if isinstance(valeur, (int, float)):
        return datetime.fromtimestamp(valeur / 1000, tz=timezone.utc).date()
    return date.fromisoformat(str(valeur)[:10])


# --- Un lecteur par source : renvoie un dictionnaire de champs bruts, ou None -------------

def lire_confs_tech(d):
    return {"titre": d["name"], "url": d["url"], "debut": jour(d["startDate"]),
            "fin": jour(d.get("endDate")), "ville": d.get("city"), "pays": d.get("country"),
            "en_ligne": bool(d.get("online")), "cfp": jour(d.get("cfpEndDate")),
            "langues": [l.strip().lower() for l in d.get("locales", "").split(",") if l.strip()],
            "tags": []}


def lire_developers_events(d):
    dates = d.get("date") or []
    tags = d.get("tags") or []
    return {"titre": d["name"], "url": d.get("hyperlink"), "debut": jour(dates[0]) if dates else None,
            "fin": jour(dates[-1]) if dates else None, "ville": d.get("city"), "pays": d.get("country"),
            "en_ligne": "online" in (d.get("location") or "").lower(),
            "cfp": jour((d.get("cfp") or {}).get("untilDate")),
            "langues": [LANGUES[t["value"]] for t in tags if t.get("key") == "language" and t["value"] in LANGUES],
            "tags": [t["value"] for t in tags if t.get("key") in ("topic", "tech")]}


def lire_openagenda(d):
    seances = d.get("timings") or []
    lieu = d.get("location") or {}
    titre = d.get("title") or {}
    return {"titre": titre.get("fr") or next(iter(titre.values()), None),
            "url": d.get("canonicalUrl"),
            "debut": jour(seances[0]["start"]) if seances else None,
            "fin": jour(seances[-1]["end"]) if seances else None,
            "ville": lieu.get("city"), "pays": "France",   # agendas tech français uniquement
            "en_ligne": d.get("attendanceMode") == 2, "cfp": None, "langues": ["fr"], "tags": []}


def lire_jsonld(d):
    """JSON-LD schema.org/Event publié par un site officiel (IFA, MWC, Web Summit...)."""
    lieu = d.get("location") or {}
    adresse = lieu.get("address") if isinstance(lieu, dict) else None
    ville = pays = None
    if isinstance(adresse, dict):
        ville, pays = adresse.get("addressLocality"), adresse.get("addressCountry")
    elif isinstance(lieu, dict) and lieu.get("name"):   # ex. « Fira Gran Via, Barcelona, Spain »
        morceaux = [m.strip() for m in lieu["name"].split(",")]
        if len(morceaux) >= 3:
            ville, pays = morceaux[-2], morceaux[-1]
    return {"titre": d.get("name"), "url": d.get("url"), "debut": jour(d.get("startDate")),
            "fin": jour(d.get("endDate")), "ville": ville, "pays": pays,
            "en_ligne": "Online" in str(d.get("eventAttendanceMode", "")),
            "cfp": None, "langues": [], "tags": []}


LECTEURS = {"src_confs_tech": lire_confs_tech, "src_developers_events": lire_developers_events,
            "src_openagenda_tech_fr": lire_openagenda}


def themes(titre, tags):
    trouves = [THEME_PAR_TAG[t] for t in tags if t in THEME_PAR_TAG]
    for motif, theme in THEME_PAR_MOT + THEME_PAR_MOT_FR:
        if re.search(motif, titre, re.I):
            trouves.append(theme)
    return list(dict.fromkeys(trouves))[:3]


def charger(dossier):
    """Toutes les annonces C1 du dossier (.json et .jsonl)."""
    annonces = []
    for f in sorted(dossier.rglob("*.json")):
        annonces.append(json.loads(f.read_text(encoding="utf-8")))
    for f in sorted(dossier.rglob("*.jsonl")):
        annonces += [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
    return annonces


def convertir(annonce, c):
    """Annonce C1 + champs lus -> Evenement. Lève une erreur si le contrat n'est pas respecté."""
    pays = PAYS.get(c["pays"])
    fmt = "online" if c["en_ligne"] and not c["ville"] else ("hybrid" if c["en_ligne"] else "in_person")
    return Evenement(
        event_id=uuid.uuid5(uuid.NAMESPACE_URL, c["url"] + c["debut"].isoformat()),
        title=c["titre"].strip(),
        event_type=type_evenement(c["titre"]),
        event_format=fmt,
        start_date=c["debut"],
        end_date=c["fin"],
        city=c["ville"],
        country_code=pays[0] if pays else None,
        continent=pays[1] if pays else ("online" if fmt == "online" else None),
        themes=themes(c["titre"], c["tags"]),
        languages=c["langues"],
        official_url=c["url"],
        cfp_deadline=c["cfp"],
        # Un site officiel reste « non vérifié » tant que l'étape de vérification n'est pas passée.
        verification_status="unverified",
        sources=[{"source_id": annonce["source_id"], "kind": annonce.get("source_kind") or "aggregator",
                  "observed_at": annonce["collected_at"],
                  "url": annonce.get("item_url") or annonce["source_url"]}],
    )


def main():
    dossier = Path(sys.argv[1])
    aujourd_hui = date.today()
    bilan, sans_theme, pays_inconnus = Counter(), Counter(), Counter()
    vus, evenements = set(), []

    annonces = charger(dossier)
    for a in annonces:
        d = a.get("structured_data")
        if not d:
            bilan["écartés : pas de données structurées (texte seul, à passer à l'extraction IA)"] += 1
            continue
        lecteur = LECTEURS.get(a["source_id"]) or (lire_jsonld if a.get("structured_format") == "jsonld" else None)
        if lecteur is None:
            bilan[f"écartés : source sans lecteur ({a['source_id']})"] += 1
            continue
        c = lecteur(d)
        if not (c["titre"] and c["url"] and c["debut"]):
            bilan["écartés : titre, lien ou date de début manquant"] += 1
            continue
        if (c["fin"] or c["debut"]) < aujourd_hui:
            bilan["écartés : déjà terminé"] += 1
            continue
        if c["pays"] and c["pays"] not in PAYS:
            pays_inconnus[c["pays"]] += 1
        if not themes(c["titre"], c["tags"]):
            bilan["écartés : aucun thème AHEAD"] += 1
            sans_theme[a["source_id"]] += 1
            continue
        cle = (c["titre"].strip().lower(), c["debut"])   # même règle de doublon que Confs.tech
        if cle in vus:
            bilan["doublons (même titre, même date)"] += 1
            continue
        vus.add(cle)
        evenements.append(convertir(a, c))

    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    with SORTIE.open("w", encoding="utf-8") as f:
        for e in sorted(evenements, key=lambda e: e.start_date):
            f.write(e.model_dump_json() + "\n")

    print(f"Annonces lues : {len(annonces)}")
    print("Par source :", Counter(a["source_id"] for a in annonces).most_common())
    for cle, n in bilan.items():
        print(f"  {cle} : {n}")
    print(f"Événements gardés : {len(evenements)} -> {SORTIE.name}")
    print("Thèmes :", Counter(t for e in evenements for t in e.themes).most_common())
    print("Sans thème, par source :", sans_theme.most_common())
    if pays_inconnus:
        print("Pays à ajouter à la table PAYS :", pays_inconnus.most_common())


if __name__ == "__main__":
    main()
