"""
Lecture des dates écrites en français ou en anglais, sans LLM.

Principe : on ne devine jamais. « 12 décembre » sans année n'est pas une date exploitable,
« mars 2027 » donne une précision au mois, « 03/04/2027 » est ambigu et ignoré.
"""
import re
from dataclasses import dataclass
from datetime import date

from ahead.referentiels import sans_accents

_MOIS = {}
for _i, _noms in enumerate([
        "janvier january janv jan", "fevrier february fevr feb", "mars march mar", "avril april avr apr", "mai may",
        "juin june jun", "juillet july juil jul", "aout august aug", "septembre september sept sep",
        "octobre october oct", "novembre november nov", "decembre december dec"], 1):
    _MOIS.update({n: _i for n in _noms.split()})
_M = r"(?:" + "|".join(sorted(_MOIS, key=len, reverse=True)) + r")\b\.?"
_J = r"\d{1,2}(?:st|nd|rd|th|er)?"
_A = r"20\d{2}"
_SEP = r"\s*(?:-|to|until|through|au|et|and|&)\s*"

# Du plus précis au moins précis : un passage déjà reconnu n'est pas relu par le motif suivant.
_MOTIFS = [
    ("intervalle", rf"(?P<j1>{_J})(?: of)? (?P<m1>{_M}),?(?: (?P<a1>{_A}))?{_SEP}(?P<j2>{_J})(?: of)? (?P<m2>{_M}),? (?P<a2>{_A})"),
    ("intervalle", rf"(?P<m1>{_M}) (?P<j1>{_J}),?(?: (?P<a1>{_A}))?{_SEP}(?P<m2>{_M}) (?P<j2>{_J}),? (?P<a2>{_A})"),
    ("intervalle", rf"(?P<j1>{_J}){_SEP}(?P<j2>{_J})(?: of)? (?P<m2>{_M}),? (?P<a2>{_A})"),
    ("intervalle", rf"(?P<m1>{_M}) (?P<j1>{_J}){_SEP}(?P<j2>{_J}),? (?P<a2>{_A})"),
    ("intervalle", rf"(?P<iso1>{_A}-\d\d-\d\d)(?:\s*(?:-|to|au|/|>)\s*)(?P<iso2>{_A}-\d\d-\d\d)"),
    ("jour", rf"(?P<j1>{_J})(?: of)? (?P<m1>{_M}),? (?P<a1>{_A})"),
    ("jour", rf"(?P<m1>{_M}) (?P<j1>{_J}),? (?P<a1>{_A})"),
    ("jour", rf"(?P<iso1>{_A}-\d\d-\d\d)"),
    ("jour", rf"(?P<n1>\d{{1,2}})[/.](?P<n2>\d{{1,2}})[/.](?P<a1>{_A})"),
    ("trimestre", rf"(?:q(?P<t>[1-4])|(?P<t2>[1-4])(?:er|e|eme) trimestre) (?P<a1>{_A})"),
    ("mois", rf"(?P<m1>{_M}),? (?P<a1>{_A})"),
]
_MOTIFS = [(genre, re.compile(rf"(?<![\w-]){motif}(?![\w])")) for genre, motif in _MOTIFS]


@dataclass(frozen=True)
class DateTrouvee:
    debut: date
    fin: date | None
    precision: str   # day, month, quarter
    extrait: str     # tel qu'écrit dans le texte
    position: int


def _plat(texte: str) -> str:
    """Même longueur que l'original (les positions restent valables), sans accents ni tirets longs."""
    table = {"–": "-", "—": "-", "‑": "-", "\u00a0": " ", "\n": " ", "\t": " "}
    return "".join(table.get(c) or (sans_accents(c)[:1] or " ") for c in texte).lower()


def _jour(x: str) -> int:
    return int(re.match(r"\d+", x).group())


def _mois(x: str) -> int:
    return _MOIS[x.rstrip(".")]


def _lire(genre: str, g: dict) -> tuple[date, date | None, str] | None:
    if g.get("iso1"):
        fin = date.fromisoformat(g["iso2"]) if g.get("iso2") else None
        return date.fromisoformat(g["iso1"]), fin, "day"
    if genre == "intervalle":
        m2, a2 = _mois(g["m2"] or g["m1"]) if g.get("m2") else _mois(g["m1"]), int(g["a2"])
        m1 = _mois(g["m1"]) if g.get("m1") else m2
        a1 = int(g["a1"]) if g.get("a1") else a2 - (m1 > m2)  # 30 décembre - 2 janvier 2027
        return date(a1, m1, _jour(g["j1"])), date(a2, m2, _jour(g["j2"])), "day"
    if genre == "jour" and g.get("n1"):
        a, b = int(g["n1"]), int(g["n2"])
        if (a <= 12) == (b <= 12) and a != b:
            return None  # 03/04 : 3 avril ou 4 mars ? On ne tranche pas.
        jour, mois = (a, b) if b <= 12 else (b, a)
        return date(int(g["a1"]), mois, jour), None, "day"
    if genre == "jour":
        return date(int(g["a1"]), _mois(g["m1"]), _jour(g["j1"])), None, "day"
    if genre == "trimestre":
        return date(int(g["a1"]), 3 * int(g.get("t") or g["t2"]) - 2, 1), None, "quarter"
    return date(int(g["a1"]), _mois(g["m1"]), 1), None, "month"


def trouver_dates(texte: str) -> list[DateTrouvee]:
    plat, trouvees = _plat(texte), []
    for genre, motif in _MOTIFS:
        for m in list(motif.finditer(plat)):
            try:
                lu = _lire(genre, m.groupdict())
            except ValueError:   # 31 février, mois 13...
                lu = None
            if lu:
                trouvees.append(DateTrouvee(*lu, texte[m.start():m.end()], m.start()))
            plat = plat[:m.start()] + "\0" * (m.end() - m.start()) + plat[m.end():]
    return sorted(trouvees, key=lambda d: d.position)


def une_date(texte: str) -> DateTrouvee | None:
    trouvees = trouver_dates(texte)
    return trouvees[0] if len(trouvees) == 1 else None
