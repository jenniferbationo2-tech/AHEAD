"""
Synchronisation C4 : apporter à l'index les événements modifiés depuis la dernière fois.

    python -m outils.synchroniser                 # une fois
    python -m outils.synchroniser --boucle 15     # toutes les 15 minutes (Annexe B §6)
    python -m outils.synchroniser --tout          # reconstruction complète

Le programme demande au SERVICE déjà lancé (AHEAD_SERVICE_URL, défaut http://localhost:8001) de tirer les changements
chez Luc (AHEAD_BACKEND_URL). Sans backend configuré, le service relit donnees/evenements/.
La date de départ n'avance qu'après un succès : une panne ne fait perdre aucun événement.
"""
import argparse
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx

from ahead.config import RACINE, charger_env, reglage

ETAT = RACINE / "donnees" / "index" / "derniere_synchro.txt"
RECOUVREMENT = timedelta(minutes=5)     # horloges décalées : on relit un peu, l'indexation est idempotente


def synchroniser(client: httpx.Client, tout: bool = False, etat=ETAT, maintenant=lambda: datetime.now(timezone.utc)) -> dict:
    debut = maintenant()
    if reglage("AHEAD_BACKEND_URL"):
        depuis = datetime(2000, 1, 1, tzinfo=timezone.utc)
        if etat.exists() and not tout:
            depuis = datetime.fromisoformat(etat.read_text(encoding="utf-8").strip()) - RECOUVREMENT
        r = client.post("/v1/rag/index", json={"updated_since": depuis.isoformat()})
    else:
        r = client.post("/v1/reload")
    r.raise_for_status()
    etat.parent.mkdir(parents=True, exist_ok=True)
    etat.write_text(debut.isoformat(), encoding="utf-8")
    return r.json()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--boucle", type=float, metavar="MINUTES")
    p.add_argument("--tout", action="store_true")
    a = p.parse_args()
    charger_env()
    cle = reglage("AHEAD_INTERNAL_KEY")
    with httpx.Client(base_url=reglage("AHEAD_SERVICE_URL", "http://localhost:8001"), timeout=300,
                      headers={"X-Internal-Key": cle} if cle else {}) as client:
        while True:
            try:
                r = synchroniser(client, a.tout)
                print(f"{datetime.now():%H:%M} reçus {r['received']}, indexés {r['indexed']}, inchangés {r['unchanged']}, "
                      f"supprimés {r['deleted']}, refusés {len(r['rejected'])}, total {r['chunks_total']}", flush=True)
                for refus in r["rejected"]:
                    print(f"   refusé {refus['event_id']} : {refus['reason']}")
                ok = True
            except httpx.HTTPError as e:
                ok = False
                print(f"{datetime.now():%H:%M} échec, nouvel essai au prochain passage : {type(e).__name__} {e}", flush=True)
            if not a.boucle:
                sys.exit(0 if ok else 1)
            a.tout = False
            time.sleep(a.boucle * 60)


if __name__ == "__main__":
    main()
