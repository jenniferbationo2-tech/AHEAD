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

## État d'avancement (10 novembre 2026)

| Élément | État |
|---|---|
| Prototype d'extraction avec preuve + vérification (`lecons/demo_extraction.py`) | Fait (prototype, ancien format) |
| Format de fiche et catalogue de référence (`ahead/schema.py`, `donnees/reference/`) | Fait, **à mettre au format des contrats** |
| Contrats C1 et C2 en Pydantic (`ahead/contrats.py`), listes fermées (`ahead/enums.py`), schémas JSON générés (`contracts/`), tests | Fait (v1.0.0, à valider avec Luc) |
| 20 fiches candidates d'exemple (`samples/candidates/`) | À faire |
| Vérifications complètes, routage, doublons par règles | À faire (avant la démo du 22/11) |
| Moteur de pertinence v0 (`ahead/recommandation.py`) : contraintes, classement, raisons en mots, relâchement | Fait (28/11), 3 profils types, 55 événements réels Confs.tech |
| Mesure : précision@5 jugée par l'équipe, violations de contraintes, temps de calcul | En cours (jugements à remplir) |
| Similarité sémantique (via `/v1/embed` de Jaurès), recommandation d'action, service appelé par l'API de Luc | Du 30/11 au 5/12 |

**Attention :** `ahead/schema.py` utilise encore des noms de champs en français et une ancienne
liste de thèmes. Il sera remplacé par le format C2 (noms en anglais `snake_case`, thèmes de
l'Annexe B §10.3). Ne pas construire dessus pour l'instant.

---

## Organisation du code

```
ahead-ia/
├── requirements.txt          dépendances Python
├── .env.example              modèle du fichier des clés d'API (à copier en .env)
├── contracts/                schémas JSON partagés avec les autres pôles (GÉNÉRÉS, ne pas éditer à la main)
│   ├── raw_announcement.schema.json   C1 : annonce brute (Élie -> IA)
│   ├── event_candidate.schema.json    C2 : fiche candidate (IA -> Luc)
│   └── enums.json                     listes fermées (types, thèmes, statuts...)
├── ahead/
│   ├── contrats.py           source des contrats C1, C2 et du sous-ensemble C3 lu par la recommandation
│   ├── recommandation.py     moteur de pertinence (contrat C6)
│   ├── enums.py              source des listes fermées
│   └── schema.py             ancien format de fiche (provisoire, voir plus haut)
├── tests/                    tests automatiques (pytest)
├── evaluation/
│   ├── profils.yaml          profils types utilisés pour mesurer la recommandation
│   └── jugements.csv         top 5 par profil, à noter 1/0 par l'équipe (généré)
├── donnees/evenements/       événements au format C3 simplifié (Confs.tech, licence MIT)
├── donnees/reference/        catalogue de référence : un dossier ref_XXX/ par annonce
│   ├── README.md             règles de remplissage
│   └── _modele/              annonce.txt + fiche.yaml à copier
├── outils/
│   ├── exporter_contrats.py  régénère contracts/ à partir de ahead/
│   ├── importer_confs_tech.py  convertit les conférences Confs.tech en événements
│   ├── evaluer_recommandation.py  mesure le moteur sur les profils types
│   └── verifier_reference.py vérifie le catalogue et affiche sa variété
└── lecons/
    └── demo_extraction.py            prototype : extraction avec preuve + vérification (Gemini)
```

Les documents du projet sont rangés dans [`docs/`](docs/) : étude de marché (`AHEAD.pdf`),
propositions de fonctionnalités (`AHEAD2.pdf`), architecture globale
(`Ahead_architecture_proposition.pdf`), synthèse des échanges, schéma de la couche IA
(`architecture-couche-ia.html`, `Couche IA d'AHEAD.pdf`), cahier des charges
(`AHEAD_Cahier_des_charges.pdf`), pistes de mascotte.

---

## Installer et lancer

Prérequis : Python 3.12 ou plus récent, Windows (les commandes ci-dessous ; adapter les chemins
sous macOS/Linux : `.venv/bin/python`).

```powershell
cd ahead-ia
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env      # puis coller votre clé dans .env
```

Une clé gratuite Gemini s'obtient sur Google AI Studio. Le fichier `.env` ne doit **jamais** être
envoyé sur Git (il est déjà exclu par `.gitignore`).

Toutes les commandes se lancent **depuis le dossier `ahead-ia`** :

```powershell
# Prototype d'extraction sur une annonce d'exemple
.venv\Scripts\python.exe lecons\demo_extraction.py

# Lancer les tests
.venv\Scripts\python.exe -m pytest

# Régénérer les schémas JSON après une modification de ahead/contrats.py ou ahead/enums.py
.venv\Scripts\python.exe -m outils.exporter_contrats

# Réimporter les conférences Confs.tech (après un git clone du dépôt conference-data)
.venv\Scripts\python.exe -m outils.importer_confs_tech <dossier_du_clone>

# Mesurer le moteur de pertinence (top 5 par profil, violations, temps)
.venv\Scripts\python.exe -m outils.evaluer_recommandation

# Vérifier le catalogue de référence
.venv\Scripts\python.exe -m outils.verifier_reference
```

Le dossier `.venv` est propre à chaque ordinateur : ne pas le copier d'une machine à l'autre,
le recréer avec les commandes ci-dessus.

---

## Choix techniques

- **LLM** : on utilise l'API d'un fournisseur plutôt qu'entraîner un modèle. Le MVP doit rester
  gratuit : Gemini (offre gratuite de Google AI Studio) pour l'instant, avec un modèle local
  (Ollama) prévu en secours. Le choix final sera fait avec M. Leonel.
- **Sorties structurées** : le LLM doit répondre dans un format imposé (modèles Pydantic) ;
  le code valide tout ce qui sort.
- **Preuve par champ** : chaque valeur extraite est accompagnée de l'extrait du texte qui la justifie ;
  le code vérifie que cet extrait existe bien dans l'annonce.

