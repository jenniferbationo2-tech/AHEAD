# AHEAD — couche IA

AHEAD est une plateforme de veille sur les événements technologiques (conférences, salons,
sommets, forums, congrès scientifiques). Elle ne liste pas tout : elle **trie, vérifie et explique**
quels événements comptent, et pourquoi.

Ce dépôt contient le travail du **pôle IA** : la chaîne qui transforme une
annonce brute en fiche événement fiable, puis la recommandation.

> Principe : **le LLM propose, le code vérifie, l'humain valide.**
> Une information sans preuve dans la source n'est jamais affichée : elle reste « à confirmer ».

---

## Où se situe ce dépôt dans le projet

```
Sources ──► [collecte IA] annonce brute ──► [Jennifer] fiche candidate (C2) ──► [Luc] événement publié (C3)
                                                                                    │
                                       [Jaurès] évaluation, embeddings, RAG ◄───────┤
                                       [Steve] interface web ◄──────────────────────┘
```

> **Note (23 décembre 2026) :** Élie ne fait plus partie du projet. La collecte des annonces
> est désormais assurée directement par le pôle IA via des importateurs dédiés (voir ci-dessous).

| Pôle | Responsable | Ce qu'il livre |
|---|---|---|
| **IA — collecte, qualification et recommandation** | **Jennifer** | Collecte des événements, fiches candidates (C2) et recommandations expliquées (C6) |
| IA — évaluation et RAG | Jaurès | Jeu de référence, rapports qualité (C7), service `/v1/embed`, `/v1/search`, `/v1/ask` |
| Backend | Luc | Base PostgreSQL, API, événements publiés (C3, C5) |
| Frontend / UX | Steve | Interface web |
| Validation et arbitrages | Leonel Djomatchoua | Périmètre, listes fermées, validation des fiches |

Les contrats C1 à C7 sont décrits dans les annexes A et B du cahier des charges (8 novembre 2026).

### Ce que fait la chaîne IA (contrat C2)

1. **Tri** : l'annonce est-elle un événement du périmètre ? (`yes` / `no` / `uncertain`, avec raison)
2. **Extraction** : chaque champ rempli avec `{value, evidence, confidence, method}`.
   Pas de preuve → `value = null`.
3. **Vérification par le code** : formats, fin ≥ début, date future, pays valide, lien qui répond.
4. **Classification** : 1 type et 1 à 3 thèmes d'une liste fermée.
5. **Doublons** : règles (titre normalisé + dates + ville), puis similarité d'embeddings.
6. **Routage** : publication directe si tout est sûr, sinon validation humaine.

---

## État d'avancement (23 décembre 2026)

**Priorité actuelle : enrichissement des données et préparation du service de recommandation.**

| Élément | État |
|---|---|
| Contrats C1, C2 et sous-ensemble C3 en Pydantic (`ahead/contrats.py`), listes fermées (`ahead/enums.py`), schémas JSON générés (`contracts/`) | Fait (v1.0.0), à valider avec Luc ; thèmes à valider par le fondateur |
| Import de 55 conférences réelles (Confs.tech, licence MIT) | Fait (28/11) |
| **Moteur de pertinence v0** (`ahead/recommandation.py`) : contraintes, classement, raisons en mots, élargissement | **Fait (28/11)** |
| Mesure sur 3 profils types | Fait (28/11) : 0 violation, < 1 ms, précision@5 = 0,60 |
| **Collecte WikiCFP** (`outils/importer_wikicfp.py`) : conférences académiques et thématiques mondiales | **Fait (23/12)** : [X] événements, couvrant [X] continents |
| Tests automatiques | 17 tests, tous verts |
| Service appelé par l'API de Luc | **À faire** : format d'appel à fixer avec Luc |
| Recommandation d'action (s'inscrire, proposer une intervention, préparer) | À faire |
| Garde-fous, réduction latence et coût, fiche technique | À faire |
| Similarité sémantique (via `/v1/embed` de Jaurès) | À faire, dès que le service de Jaurès est disponible |
| Collecte événements investissement / VC (Lu.ma ou autre) | À faire |
| Chaîne de qualification C1 → C2 | **En pause**. Base existante : `lecons/demo_extraction.py` |
| Catalogue de référence (`donnees/reference/`) | Ancien format — ne pas construire dessus |

> **[X]** = à remplir avec les chiffres du terminal après avoir lancé `importer_wikicfp`.

### Résultats du moteur de pertinence (28/11, une seule relectrice)

| Profil | Précision@5 |
|---|---|
| Investisseuse IA, Europe | 0,80 |
| Ingénieur sécurité, Afrique (lieu élargi) | 0,80 |
| Étudiante chercheuse, données, en ligne | 0,20 |
| **Moyenne** (seuil MVP : 0,6) | **0,60** |

**Limites connues :**
- Confs.tech seul : orientée développeurs, peu d'événements africains, pas d'investissement.
- WikiCFP (ajouté le 23/12) améliore la couverture académique et géographique ; les événements
  investissement/VC restent sous-représentés (source complémentaire prévue).
- Thèmes attribués par règles (mots du titre), parfois imprécis.
- Mesure encore petite : 3 profils, une seule relectrice.

---

## Les sources de données

Le pôle IA assure désormais sa propre collecte via des importateurs dédiés :

| Script | Source | Thèmes couverts | Résultat | Fréquence recommandée |
|---|---|---|---|---|
| `outils/importer_confs_tech.py` | Confs.tech (GitHub, licence MIT) | Dev, sécu, cloud, IA | 55 événements | Mensuelle (après `git pull`) |
| `outils/importer_dev_events.py` | developers.events (JSON public) | Cloud, IA, sécu, data, tous continents | 305 événements | Mensuelle (1 appel HTTP) |
| `outils/importer_meetup.py` | Meetup.com (scraping Next.js) | VC, startups, fintech, tech | 6 événements | Mensuelle |

> **Note sur WikiCFP :** testé mais abandonné pour la collecte d'événements — WikiCFP retourne
> systématiquement `When = N/A` pour les conférences à venir (les dates ne sont pas encore fixées
> au moment de la soumission du CFP). Utile pour les deadlines CFP, pas pour les dates d'événements.

Les fichiers `.jsonl` sont dans `donnees/evenements/` et sont lus automatiquement par le service
de recommandation et l'outil d'évaluation.

---

## Le moteur de pertinence en bref

Fichier : `ahead/recommandation.py`. Il applique les règles du contrat C6 (Annexe B §8.2).

- **Entrée** : un `Profil` (thèmes, continents, types, formats, tous facultatifs) et la liste des
  événements publiés (`Evenement`).
- **Étape 1, contraintes** : on retire les événements passés, annulés, hors zone (sauf en ligne),
  ou d'un type, d'un format ou de thèmes non demandés.
- **Étape 2, classement** : des points pour chaque thème commun (+3), une date proche
  (+2 sous 60 jours, +1 sous 180 jours), un appel à intervenants bientôt clos (+1), une fiche
  vérifiée (+1). Les poids sont en haut du fichier.
- **Étape 3, raisons** : une phrase par fait vrai (`theme_match`, `location_match`, `date_soon`...).
  **Le score n'est jamais renvoyé**, et il n'y a jamais de pourcentage.
- **Élargissement** : s'il y a moins de 5 résultats, on relâche le lieu, puis le format, le type,
  les thèmes, et on l'indique dans `relaxed_constraints`.

```python
from datetime import date
from ahead.recommandation import Profil, recommander
resultat = recommander(Profil(themes=["ai_ml"], continents=["europe"]), evenements, date.today())
```

---

## Par où reprendre

1. **Installer** l'environnement (section « Installer et lancer ») et lancer les tests.
2. **Collecter les données WikiCFP** : `.venv\Scripts\python.exe -m outils.importer_wikicfp`
   (prend ~5–10 minutes, poli : 1 s entre chaque requête).
3. **Voir le moteur tourner** : `.venv\Scripts\python.exe -m outils.evaluer_recommandation`.
4. **Juger des recommandations** : ouvrir `evaluation/jugements.csv`, mettre 1 (pertinent) ou 0
   dans la colonne « pertinent », enregistrer **en CSV**, relancer le script.
5. **Prochaine tâche** : exposer `recommander()` comme service appelé par l'API de Luc.

Règles à respecter en modifiant le code :
- une liste fermée ou un contrat se modifie dans `ahead/enums.py` ou `ahead/contrats.py`, jamais
  dans `contracts/` ; puis on relance `outils.exporter_contrats` ;
- une modification des listes fermées doit être validée par le fondateur ;
- chaque raison affichée doit correspondre à un fait vérifiable, jamais à un texte inventé ;
- on relance les tests avant chaque envoi sur Git.

---

## Organisation du code

```
ahead-ia/
├── requirements.txt          dépendances Python (dont requests et beautifulsoup4 ajoutés le 23/12)
├── .env.example              modèle du fichier des clés d'API (à copier en .env)
├── contracts/                schémas JSON partagés avec les autres pôles (GÉNÉRÉS, ne pas éditer)
│   ├── raw_announcement.schema.json   C1 : annonce brute
│   ├── event_candidate.schema.json    C2 : fiche candidate (IA -> Luc)
│   └── enums.json                     listes fermées (types, thèmes, statuts...)
├── ahead/
│   ├── contrats.py           source des contrats C1, C2 et du sous-ensemble C3
│   ├── recommandation.py     moteur de pertinence (contrat C6)
│   ├── enums.py              source des listes fermées
│   └── schema.py             ancien format de fiche (provisoire, ne pas construire dessus)
├── tests/                    tests automatiques (pytest)
├── evaluation/
│   ├── profils.yaml          profils types utilisés pour mesurer la recommandation
│   └── jugements.csv         top 5 par profil, noté 1/0 par l'équipe (généré, puis rempli à la main)
├── donnees/evenements/       événements au format C3 (Confs.tech + WikiCFP)
│   ├── confs_tech.jsonl      55 conférences tech (Confs.tech, licence MIT)
│   └── wikicfp.jsonl         conférences académiques et thématiques (WikiCFP) — généré
├── donnees/reference/        catalogue de référence (ancien format, ne pas construire dessus)
├── outils/
│   ├── exporter_contrats.py        régénère contracts/ à partir de ahead/
│   ├── importer_confs_tech.py      importe depuis Confs.tech (GitHub)
│   ├── importer_wikicfp.py         importe depuis WikiCFP (scraping)   ← NOUVEAU
│   ├── evaluer_recommandation.py   mesure le moteur sur les profils types
│   └── verifier_reference.py       vérifie le catalogue de référence
└── lecons/
    └── demo_extraction.py    prototype : extraction avec preuve + vérification (Gemini)
```

Les documents du projet sont dans [`docs/`](docs/) : étude de marché, architecture, cahier des charges, etc.

---

## Installer et lancer

Prérequis : Python 3.12 ou plus récent, Windows (adapter `.venv/bin/python` sous macOS/Linux).

```powershell
cd ahead-ia
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env      # puis coller votre clé API dans .env
```

Une clé gratuite Gemini s'obtient sur Google AI Studio. Le fichier `.env` ne doit **jamais** être
envoyé sur Git (déjà exclu par `.gitignore`).

Toutes les commandes se lancent **depuis le dossier `ahead-ia`** :

```powershell
# Lancer les tests
.venv\Scripts\python.exe -m pytest

# Collecter les conférences WikiCFP (~5-10 min, résultat dans donnees/evenements/wikicfp.jsonl)
.venv\Scripts\python.exe -m outils.importer_wikicfp

# Réimporter Confs.tech (après git clone du dépôt tech-conferences/conference-data)
.venv\Scripts\python.exe -m outils.importer_confs_tech <dossier_du_clone>

# Mesurer le moteur de pertinence (top 5 par profil, violations, temps)
.venv\Scripts\python.exe -m outils.evaluer_recommandation

# Régénérer les schémas JSON après modification de contrats.py ou enums.py
.venv\Scripts\python.exe -m outils.exporter_contrats

# Prototype d'extraction LLM (Gemini)
.venv\Scripts\python.exe lecons\demo_extraction.py
```

Le dossier `.venv` est propre à chaque machine : ne pas le copier, le recréer avec les commandes
ci-dessus.

---

## Choix techniques

- **LLM** : API d'un fournisseur (pas d'entraînement). MVP gratuit : Gemini (Google AI Studio),
  avec Ollama en secours local. Choix final avec M. Leonel.
- **Sorties structurées** : le LLM répond dans un format imposé (Pydantic) ; le code valide tout.
- **Preuve par champ** : chaque valeur extraite est accompagnée de l'extrait du texte source ;
  une valeur sans preuve est refusée par le code.
- **Collecte sans LLM** : les importateurs (Confs.tech, WikiCFP) fonctionnent avec des règles
  explicites (regex sur le titre, table pays→continent). Rapide, traçable, sans coût.
- **Recommandation par règles explicables** : pas d'apprentissage automatique tant qu'il n'y a pas
  de données de comportement. Chaque recommandation s'explique par des faits.
- **Pas de framework IA** (LangChain…) : chaîne courte, chaque étape visible.
  Bibliothèques : Pydantic, google-genai, requests, beautifulsoup4, pytest.
