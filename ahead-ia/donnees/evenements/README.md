# Événements (format C3 simplifié)

| Fichier | Origine | Licence | Importateur |
|---|---|---|---|
| `confs_tech.jsonl` | Confs.tech (`tech-conferences/conference-data`) | MIT — voir `LICENCE_confs_tech.md` | `outils/importer_confs_tech.py` |
| `fru_dev.jsonl` | [events.fru.dev](https://events.fru.dev) | CC BY 4.0 — voir `LICENCE_fru_dev.md` | `outils/importer_fru_dev.py` |
| `elie.jsonl` | collecte d'Élie | à compléter | — |

Sources provisoires en attendant les collectes d'Élie. Un annuaire n'est pas la source
officielle : tous les événements importés sont `unverified` (Annexe A §1).

Après un import : `python -m outils.synchroniser` met à jour le service.
