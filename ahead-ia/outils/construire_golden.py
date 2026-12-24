"""
Pré-remplit le jeu de référence à partir de pages réelles et de Confs.tech.

Usage : python -m outils.construire_golden pages_c1.jsonl      # sortie de outils.collecter_exemples
Lit     evaluation/preannotations.json, une entrée par adresse :
          reference : ce que l'annuaire Confs.tech dit de l'événement (indépendant de notre chaîne) ;
          is_event, in_scope, themes, event_type : étiquettes proposées par une IA en lisant le titre et la page.
Écrit   evaluation/annonces_c1.jsonl et evaluation/golden_set.jsonl.

Chaque ligne est marquée to_review. Une ligne déjà « validated » n'est jamais remplacée.
Une valeur de l'annuaire que la page ne contient pas n'est PAS annotée (clé absente) et elle est signalée dans
notes : la page montre peut-être une autre édition, un humain doit trancher.
"""
import hashlib
import json
import re
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from ahead.config import RACINE
from ahead.contrats import RawAnnouncement
from ahead.evaluation.golden import ANNONCES, GOLDEN, LigneGolden, bilan, ecrire, lire
from ahead.qualification.dates import trouver_dates
from ahead.referentiels import code_pays, ecritures_ville, sans_accents
from ahead.texte import MOIS_FR, mots, titre_normalise

PREANNOTATIONS = RACINE / "evaluation" / "preannotations.json"
MOIS_EN = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
MOIS_DE = ["januar", "februar", "marz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember"]
LU_PAR_IA = "prefill:claude"


def contenu(raw: RawAnnouncement) -> str:
    return f"{raw.raw_title or ''}\n{raw.raw_text or ''}\n{json.dumps(raw.structured_data, ensure_ascii=False) if raw.structured_data else ''}"


def date_presente(jour: date, texte: str) -> bool:
    """Contrôle volontairement différent du parseur de la chaîne : jour, mois et année proches l'un de l'autre."""
    plat = " ".join(sans_accents(texte).lower().split())
    if jour.isoformat() in plat:
        return True
    noms = {sans_accents(t[jour.month - 1]) for t in (MOIS_FR, MOIS_EN, MOIS_DE)}
    noms |= {n[:3] for n in noms}
    for m in re.finditer(rf"\b(?:{'|'.join(noms)})\w*\b", plat):
        autour = plat[max(0, m.start() - 25):m.end() + 25]
        if re.search(rf"(?<!\d)0?{jour.day}(?!\d)", autour) and str(jour.year) in autour:
            return True
    return False


def annonce_annuaire(ref: dict, url: str) -> RawAnnouncement:
    """L'item Confs.tech lui-même, comme une seconde source du même événement (doublon réel)."""
    item = {k: v for k, v in ref.items() if not k.startswith("_")}
    texte = json.dumps(item, ensure_ascii=False, sort_keys=True)
    return RawAnnouncement(
        raw_id=uuid.uuid5(uuid.NAMESPACE_URL, "confs_tech:" + ref["name"] + ref["startDate"]), source_id="src_confs_tech",
        source_url="https://github.com/tech-conferences/conference-data", access_method="json_file",
        collected_at=datetime.now(timezone.utc).replace(microsecond=0), structured_data=item, raw_title=ref["name"],
        content_hash="sha256:" + hashlib.sha256(texte.encode()).hexdigest(), collector_version="construire_golden@1.0.0",
        robots_allowed=True)


def champs_attendus(ref: dict, raw: RawAnnouncement, url: str) -> tuple[dict, list[str]]:
    texte, absents = contenu(raw), []
    plat = f" {' '.join(mots(texte))} "
    debut, fin = date.fromisoformat(ref["startDate"]), date.fromisoformat(ref["endDate"])
    structure = raw.access_method == "json_file"

    def si_present(nom, valeur, present):
        if valeur is not None and not present:
            absents.append(nom)
        return valeur
    f = {"title": si_present("title", ref["name"], structure or f" {titre_normalise(ref['name'])} " in f" {titre_normalise(texte)} "),
         "start_date": si_present("start_date", debut, date_presente(debut, texte)),
         "end_date": si_present("end_date", fin, date_presente(fin, texte)),
         "official_url": url}
    f["date_precision"] = "day"
    ville = ref.get("city")
    f["city"] = si_present("city", re.sub(r",\s*[A-Z]{2}$", "", ville) if ville else None,
                           bool(ville) and any(f" {e} " in plat for e in ecritures_ville(ville)))
    f["country_code"] = code_pays(ref.get("country")) 
    f["event_format"] = ("hybrid" if ville else "online") if ref.get("online") else "in_person"
    if "start_date" in absents and not trouver_dates(texte):
        # Aucune date nulle part : là, « absent » est certain.
        f |= {"start_date": None, "end_date": None, "date_precision": None}
        absents = [a for a in absents if a not in ("start_date", "end_date")] + ["dates"]
    lies = {"start_date": ["start_date", "date_precision"], "city": ["city", "country_code"]}
    for nom in absents:
        for cle in lies.get(nom, [nom]):
            f.pop(cle, None)
    return f, absents


def ligne(raw: RawAnnouncement, url: str, pre: dict) -> LigneGolden:
    ref, tags, notes, champs = pre.get("reference"), [], None, {}
    if pre["is_event"] == "yes" and ref:
        champs, absents = champs_attendus(ref, raw, url)
        if absents:
            notes = "Valeurs de l'annuaire absentes de la page (autre édition ? texte coupé ?) : " + ", ".join(absents)
        if "dates" in absents:
            tags.append("date_missing")
    if pre["is_event"] != "yes":
        tags.append("out_of_scope" if pre["is_event"] == "no" else "ambiguous")
    if raw.structured_data:
        tags.append("structured_data")
    groupe = None
    if ref and pre["is_event"] == "yes":
        groupe = "grp_" + uuid.uuid5(uuid.NAMESPACE_URL, ref["name"] + ref["startDate"]).hex[:10]
        if pre.get("double"):
            tags.append("duplicate")
    if ref and date.fromisoformat(ref["endDate"]) < raw.collected_at.date():
        tags.append("past_event")
    return LigneGolden(
        raw_id=raw.raw_id, annotation="to_review", difficulty_tags=tags, notes=notes, annotators=[LU_PAR_IA],
        # Les deux annonces d'un même événement restent dans le même lot.
        split="dev" if uuid.uuid5(uuid.NAMESPACE_URL, url).int % 2 else "test",
        annotated_at=date.today(), prefill_origin="annuaire Confs.tech + étiquettes proposées par IA" if ref else "étiquettes proposées par IA",
        expected={"is_event": pre["is_event"], "in_scope": pre["in_scope"], "fields": champs, "duplicate_group": groupe,
                  "event_type": pre.get("event_type"), "themes": pre.get("themes")})


def main():
    pre = json.loads(PREANNOTATIONS.read_text(encoding="utf-8"))
    pages = [RawAnnouncement.model_validate_json(l) for l in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if l.strip()]
    gardees = {l.raw_id: l for l in lire() if l.annotation == "validated"} if GOLDEN.exists() else {}
    annonces, lignes = [], []
    for raw in pages:
        url = next((u for u in (str(raw.source_url), str(raw.source_url).rstrip("/")) if u in pre), None)
        if url is None:
            print("  sans préannotation, ignorée :", raw.source_url)
            continue
        p = pre[url]
        annonces.append(raw)
        lignes.append(ligne(raw, url, p))
        if p.get("double"):
            annonces.append(annonce_annuaire(p["reference"], url))
            lignes.append(ligne(annonces[-1], url, p))
    lignes = [gardees.get(l.raw_id, l) for l in lignes]
    ANNONCES.write_text("".join(a.model_dump_json() + "\n" for a in annonces), encoding="utf-8", newline="\n")
    ecrire(lignes)
    print(json.dumps(bilan(lignes), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
