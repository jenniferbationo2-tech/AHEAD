"""
Génère les fichiers partagés avec les autres pôles à partir des classes Python :
    contracts/raw_announcement.schema.json   (C1)
    contracts/event_candidate.schema.json    (C2)
    contracts/enums.json                     (listes fermées)

Lancer depuis ahead-ia :
    .venv\\Scripts\\python.exe -m outils.exporter_contrats
"""
import json
from pathlib import Path

from ahead.contrats import EventCandidate, RawAnnouncement
from ahead.enums import en_json

DOSSIER = Path(__file__).resolve().parent.parent / "contracts"


def ecrire(nom, contenu):
    chemin = DOSSIER / nom
    chemin.write_text(json.dumps(contenu, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("écrit :", chemin.relative_to(DOSSIER.parent))


def main():
    DOSSIER.mkdir(exist_ok=True)
    ecrire("raw_announcement.schema.json", RawAnnouncement.model_json_schema())
    ecrire("event_candidate.schema.json", EventCandidate.model_json_schema())
    ecrire("enums.json", en_json())


if __name__ == "__main__":
    main()
