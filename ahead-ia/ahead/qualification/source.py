"""
La source d'une fiche, et le contrôle de preuve.

Règle : une valeur n'est gardée que si son extrait (`evidence`) existe RÉELLEMENT dans l'annonce.
"""
import json
from typing import Any

from ahead.contrats import Champ, Fields, RawAnnouncement
from ahead.texte import normaliser


def extrait_json(cle: str, valeur: Any) -> str:
    """Preuve tirée de données structurées, telle qu'elle apparaît dans le JSON : "startDate": "2027-03-16"."""
    return json.dumps({cle: valeur}, ensure_ascii=False)[1:-1]


class SourceAnnonce:
    def __init__(self, raw: RawAnnouncement):
        self.raw = raw
        self.titre = (raw.raw_title or "").strip()
        self.corps = raw.raw_text or ""
        self.texte = f"{self.titre}\n{self.corps}".strip()
        self.donnees = raw.structured_data or {}
        self.url = str(raw.canonical_url or raw.source_url)
        parties = [self.texte, json.dumps(self.donnees, ensure_ascii=False), str(raw.source_url), self.url]
        self._normalisees = [normaliser(p) for p in parties]

    def contient(self, preuve: str | None) -> bool:
        cherche = normaliser(preuve or "")
        return bool(cherche) and any(cherche in p for p in self._normalisees)


def retirer_sans_preuve(champs: Fields, source: SourceAnnonce) -> tuple[Fields, list[str]]:
    """Vide tout champ dont la preuve est introuvable dans la source. Renvoie aussi les noms retirés."""
    retires, gardes = [], {}
    for nom in Fields.model_fields:
        champ = getattr(champs, nom)
        if champ.value is not None and not source.contient(champ.evidence):
            retires.append(nom)
            champ = type(champ)()
        gardes[nom] = champ
    return Fields(**gardes), retires


def champ(valeur, preuve: str, confiance: float, methode: str) -> Champ:
    return Champ(value=valeur, evidence=preuve, confidence=confiance, method=methode)
