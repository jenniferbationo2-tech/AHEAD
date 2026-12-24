"""Routes HTTP : conformité aux schémas partagés, erreurs, authentification."""
import json
from datetime import date

import jsonschema
import pytest
from conftest import evenement
from fastapi.testclient import TestClient

from ahead.config import RACINE
from ahead.embeddings import FauxEmbedder
from ahead.rag.index import IndexSQLite
from ahead.service import Moteurs, creer_app

JOUR = date(2026, 12, 1)
LOT = [evenement(cfp_deadline="2027-01-10").model_dump(mode="json"),
       evenement("Cyber Africa Forum", continent="africa", country_code="CI", city="Abidjan", themes=["cybersecurity"],
                 registration_deadline="2027-02-01").model_dump(mode="json")]


def conforme(donnees, schema):
    s = json.loads((RACINE / "contracts" / f"{schema}.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(s, format_checker=jsonschema.FormatChecker()).validate(donnees)
    return donnees


@pytest.fixture
def client():
    with TestClient(creer_app(Moteurs(FauxEmbedder(), IndexSQLite(modele="faux"), aujourd_hui=lambda: JOUR)),
                    raise_server_exceptions=False) as c:
        yield c


def poster(client, route, corps, schema=None, statut=200):
    r = client.post(route, json=corps)
    assert r.status_code == statut, r.text
    return conforme(r.json(), schema) if schema else r.json()


def test_health(client):
    r = client.get("/v1/health").json()
    assert r["status"] == "ok" and r["embedding_dim"] == 384 and r["chunks"] == 0


def test_embed(client):
    r = poster(client, "/v1/embed", {"texts": ["a", "b"], "kind": "query"}, "embed_response")
    assert r["dim"] == 384 and [len(v) for v in r["vectors"]] == [384, 384]
    assert sum(x * x for x in r["vectors"][0]) == pytest.approx(1, abs=1e-5)


def test_parcours_complet(client):
    assert poster(client, "/v1/rag/index", {"events": LOT}, "index_response")["indexed"] == 2
    poster(client, "/v1/search", {"query": "forum en Afrique"}, "search_response")
    r = poster(client, "/v1/search", {"query": "cybersécurité", "filters": {"continent": ["africa"]}}, "search_response")
    assert [x["title"] for x in r["results"]] == ["Cyber Africa Forum"]
    r = poster(client, "/v1/ask", {"question": "Quels événements cybersécurité à Abidjan ?"}, "ask_response")
    assert r["found"] and r["citations"][0]["title"] == "Cyber Africa Forum"
    r = poster(client, "/v1/recommend", {"profile": {"themes": ["cybersecurity"], "locations": {"continents": ["africa"]}}, "limit": 1},
               "recommendation_response")
    assert r["items"][0]["actions"][0] == {"code": "register", "deadline": "2027-02-01",
                                          "label": "S'inscrire avant le 1er février 2027, sur le site officiel."}
    assert "score" not in json.dumps(r) and "%" not in json.dumps(r)
    ident = LOT[1]["event_id"]
    assert client.delete(f"/v1/rag/index/{ident}").status_code == 204
    assert client.delete(f"/v1/rag/index/{ident}").status_code == 204
    assert client.get("/v1/health").json()["chunks"] == 1


@pytest.mark.parametrize("route, corps", [
    ("/v1/embed", {"texts": []}), ("/v1/embed", {"texts": ["a"], "kind": "autre"}), ("/v1/search", {"query": ""}),
    ("/v1/search", {"query": "a", "top_k": 999}), ("/v1/search", {"query": "a", "filters": {"themes": ["inconnu"]}}),
    ("/v1/ask", {"question": "x" * 501}), ("/v1/rag/index", {}), ("/v1/recommend", {"profile": {"themes": ["hors_liste"]}}),
    ("/v1/recommend", {"champ_inconnu": 1}),
])
def test_requete_invalide(client, route, corps):
    e = poster(client, route, corps, statut=422)["error"]
    assert e["code"] == "VALIDATION_ERROR" and e["details"] and e["retryable"] is False


def test_json_casse(client):
    r = client.post("/v1/ask", content="{pas du json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_synchro_sans_backend(client):
    assert poster(client, "/v1/rag/index", {"updated_since": "2026-11-08T09:00:00Z"}, statut=503)["error"]["code"] == "BACKEND_NOT_CONFIGURED"


def test_cle_interne():
    app = creer_app(Moteurs(FauxEmbedder(), IndexSQLite(modele="faux"), cle="secret", aujourd_hui=lambda: JOUR))
    with TestClient(app) as c:
        assert c.get("/v1/health").status_code == 200
        assert c.post("/v1/embed", json={"texts": ["a"]}).status_code == 401
        assert c.post("/v1/embed", json={"texts": ["a"]}, headers={"X-Internal-Key": "secret"}).status_code == 200
