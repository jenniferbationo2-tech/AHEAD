"""
Essai d'intégration : deux VRAIS serveurs qui se parlent par HTTP, comme en production.

    python -m outils.essai_integration            # modèle d'embeddings de modeles.toml
    python -m outils.essai_integration --rapide   # faux embedder, sans téléchargement

Il lance l'exemple de backend et le service IA sur des ports libres, synchronise, interroge le tout en passant par le
backend (comme le fera l'écran de Steve), dépublie un événement, puis arrête les deux serveurs.
"""
import argparse
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx

from ahead.config import RACINE


def port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def attendre(url: str, serveur: subprocess.Popen, delai: float = 110) -> None:
    fin = time.time() + delai
    while time.time() < fin:
        if serveur.poll() is not None:
            raise RuntimeError(f"le serveur s'est arrêté : {url}")
        try:
            httpx.get(url, timeout=2)
            return
        except httpx.HTTPError:
            time.sleep(0.3)
    raise RuntimeError(f"pas de réponse : {url}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rapide", action="store_true")
    rapide = p.parse_args().rapide
    sys.stdout.reconfigure(encoding="utf-8")
    pb, pi = port_libre(), port_libre()
    backend, ia, echecs, serveurs = f"http://127.0.0.1:{pb}", f"http://127.0.0.1:{pi}", [], []

    def verifier(nom, ok, detail=""):
        print(f"  {'PASS' if ok else 'FAIL'}  {nom:58} {detail}")
        if not ok:
            echecs.append(nom)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as dossier:
        env = os.environ | {"AHEAD_INTERNAL_KEY": secrets.token_hex(16), "AHEAD_BACKEND_URL": backend, "AHEAD_SERVICE_URL": ia,
                            "AHEAD_INDEX": dossier, "AHEAD_LLM_REDACTION": "aucun"} | ({"AHEAD_EMBEDDER": "faux"} if rapide else {})
        cle = {"X-Internal-Key": env["AHEAD_INTERNAL_KEY"]}
        try:
            for module, port in (("outils.exemple_backend:app", pb), ("ahead.service:app", pi)):
                serveurs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", module, "--port", str(port), "--log-level", "error"],
                                                 cwd=RACINE, env=env))
            attendre(f"{backend}/docs", serveurs[0])
            attendre(f"{ia}/v1/health", serveurs[1])
            with httpx.Client(timeout=110) as c:
                r = c.post(f"{ia}/v1/rag/index", json={"updated_since": "2000-01-01T00:00:00Z"}, headers=cle).json()
                verifier("Le service IA lit les événements du backend", r.get("indexed", 0) > 0, f"{r.get('indexed')} indexés, {len(r.get('rejected', []))} refusés")
                verifier("Sans la clé interne, le service refuse", c.post(f"{ia}/v1/search", json={"query": "IA"}).status_code == 401, "HTTP 401")
                r = c.get(f"{backend}/api/v1/events", params={"q": "cybersécurité", "limit": 5})
                items = r.json().get("items", [])
                verifier("Écran -> backend -> recherche IA", r.status_code == 200 and bool(items) and "score" not in r.text, items[0]["title"] if items else r.text[:80])
                r = c.post(f"{backend}/api/v1/recommendations/preview", json={"themes": ["ai_ml"], "locations": {"continents": ["europe"]}}).json()
                verifier("Écran -> backend -> recommandations avec raisons", bool(r.get("items")) and all(x["recommendation_reasons"] for x in r["items"]),
                         f"{len(r.get('items', []))} résultats")
                r = c.post(f"{backend}/api/v1/assistant/ask", json={"question": "Quels événements cybersécurité en 2027 ?"}).json()
                verifier("Écran -> backend -> assistant, réponse citée", r.get("found") is True and bool(r.get("citations")), f"{len(r.get('citations', []))} citations")
                r = c.post(f"{backend}/api/v1/recommendations/preview", json={"themes": ["inconnu"]})
                verifier("Une demande invalide reste une erreur 422 lisible", r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR", "HTTP 422")

                cible = items[0]["event_id"]
                c.post(f"{backend}/demo/archiver/{cible}")
                depuis = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 1))
                r = c.post(f"{ia}/v1/rag/index", json={"updated_since": depuis}, headers=cle).json()
                encore = [x["event_id"] for x in c.get(f"{backend}/api/v1/events", params={"q": "cybersécurité", "limit": 50}).json()["items"]]
                verifier("Un événement dépublié disparaît de la recherche", r.get("deleted") == 1 and cible not in encore, items[0]["title"])

                serveurs[1].terminate()
                serveurs[1].wait(10)
                r = c.get(f"{backend}/api/v1/events", params={"q": "IA"})
                verifier("Service IA arrêté : le backend répond 503, sans planter", r.status_code == 503, "HTTP 503")
        finally:
            for s in serveurs:      # seulement les deux serveurs lancés ici
                if s.poll() is None:
                    s.terminate()
                    s.wait(10)
    print(f"\nIntégration : {'PASS' if not echecs else 'FAIL — ' + ', '.join(echecs)}")
    sys.exit(1 if echecs else 0)


if __name__ == "__main__":
    main()
