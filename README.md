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
Sources ──► [Élie] annonce brute (C1) ──► [Jennifer] fiche candidate (C2) ──► [Luc] événement publié (C3)
                                                                                 │
                                    [Jaurès] évaluation, embeddings, RAG ◄───────┤
                                    [Steve] interface web ◄──────────────────────┘
```

| Pôle | Responsable | Ce qu'il livre |
|---|---|---|
| Données (collecte) | Élie | Annonces brutes avec provenance (**contrat C1**) |
| **IA — qualification et recommandation** | **Jennifer** | **Fiches candidates (C2)** et recommandations expliquées (C6) |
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

## État d'avancement (24 décembre 2026)

Le code des deux parties IA (Jennifer et Jaurès) est écrit et testé. **Sa qualité n'est pas encore prouvée** : le jeu de
référence est pré-rempli par une IA et attend une relecture humaine.

Preuves, sorties réelles et limites : **[docs/TESTS_ET_PREUVES.md](docs/TESTS_ET_PREUVES.md)**.

| Élément | État |
|---|---|
| Contrats C1 à C4 et C6 en Pydantic, schémas JSON générés | Fait ; C3, C4 et C6 à valider avec Luc |
| Qualification C1 → C2 (`ahead/qualification/`) | Fait ; publication directe désactivée par défaut |
| Recommandation avec raisons et actions (`ahead/recommandation.py`) | Fait ; précision@5 à rejuger, 11 lignes |
| Embeddings, index, recherche, assistant (`ahead/rag/`) | Fait ; fidélité à juger, 30 réponses |
| Service HTTP (`ahead/service.py`) | Fait ; pas encore branché au backend de Luc |
| Jeu de référence | 183 annonces pré-remplies, **0 relue** |
| Rapport qualité C7 (`outils/evaluer.py`) | Fait ; décision actuelle « no go », car non mesuré |
| « Pourquoi c'est important » (EF-12), lecture de PDF et d'images | Non fait |

**Ce qui attend une personne**

- Relire le jeu de référence, les recommandations et les réponses de l'assistant.
- Décision du fondateur : 66 des 99 conférences à venir de Confs.tech n'entrent dans aucun des 20 thèmes. Faut-il un thème
  « Développement logiciel » ?
- Luc : confirmer le format de `GET /internal/events` et les champs ajoutés à C6.

**Données :** `donnees/evenements/` contient 33 conférences de Confs.tech, dont aucune en Afrique. L'unique événement africain de l'import
précédent (AICD Summit, Tunis) est passé. Le catalogue de test ajoute deux événements en Afrique du Sud, lus sur leurs sites officiels.

---

## Le moteur de pertinence en bref

Fichier : `ahead-ia/ahead/recommandation.py`. Il applique les règles du contrat C6 (Annexe B §8.2).

- **Entrée** : un `Profil` (thèmes, continents, types, formats, tous facultatifs) et la liste des
  événements publiés (`Evenement`).
- **Étape 1, contraintes** : on retire les événements passés, annulés, hors zone (sauf en ligne),
  ou d'un type, d'un format ou de thèmes non demandés.
- **Étape 2, classement** : des points pour chaque thème commun (+3), une date proche
  (+2 sous 60 jours, +1 sous 180 jours), un appel à intervenants bientôt clos (+1), une fiche
  vérifiée (+1), et la proximité de sens avec le profil (de 0 à 2). Les poids sont en haut du fichier.
- **Étape 3, raisons** : une phrase par fait vrai (`theme_match`, `location_match`, `date_soon`...).
  **Le score n'est jamais renvoyé**, et il n'y a jamais de pourcentage.
- **Élargissement** : s'il y a moins de 5 résultats, on relâche le lieu, puis le format, le type,
  les thèmes, et on l'indique dans `relaxed_constraints` si un résultat affiché en dépend.
- **Actions** : s'inscrire, proposer une intervention ou se préparer, avec une date limite seulement si la fiche la donne.

```python
from datetime import date
from ahead.recommandation import Profil, recommander
resultat = recommander(Profil(themes=["ai_ml"], continents=["europe"]), evenements, date.today())
```

---

## Par où reprendre

1. **Installer** (section « Installer et lancer »), puis `python -m outils.verifier_tout`.
2. **Voir la chaîne tourner** : `python -m outils.demo_bout_en_bout`.
3. **Relire le jeu de référence** : `python -m outils.valider_golden --nom <prénom>`. C'est la priorité : sans elle, aucune
   métrique officielle n'existe.
4. **Juger** les recommandations (`evaluation/jugements.csv`) et les réponses de l'assistant (`evaluation/jugements_rag.csv`).
5. **Relancer** `python -m outils.evaluer` et corriger les erreurs les plus fréquentes du rapport.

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
├── ahead/
│   ├── contrats.py, enums.py   source unique des contrats et des listes fermées
│   ├── llm.py                  seul accès à un LLM : Gemini, Ollama en secours, faux LLM pour les tests
│   ├── embeddings.py           multilingual-e5-small, et un faux embedder pour les tests
│   ├── qualification/          C1 -> C2 : tri, extraction, vérification, thèmes, doublons, routage
│   ├── recommandation.py       moteur de pertinence et actions (C6)
│   ├── rag/                    document, index, synchronisation, recherche, assistant (C4)
│   ├── evaluation/             jeu de référence, métriques, rapport (C7)
│   └── service.py              routes HTTP /v1/...
├── contracts/                  schémas JSON partagés (GÉNÉRÉS, ne pas éditer à la main)
├── samples/                    exemples d'échanges conformes (raw, candidates, api)
├── evaluation/                 jeux de test, jugements et rapports (voir son README)
├── donnees/evenements/         conférences de Confs.tech, licence MIT
├── outils/                     commandes à lancer avec python -m outils.<nom>
├── tests/                      tests automatiques, sans Internet ni vrai LLM
├── lecons/                     prototype d'extraction d'octobre
└── archives/ancien_format/     ancien format de fiche, gardé pour mémoire
```

Les documents du projet sont rangés dans [`docs/`](docs/) : étude de marché (`AHEAD.pdf`),
propositions de fonctionnalités (`AHEAD2.pdf`), architecture globale
(`Ahead_architecture_proposition.pdf`), synthèse des échanges, schéma de la couche IA
(`architecture-couche-ia.html`, `Couche IA d'AHEAD.pdf`), cahier des charges
(`AHEAD_Cahier_des_charges.pdf`), pistes de mascotte.

---

## Installer et lancer

Prérequis : Python 3.12 et environ 2 Go de disque. Les étapes pour Linux et macOS sont dans
[docs/TESTS_ET_PREUVES.md](docs/TESTS_ET_PREUVES.md#1-installer).

```powershell
cd ahead-ia
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env      # tout est facultatif : la chaîne tourne sans clé
.venv\Scripts\Activate.ps1
```

Le fichier `.env` ne doit **jamais** être envoyé sur Git (il est déjà exclu par `.gitignore`).

| Commande (depuis `ahead-ia`) | Rôle |
|---|---|
| `python -m outils.verifier_tout` | tout vérifier, avec un tableau PASS / FAIL |
| `python -m outils.demo_bout_en_bout` | démonstration complète |
| `python -m outils.qualifier annonce.json` | une annonce C1 → une fiche C2 |
| `python -m uvicorn ahead.service:app --port 8001` | lancer le service HTTP |
| `python -m outils.evaluer` | rapport qualité C7 |
| `python -m outils.valider_golden --nom <prénom>` | relire le jeu de référence |
| `python -m outils.evaluer_recommandation` | top 5 par profil, à juger |
| `python -m outils.preparer_jugements_rag` | réponses de l'assistant, à juger |
| `python -m outils.exporter_contrats` | régénérer `contracts/` |
| `python -m outils.importer_confs_tech <clone>` | réimporter Confs.tech |
| `python -m pytest -n 4` | les tests seuls |

Le dossier `.venv` est propre à chaque ordinateur : ne pas le copier d'une machine à l'autre,
le recréer avec les commandes ci-dessus.

---

## Choix techniques

- **LLM** : on utilise l'API d'un fournisseur plutôt qu'entraîner un modèle. Le MVP doit rester
  gratuit : Gemini (offre gratuite de Google AI Studio) si une clé existe, sinon un modèle local
  (Ollama). La chaîne fonctionne aussi sans aucun LLM. Le choix final sera fait avec M. Leonel.
- **Sorties structurées** : le LLM doit répondre dans un format imposé (modèles Pydantic) ;
  le code valide tout ce qui sort.
- **Preuve par champ** : chaque valeur extraite est accompagnée de l'extrait du texte qui la justifie ;
  le code vérifie que cet extrait existe bien dans l'annonce.
- **Recommandation par règles explicables** : pas d'apprentissage automatique tant qu'il n'y a pas
  d'utilisateurs (aucune donnée de comportement à apprendre). Chaque recommandation s'explique
  par des faits. La similarité sémantique départage les événements, sans jamais dépasser un thème commun.
- **Pas de framework d'IA** (LangChain…) : la chaîne est courte et chaque étape doit rester visible.
  Bibliothèques utilisées : Pydantic (contrats), FastAPI (service), sentence-transformers (embeddings), google-genai (Gemini), pytest (tests).
- **Index local** : SQLite et numpy, derrière une interface qui permettra de passer à pgvector.
- **Données de test** : Confs.tech (licence MIT, voir `donnees/evenements/`), en attendant les
  collectes du pôle Données.

