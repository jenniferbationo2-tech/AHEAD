# AHEAD — couche IA

AHEAD trouve, vérifie et recommande des événements technologiques, et explique pourquoi ils comptent.
Ce dépôt contient le travail du **pôle IA** (Jennifer et Jaurès).

> **Le LLM propose, le code vérifie, l'humain valide.** Une information sans preuve dans la source n'est jamais affichée.

**Sommaire** : [1. Installer](#1-installer) · [2. Tester](#2-tester) · [3. Choisir ses modèles](#3-choisir-ses-modèles) ·
[4. Intégrer dans le projet](#4-intégrer-dans-le-projet) · [5. Qui fait quoi](#5-qui-fait-quoi) · [6. Où en est-on](#6-où-en-est-on) ·
[7. Organisation du code](#7-organisation-du-code)

---

## 1. Installer

Il faut **Python 3.12**, environ 2 Go de disque et Internet pour la première fois. Aucune clé d'API n'est nécessaire.

**Windows (PowerShell)**

```powershell
git clone https://github.com/jenniferbationo2-tech/AHEAD.git
cd AHEAD
git checkout jaures/evaluation-rag        # inutile une fois la branche fusionnée dans main
cd ahead-ia
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\Activate.ps1
copy .env.example .env
```

**Linux / macOS**

```bash
git clone https://github.com/jenniferbationo2-tech/AHEAD.git
cd AHEAD && git checkout jaures/evaluation-rag && cd ahead-ia
python3.12 -m venv .venv && source .venv/bin/activate
pip install --upgrade pip
pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu    # Linux : évite la version GPU, très lourde
pip install -r requirements.txt
cp .env.example .env
```

Toutes les commandes suivantes se lancent depuis `ahead-ia`, environnement activé.

| Problème | Solution |
|---|---|
| `CERTIFICATE_VERIFY_FAILED` pendant l'installation | Un antivirus (Avast...) remplace les certificats et le `pip` livré avec Python ne le sait pas. Voir juste en dessous. |
| `Activate.ps1` est bloqué | `Set-ExecutionPolicy -Scope Process RemoteSigned`, ou écrire `.venv\Scripts\python.exe` à la place de `python`. |
| Accents illisibles dans le terminal | `$env:PYTHONIOENCODING="utf-8"` |

**Certificats refusés sous Windows :** installer un `pip` récent avec le programme officiel, puis reprendre à `pip install -r requirements.txt`.
La vérification des certificats reste active ; ne la désactivez pas.

```powershell
curl.exe -L https://bootstrap.pypa.io/get-pip.py -o get-pip.py
.venv\Scripts\python.exe get-pip.py
del get-pip.py
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

---

## 2. Tester

### Étape 1 : tout d'un coup

```
python -m outils.verifier_tout --rapide     # sans modèle ni Internet : le code marche-t-il ?
python -m outils.verifier_tout              # avec le vrai modèle d'embeddings, téléchargé la première fois
```

**Ce que vous devez voir :** sept lignes `PASS`, puis `RÉSULTAT : PASS`. En cas de `FAIL`, l'erreur s'affiche juste en dessous.

Un second tableau compare la **qualité** aux seuils du cahier des charges. Il affiche « non mesuré » tant que personne n'a relu le jeu de
référence. C'est normal : un `PASS` prouve que le code marche, pas que ses résultats sont assez bons.

### Étape 2 : voir la chaîne travailler

```
python -m outils.demo_bout_en_bout
```

Une annonce brute devient une fiche avec ses preuves, puis elle est publiée, indexée, retrouvée par une recherche, citée par l'assistant et recommandée.
**Ce que vous devez voir :** la dernière ligne commence par « Démonstration terminée ».

### Étape 3 : essayer à la main

Lancer le service, puis ouvrir **http://localhost:8001/docs** : chaque route a un bouton « Try it out ».

```
python -m uvicorn ahead.service:app --port 8001
```

Au premier lancement, il charge les événements de `donnees/evenements/`. Exemples à coller dans `/docs` :

| Route | Corps à essayer | Ce que vous devez voir |
|---|---|---|
| `POST /v1/embed` | `{"texts": ["Sommet IA à Dakar"], "kind": "query"}` | un vecteur de 384 nombres |
| `POST /v1/search` | `{"query": "blockchain et fintech en Asie", "top_k": 3}` | Singapore FinTech Festival en tête |
| `POST /v1/ask` | `{"question": "Quels événements cybersécurité en Allemagne ?"}` | une réponse avec ses fiches citées |
| `POST /v1/ask` | `{"question": "Quel temps fera-t-il demain ?"}` | « Je ne trouve pas cela dans AHEAD. » |
| `POST /v1/recommend` | `{"profile": {"themes": ["ai_ml"], "locations": {"continents": ["europe"]}}, "limit": 3}` | trois événements, avec raisons et actions |

### Étape 4 : tester une partie précise

| Je veux vérifier... | Commande |
|---|---|
| l'embedding et le RAG (index, recherche, réponses, refus) | `python -m pytest tests/test_rag.py` |
| les routes HTTP | `python -m pytest tests/test_service.py` |
| le choix des modèles | `python -m pytest tests/test_modeles.py` |
| un **vrai** modèle, chronométré | `python -m outils.modeles tester` |
| l'extraction, les preuves, les doublons, l'injection de prompt | `python -m pytest tests/test_qualification.py` |
| la recommandation | `python -m pytest tests/test_recommandation.py` |
| les métriques et le jeu de référence | `python -m pytest tests/test_evaluation.py` |
| les échanges entre deux serveurs | `python -m outils.essai_integration` |
| une annonce à moi | `python -m outils.qualifier mon_annonce.json` |

Aucun test automatique n'utilise Internet ni un vrai LLM. GitHub les relance à chaque envoi (`.github/workflows/tests.yml`).

### Étape 5 : mesurer la qualité

```
python -m outils.reconstruire_annonces                  # une fois : relit les pages du jeu de référence
python -m outils.valider_golden --nom <prénom>          # un humain relit les réponses attendues
python -m outils.evaluer                                # rapport dans evaluation/rapports/
```

Il reste aussi à noter 1 ou 0 dans `evaluation/jugements.csv` (recommandations) et `evaluation/jugements_rag.csv` (réponses de l'assistant).

Les sorties réelles, la matrice des exigences et les limites sont dans **[docs/TESTS_ET_PREUVES.md](docs/TESTS_ET_PREUVES.md)**.

---

## 3. Choisir ses modèles

Aucun modèle n'est imposé. Tout se règle dans **[`ahead-ia/modeles.toml`](ahead-ia/modeles.toml)**, sans toucher au code, avec un modèle différent par tâche.

| Tâche | Ce qu'elle fait | Réglage livré |
|---|---|---|
| `tri` | est-ce un événement ? | Gemini si une clé existe, sinon Ollama |
| `extraction` | formaliser un texte libre en champs, avec preuves | Gemini si une clé existe, sinon Ollama |
| `resume` | « pourquoi c'est important » | désactivé |
| `redaction` | rédiger les réponses de l'assistant (RAG) | Gemini si une clé existe, sinon phrases assemblées par le code |
| `embeddings` | recherche, doublons, recommandation | `multilingual-e5-small`, en local |

```
python -m outils.modeles                                             # qui fait quoi, et est-ce prêt ?
python -m outils.modeles choisir extraction ollama:llama3.1          # changer une tâche
python -m outils.modeles choisir redaction groq:llama-3.3-70b-versatile ollama:llama3.1    # le second sert de secours
python -m outils.modeles choisir tri aucun                           # sans LLM : les règles du code suffisent
python -m outils.modeles choisir embeddings ollama:nomic-embed-text
python -m outils.modeles tester                                      # vérifier que le nouveau modèle répond
python -m outils.modeles reinitialiser extraction                    # revenir au réglage de l'équipe
```

- **Pour vous seul :** `choisir` écrit dans `.env`. **Pour toute l'équipe :** modifier `modeles.toml`. Dans les deux cas, relancer le service.
- **Clés d'API :** dans `.env`, jamais dans `modeles.toml`. Sans clé, un fournisseur est simplement ignoré.
- **Fournisseurs prévus :** Gemini, Ollama, Groq, Mistral, OpenAI, OpenRouter, LM Studio. Pour tout autre service compatible avec l'API d'OpenAI, ajouter
  trois lignes `[fournisseurs.xxx]`.
- **Contexte donné au LLM** (longueur du texte, nombre de fiches, température, délai) : section `[contexte]` du même fichier.
- **Changer d'embeddings** crée un nouvel index, rempli tout seul. L'ancien est gardé : revenir en arrière est immédiat.

**Avant d'adopter un modèle, le mesurer :** `python -m outils.comparer_embeddings` pour les embeddings, `python -m outils.evaluer --llm` pour les LLM.

| Modèle | Recherche complète, Recall@10 | Vecteurs seuls, Recall@10 | Vecteurs seuls, rang moyen (MRR) |
|---|---|---|---|
| `local:intfloat/multilingual-e5-small` | 0,975 | 0,900 | 0,873 |
| `ollama:all-minilm` | 0,975 | 0,725 | 0,623 |
| `local:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 0,963 | 0,875 | 0,812 |

Résultat indicatif sur 20 requêtes : `e5-small` est le meilleur quand les vecteurs travaillent seuls, donc on le garde.

**Vie privée :** avec un fournisseur en ligne, le texte des annonces et les questions lui sont envoyés. Avec Ollama ou un modèle local, rien ne sort de l'ordinateur.

---

## 4. Intégrer dans le projet

Le pôle IA est un **service à part**, que seul le backend appelle. L'écran ne lui parle jamais directement.

```
 Importateurs (Jennifer)                                       Écran (Steve)
        │ annonces, événements                                      │  /api/v1/...
        ▼                                                           ▼
 Qualification C1 → C2  ───── fiches candidates ─────►   Backend + PostgreSQL (Luc)
        ▲                                                   │   ▲              │
        │ modèles choisis dans modeles.toml                 │   │              │ /v1/search  /v1/ask  /v1/recommend
        │                                /internal/events   │   │ réponses     ▼
        └──────────────  SERVICE IA (ce dépôt)  ◄───────────┘   └──────  embeddings · RAG · recommandation
                                   ▲
                          Évaluation C7 (Jaurès) : jeu de référence, rapports
```

### Étape 1 : lancer le service IA à côté du backend

```
AHEAD_BACKEND_URL=http://adresse-du-backend:8000      # dans .env du service IA
AHEAD_INTERNAL_KEY=<le même secret des deux côtés>
python -m uvicorn ahead.service:app --host 0.0.0.0 --port 8001
```

Sans `AHEAD_BACKEND_URL`, le service utilise les fichiers de `donnees/evenements/` : l'intégration peut commencer avant que la base soit prête.

### Étape 2 : le backend expose ses événements (une route)

`GET /internal/events?updated_since=<date>&limit=200&cursor=...` renvoie `{"items": [...], "next_cursor": null}`, au format
[`contracts/event.schema.json`](ahead-ia/contracts/event.schema.json). Il faut inclure les événements **archivés**, sinon ils restent dans la recherche.
Puis, à côté du service :

```
python -m outils.synchroniser --boucle 15       # toutes les 15 minutes
```

### Étape 3 : le backend relaie trois appels

| Écran | Route du backend | Appelle | À faire côté backend |
|---|---|---|---|
| Catalogue, recherche | `GET /api/v1/events?q=` | `POST /v1/search` | relire les fiches en base ; ne pas transmettre `score` |
| « Pour vous » | `POST /api/v1/recommendations/preview` | `POST /v1/recommend` | joindre `reasons` et `actions` à chaque fiche |
| Assistant | `POST /api/v1/assistant/ask` | `POST /v1/ask` | afficher `citations` et signaler `unverified_cited` |

**Le code complet à copier est dans [`outils/exemple_backend.py`](ahead-ia/outils/exemple_backend.py)** : environ 60 lignes utiles, avec la clé, les erreurs et la panne du service.

### Étape 4 : les nouvelles annonces deviennent des fiches

```
python -m outils.qualifier annonces.jsonl --sortie fiches.jsonl --catalogue evenements_publies.jsonl
```

Le backend range ces fiches C2 dans sa file de validation. Rien n'est publié sans un humain, sauf avec `--auto-publication`.
Les décisions des validateurs reviennent enrichir le jeu de référence avec `python -m outils.importer_decisions`.

### Étape 5 : prouver que l'intégration marche

```
python -m outils.essai_integration
```

Cette commande lance un vrai backend d'exemple et le vrai service, puis vérifie huit échanges : synchronisation, clé refusée, recherche, recommandation, assistant,
demande invalide, dépublication, panne du service. Une fois le vrai backend prêt, rejouer les mêmes appels sur son adresse.

### Règles entre les pôles

- Les formats sont dans [`contracts/`](ahead-ia/contracts/) (générés) et les exemples dans [`samples/`](ahead-ia/samples/).
- Un contrat se change dans `ahead/contrats.py`, puis `python -m outils.exporter_contrats`, avec l'accord de Luc.
- Une liste fermée (thèmes, types) se change avec l'accord du fondateur.
- Lancer `python -m outils.verifier_tout --rapide` avant chaque envoi sur Git.

**Service unique :** `ahead-ia/ahead/service.py` (`python -m uvicorn ahead.service:app --port 8001`) est le seul service HTTP du pôle IA ;
il suit le contrat C6 de l'Annexe B et contient aussi le RAG. **À fixer avec Luc :** le format d'appel
[`contracts/recommendation_request.schema.json`](ahead-ia/contracts/recommendation_request.schema.json) et la route `/internal/events`.

---

## 5. Qui fait quoi

| Pôle | Responsable | Livre |
|---|---|---|
| IA : collecte, qualification, recommandation | **Jennifer** | importateurs, fiches C2, recommandations C6 |
| IA : évaluation, embeddings, RAG | **Jaurès** | jeu de référence, rapports C7, service `/v1/embed`, `/v1/search`, `/v1/ask` |
| Backend | Luc | PostgreSQL, API, événements publiés |
| Écran | Steve | interface web |
| Arbitrages | Leonel Djomatchoua | périmètre, listes fermées, validation |

Élie ne fait plus partie du projet depuis décembre 2026 ; le pôle IA assure la collecte.

**Les tâches de Jaurès dans le cahier des charges**

| Tâche | Où | État |
|---|---|---|
| Service d'embeddings | `ahead/embeddings.py`, `/v1/embed` | Fait |
| Choix du modèle d'embeddings, mesuré | `outils/comparer_embeddings.py` | Fait ; résultat indicatif |
| Document RAG, index, synchronisation toutes les 15 min | `ahead/rag/`, `outils/synchroniser.py` | Fait |
| Recherche hybride | `ahead/rag/recherche.py`, `/v1/search` | Fait |
| Assistant qui cite ses sources ou dit qu'il ne sait pas | `ahead/rag/reponse.py`, `/v1/ask` | Fait |
| Jeu de référence, 100 annonces ou plus | `evaluation/golden_set.jsonl` | 183 pré-remplies, **0 relue** |
| Accord entre deux relecteurs | `outils/valider_golden.py --seconde`, `--accord` | Outil prêt, relectures à faire |
| Rapport qualité en un seul script, erreurs classées par responsable | `outils/evaluer.py` | Fait |
| Décisions des validateurs vers le jeu de référence | `outils/importer_decisions.py` | Fait |
| Documentation | ce fichier et `docs/TESTS_ET_PREUVES.md` | Fait |

**Les sources de données** (importateurs de Jennifer)

| Script | Source | Remarque |
|---|---|---|
| `outils/importer_confs_tech.py` | Confs.tech | licence MIT |
| `outils/importer_fru_dev.py` | [events.fru.dev](https://events.fru.dev) | 299 événements ; données sous licence **CC BY 4.0** (attribution par lien retour, voir `ahead-ia/donnees/evenements/LICENCE_fru_dev.md`) |
| `outils/importer_meetup.py` | Meetup | fichier vide pour l'instant ; conditions d'utilisation à vérifier |
| `outils/importer_wikicfp.py` | WikiCFP | abandonné pour les dates, utile pour les appels à communications |

Après un import : `python -m outils.synchroniser` met à jour le service.

---

## 6. Où en est-on

État au 29 décembre 2026.

- **Le code des deux parties IA marche** : 7 vérifications sur 7, 215 tests, couverture 92 %.
- **La qualité n'est pas prouvée** : aucune ligne du jeu de référence n'a été relue. Le rapport conclut donc « no go ».
- **Mesures indicatives sous le seuil :** champs obligatoires (0,898 pour 0,90), thèmes (F1 macro 0,469 pour 0,80), doublons (0,833 pour 0,90), citations de
  l'assistant (0,952 pour 1,00).
- **Recommandation :** 1 profil sur 5 est entièrement jugé (fondateur fintech : 1,00). Il reste 10 lignes à noter.

**Ce qui attend une décision**

1. Relire le jeu de référence, les recommandations et les réponses de l'assistant : toute l'équipe.
2. Valider formellement l'ajout du 21e thème « Développement logiciel » (Annexe B §12) : il est préparé dans le code et récupère ~66 conférences Confs.tech jusque-là écartées. Fondateur.
3. Le format de `/v1/recommend` et de `/internal/events` : Luc et Jennifer.
4. Le dépôt est **public**. Le passer en privé est prévu au cahier des charges (décision D9). Fondateur et Jennifer.

**Non fait :** lecture des PDF et des images, passage à pgvector (l'interface est prête), hébergement en ligne.

---

## 7. Organisation du code

```
ahead-ia/
├── modeles.toml            QUEL MODÈLE pour quelle tâche
├── .env.example            clés et réglages propres à chaque ordinateur (à copier en .env)
├── ahead/
│   ├── contrats.py, enums.py     source unique des contrats et des listes fermées
│   ├── modeles.py, llm.py        lecture des réglages ; seul accès aux LLM
│   ├── embeddings.py             seul accès aux modèles d'embeddings
│   ├── qualification/            C1 → C2 : tri, extraction, vérification, thèmes, doublons, routage
│   ├── recommandation.py         moteur de pertinence et actions
│   ├── rag/                      document, index, synchronisation, recherche, assistant
│   ├── evaluation/               jeu de référence, métriques, rapport
│   └── service.py                routes HTTP /v1/...
├── contracts/  samples/    formats partagés (générés) et exemples conformes
├── donnees/evenements/     événements des importateurs
├── evaluation/             jeux de test, jugements, rapports (voir son README)
├── outils/                 commandes : python -m outils.<nom>
└── tests/                  tests automatiques
docs/                       cahier des charges, annexes, TESTS_ET_PREUVES.md
```

**Choix techniques :** pas de framework d'IA (LangChain...), pour que chaque étape reste lisible ; une preuve par champ, contrôlée par le code ; recommandation par règles
explicables, tant qu'il n'y a pas d'utilisateurs dont apprendre ; index local SQLite + numpy, remplaçable par pgvector.
