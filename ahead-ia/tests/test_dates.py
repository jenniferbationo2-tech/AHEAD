"""Lecture des dates en texte libre."""
from datetime import date

import pytest

from ahead.qualification.dates import trouver_dates

D = date


@pytest.mark.parametrize("texte, debut, fin, precision", [
    ("returns on 16-17 March 2027 at", D(2027, 3, 16), D(2027, 3, 17), "day"),
    ("March 16–17, 2027", D(2027, 3, 16), D(2027, 3, 17), "day"),
    ("du 8 au 10 avril 2027", D(2027, 4, 8), D(2027, 4, 10), "day"),
    ("30 November - 4 December 2026", D(2026, 11, 30), D(2026, 12, 4), "day"),
    ("December 30 to January 2, 2027", D(2026, 12, 30), D(2027, 1, 2), "day"),
    ("le 1er février 2027", D(2027, 2, 1), None, "day"),
    ("Sept. 5, 2027", D(2027, 9, 5), None, "day"),
    ("2027-03-16", D(2027, 3, 16), None, "day"),
    ("16/03/2027", D(2027, 3, 16), None, "day"),
    ("prévu en mars 2027", D(2027, 3, 1), None, "month"),
    ("Q2 2027", D(2027, 4, 1), None, "quarter"),
])
def test_formats_reconnus(texte, debut, fin, precision):
    [d] = trouver_dates(texte)
    assert (d.debut, d.fin, d.precision) == (debut, fin, precision)
    assert d.extrait in texte


@pytest.mark.parametrize("texte", [
    "le 12 décembre",      # pas d'année : on ne la devine pas
    "03/04/2027",          # 3 avril ou 4 mars ?
    "31 February 2027",    # n'existe pas
    "version 2027",
])
def test_jamais_devine(texte):
    assert [d for d in trouver_dates(texte) if d.precision == "day"] == []
