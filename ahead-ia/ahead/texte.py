"""Petits outils de texte partagés par la qualification, le RAG et l'évaluation."""
import re
import unicodedata
from datetime import date

from ahead.referentiels import sans_accents

MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
           "septembre", "octobre", "novembre", "décembre"]


def normaliser(texte: str) -> str:
    """Pour comparer une preuve à la source : casse, espaces, apostrophes et tirets unifiés."""
    texte = unicodedata.normalize("NFKC", texte).lower()
    texte = re.sub(r"[’‘`´]", "'", texte)
    texte = re.sub(r"[‐‑‒–—−]", "-", texte)
    return " ".join(texte.split())


def mots(texte: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", sans_accents(texte).lower())


def titre_normalise(titre: str) -> str:
    """Titre sans année, numéro d'édition ni ponctuation : sert à reconnaître une même série."""
    t = " ".join(mots(titre))
    t = re.sub(r"\b(19|20)\d{2}\b", " ", t)
    t = re.sub(r"\b\d+(st|nd|rd|th|e|eme|er|ere)\b( (annual|edition))?", " ", t)
    return " ".join(t.split())


def date_en_lettres(d: date) -> str:
    return f"{'1er' if d.day == 1 else d.day} {MOIS_FR[d.month - 1]} {d.year}"


def periode_en_lettres(debut: date, fin: date | None, precision: str = "day") -> str:
    """« du 16 au 17 mars 2027 », ou « en mars 2027 (jour à confirmer) » : jamais plus précis que la source."""
    if precision == "month":
        return f"en {MOIS_FR[debut.month - 1]} {debut.year} (jour à confirmer)"
    if precision == "quarter":
        return f"au {(debut.month - 1) // 3 + 1}e trimestre {debut.year} (dates à confirmer)"
    if precision in ("year", "unknown"):
        return f"en {debut.year} (dates à confirmer)"
    if fin and fin != debut:
        return f"du {date_en_lettres(debut)} au {date_en_lettres(fin)}"
    return f"le {date_en_lettres(debut)}"
