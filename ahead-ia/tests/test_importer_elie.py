"""Tests de l'adaptateur des annonces d'Élie (données copiées de ses exemples réels)."""
from datetime import date

from outils.importer_elie import convertir, jour, lire_developers_events, lire_jsonld, lire_openagenda


def test_timestamp_en_millisecondes():
    assert jour(1795132800000) == date(2026, 11, 20)
    assert jour("2026-11-26T12:30:00.000Z") == date(2026, 11, 26)


def test_developers_events():
    c = lire_developers_events({
        "name": "PyCon Wroclaw 2026", "date": [1795132800000, 1795219200000],
        "hyperlink": "https://www.pyconwroclaw.com", "location": "Wroclaw (Poland)",
        "city": "Wroclaw", "country": "Poland", "cfp": {"untilDate": 1790812800000},
        "tags": [{"key": "topic", "value": "security"}, {"key": "language", "value": "polish"}]})
    assert c["pays"] == "Poland" and c["langues"] == ["pl"] and c["tags"] == ["security"]
    assert c["debut"] < c["fin"]


def test_jsonld_lieu_en_texte():
    c = lire_jsonld({"name": "MWC Barcelona", "url": "https://www.mwcbarcelona.com/",
                     "startDate": "2027-03-01", "location": {"name": "Fira Gran Via, Barcelona, Spain"}})
    assert (c["ville"], c["pays"]) == ("Barcelona", "Spain")


def test_openagenda_vers_evenement():
    c = lire_openagenda({"title": {"fr": "Meet your VC #6"}, "canonicalUrl": "https://openagenda.com/x",
                         "timings": [{"start": "2027-01-26T12:30:00Z", "end": "2027-01-26T16:00:00Z"}],
                         "location": {"city": "Lyon"}, "attendanceMode": 1})
    annonce = {"source_id": "src_openagenda_tech_fr", "source_kind": "community_agenda",
               "source_url": "https://openagenda.com/", "collected_at": "2026-11-21T20:00:00Z"}
    e = convertir(annonce, c)
    assert e.country_code == "FR" and e.continent == "europe"
    assert e.themes == ["venture_capital"]          # « VC » reconnu
    assert e.verification_status == "unverified"
