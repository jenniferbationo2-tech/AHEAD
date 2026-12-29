"""
Le jeu de référence (Annexe B §11.2) : une ligne par annonce, valeurs attendues au format C2.

Deux états, à ne jamais confondre :
  - to_review : pré-remplissage automatique. Ce n'est PAS une vérité humaine.
  - validated : relu par une personne nommée. Seules ces lignes comptent dans les métriques officielles.
"""
import json
from datetime import date
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from pydantic import Field, model_validator

from ahead.config import RACINE
from ahead.contrats import CodePays, RawAnnouncement, Strict
from ahead.enums import DatePrecision, EventFormat, EventType, Theme

GOLDEN = RACINE / "evaluation" / "golden_set.jsonl"
ANNONCES = RACINE / "evaluation" / "annonces_c1.jsonl"
SECONDE = RACINE / "evaluation" / "seconde_relecture.jsonl"
TAGS_OBLIGATOIRES = ["date_missing", "date_approximate", "ambiguous", "duplicate", "bad_format", "contradiction",
                     "out_of_scope", "cancelled_or_postponed"]


class ChampsAttendus(Strict):
    """Clé absente = non annotée (pas mesurée). Clé à null = l'annonce ne donne pas l'information."""
    title: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    date_precision: DatePrecision | None = None
    city: str | None = None
    country_code: CodePays | None = None
    event_format: EventFormat | None = None
    official_url: str | None = None
    registration_deadline: date | None = None


class Attendu(Strict):
    is_event: Literal["yes", "no", "uncertain"]
    in_scope: bool
    fields: ChampsAttendus = ChampsAttendus()
    event_type: EventType | None = None
    themes: list[Theme] | None = Field(None, max_length=3, description="[] = aucun thème de la liste ne convient ; null = non annoté")
    duplicate_group: str | None = None


class LigneGolden(Strict):
    raw_id: UUID
    split: Literal["dev", "test"]
    annotation: Literal["to_review", "validated"]
    difficulty_tags: list[str] = []
    expected: Attendu
    annotators: list[str]
    annotated_at: date
    prefill_origin: str = Field(description="D'où viennent les valeurs pré-remplies")
    notes: str | None = None

    @model_validator(mode="after")
    def validee_par_un_humain(self):
        humains = [a for a in self.annotators if not a.startswith("prefill:")]
        if self.annotation == "validated" and not humains:
            raise ValueError("une ligne validated doit nommer au moins une personne dans annotators")
        return self

    def en_json(self) -> str:
        d = self.model_dump(mode="json")
        d["expected"]["fields"] = self.expected.fields.model_dump(mode="json", exclude_unset=True)
        return json.dumps(d, ensure_ascii=False)


def lire(chemin: Path = GOLDEN) -> list[LigneGolden]:
    return [LigneGolden.model_validate_json(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]


def ecrire(lignes: list[LigneGolden], chemin: Path = GOLDEN) -> None:
    provisoire = chemin.with_suffix(".tmp")     # une interruption ne doit pas perdre les relectures
    provisoire.write_text("".join(l.en_json() + "\n" for l in lignes), encoding="utf-8", newline="\n")
    provisoire.replace(chemin)


def lire_annonces(chemin: Path = ANNONCES) -> dict[UUID, RawAnnouncement]:
    """Vide si le fichier manque : il n'est pas dans le dépôt public (voir outils/reconstruire_annonces.py)."""
    if not chemin.exists():
        return {}
    annonces = (RawAnnouncement.model_validate_json(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip())
    return {a.raw_id: a for a in annonces}


def accord(premieres: list[LigneGolden], secondes: list[LigneGolden]) -> dict[str, Any]:
    """Part des réponses identiques entre deux relectures indépendantes (cahier des charges §13.1)."""
    par_id, egaux, total, desaccords = {l.raw_id: l for l in premieres if l.annotation == "validated"}, 0, 0, []
    communes = [(par_id[s.raw_id], s) for s in secondes if s.raw_id in par_id]
    for a, b in communes:
        paires = [(n, getattr(a.expected, n), getattr(b.expected, n)) for n in ("is_event", "event_type")]
        paires.append(("themes", set(a.expected.themes or []), set(b.expected.themes or [])))
        paires += [(n, getattr(a.expected.fields, n), getattr(b.expected.fields, n))
                   for n in a.expected.fields.model_fields_set & b.expected.fields.model_fields_set]
        for nom, x, y in paires:
            total += 1
            egaux += x == y
            if x != y:
                desaccords.append({"raw_id": str(a.raw_id), "champ": nom, "premier": str(x), "second": str(y)})
    return {"annonces_communes": len(communes), "accord": egaux / total if total else None, "desaccords": desaccords}


def bilan(lignes: list[LigneGolden]) -> dict[str, Any]:
    tags = {t: sum(t in l.difficulty_tags for l in lignes) for t in TAGS_OBLIGATOIRES}
    return {"total": len(lignes), "validated": sum(l.annotation == "validated" for l in lignes),
            "to_review": sum(l.annotation == "to_review" for l in lignes), "tags": tags,
            "tags_manquants": [t for t, n in tags.items() if n == 0]}
