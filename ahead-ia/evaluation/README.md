# Évaluation (contrat C7)

| Fichier | Contenu | Qui le remplit |
|---|---|---|
| `annonces_c1.jsonl` | 155 pages réelles + 28 entrées de l'annuaire Confs.tech, au format C1 | `outils/collecter_exemples.py` |
| `golden_set.jsonl` | valeurs attendues pour chaque annonce | pré-rempli, **à relire par des humains** |
| `preannotations.json` | étiquettes proposées par une IA et données de l'annuaire | base du pré-remplissage |
| `catalogue_test.jsonl` | 51 événements C3 non vérifiés, figés au 24/12/2026 | `outils/construire_catalogue_test.py` |
| `requetes_recherche.jsonl` | 20 recherches et les fiches attendues | proposées par une IA, à relire |
| `rag_questions.jsonl` | 30 questions et 15 pièges | proposées par une IA, à relire |
| `jugements.csv` | recommandations notées 1 ou 0 | l'équipe |
| `jugements_rag.csv` | réponses de l'assistant, fidèles (1) ou non (0) | l'équipe |
| `profils.yaml` | profils types | l'équipe |
| `rapports/` | rapports qualité | `outils/evaluer.py` |

**Règle :** une ligne `to_review` n'est pas une vérité. Seules les lignes `validated`, signées par une personne, comptent dans les
métriques officielles.

**Droits :** `annonces_c1.jsonl` contient des extraits (3 000 caractères au plus) de pages officielles, e-mails et téléphones masqués.
`robots.txt` a été respecté ; les conditions d'utilisation de chaque site n'ont pas été lues. À garder dans un dépôt privé.
Confs.tech est sous licence MIT. L'agenda developers.events n'a pas été utilisé : son contenu est sous licence CC BY-NC (usage non commercial).
