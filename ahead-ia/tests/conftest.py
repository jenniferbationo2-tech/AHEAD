"""Outils communs aux tests. Aucun test n'utilise Internet, un vrai LLM ou le vrai modèle d'embeddings."""
import socket
import uuid
from datetime import date, datetime, timezone

import pytest

from ahead.contrats import Evenement, RawAnnouncement
from ahead.embeddings import FauxEmbedder
from ahead.qualification.orchestrateur import Chaine

AUJOURD_HUI = date(2026, 12, 1)
MAINTENANT = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
PRESSE = ("The Paris AI Investors Summit returns on 16-17 March 2027 at the Palais des Congrès, Paris. "
          "Two days connecting European VCs with seed-stage AI startups. Early-bird tickets from €290 until 1 March 2027. "
          "Speakers to be announced in January.")
JSONLD = {
    "@type": "Event", "name": "Paris AI Investors Summit 2027", "startDate": "2027-03-16", "endDate": "2027-03-17",
    "url": "https://example-summit.org",
    "location": {"@type": "Place", "name": "Palais des Congrès",
                 "address": {"addressLocality": "Paris", "addressCountry": "FR"}},
    "organizer": {"@type": "Organization", "name": "Example Ventures", "url": "https://example-ventures.com"}}


@pytest.fixture(autouse=True)
def pas_de_reseau(monkeypatch):
    """Toute connexion réseau fait échouer le test (les sockets locales d'asyncio restent permises)."""
    connecter = socket.socket.connect

    def refuser(self, adresse, *a):
        if isinstance(adresse, tuple) and adresse[0] in ("127.0.0.1", "::1"):
            # Ollama écoute ici : un test ne doit jamais l'appeler non plus.
            if adresse[1] != 11434:
                return connecter(self, adresse, *a)
        raise AssertionError(f"accès réseau interdit dans les tests : {adresse}")
    monkeypatch.setattr(socket.socket, "connect", refuser)


def annonce(texte=PRESSE, donnees=None, titre=None, **extra) -> RawAnnouncement:
    base = {"raw_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{texte}{donnees}{titre}")), "source_id": "src_test",
            "source_url": "https://example-summit.org/press", "access_method": "html",
            "collected_at": "2026-11-08T06:02:11Z", "raw_title": titre, "raw_text": texte, "structured_data": donnees,
            "content_hash": "sha256:test", "collector_version": "test@1", "robots_allowed": True}
    return RawAnnouncement.model_validate(base | extra)


def evenement(titre="Paris AI Investors Summit", **extra) -> Evenement:
    base = {"event_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, titre)), "title": titre, "event_type": "summit",
            "event_format": "in_person", "start_date": "2027-03-16", "end_date": "2027-03-17", "city": "Paris",
            "country_code": "FR", "continent": "europe", "themes": ["ai_ml"], "official_url": "https://example-summit.org",
            "sources": [{"source_id": "src_test", "url": "https://example-summit.org/press",
                         "observed_at": "2026-11-08T06:02:11Z", "kind": "official_site"}],
            "updated_at": "2026-11-08T09:40:00Z"}
    return Evenement.model_validate(base | extra)


@pytest.fixture
def chaine():
    return Chaine(embedder=FauxEmbedder(), joindre=lambda url: 200, auto_publication=True,
                  aujourd_hui=lambda: AUJOURD_HUI, maintenant=lambda: MAINTENANT)
