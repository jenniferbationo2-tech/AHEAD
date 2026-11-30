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

## État d'avancement (30 novembre 2026)

**Priorité actuelle (23 novembre → 5 décembre) : le moteur de pertinence.** Objectif au
5 décembre : un moteur qui dit pourquoi un événement compte pour l'utilisateur et quoi faire,
mesuré sur un jeu d'évaluation et appelable par l'API de Luc.

| Élément | État |
|---|---|
| Contrats C1, C2 et sous-ensemble C3 en Pydantic (`ahead/contrats.py`), listes fermées (`ahead/enums.py`), schémas JSON générés (`contracts/`) | Fait (v1.0.0), à valider avec Luc ; thèmes à valider par le fondateur |
| Import de 55 conférences réelles (Confs.tech) au format C3 | Fait (28/11) |
| **Moteur de pertinence v0** (`ahead/recommandation.py`) : contraintes, classement, raisons en mots, élargissement annoncé | **Fait (28/11)** |
| Mesure sur 3 profils types | Fait (28/11) : 0 violation de contrainte, < 1 ms par profil, précision@5 = 0,60 (voir ci-dessous) |
| Tests automatiques | 17 tests, tous verts |
| Service appelé par l'API de Luc | **À faire** (30/11) : format d'appel à fixer avec Luc |
| Recommandation d'action (s'inscrire, proposer une intervention, préparer) | À faire (1/12) |
| Garde-fous, réduction latence et coût, fiche technique | À faire (2 au 4/12) |
| Similarité sémantique (via `/v1/embed` de Jaurès), critère « public visé » | À faire, dès que le service de Jaurès est disponible |
| Chaîne de qualification C1 → C2 (tri, extraction, vérification, doublons) | **En pause** pendant le chantier recommandation. Base existante : `lecons/demo_extraction.py` (prototype, ancien format) |
| Catalogue de référence (`ahead/schema.py`, `donnees/reference/`) | Ancien format, **ne pas construire dessus** : sera remplacé par le jeu de référence au format C2 (avec Jaurès) |

### Premiers résultats du moteur (28/11, une seule relectrice)

| Profil | Précision@5 |
|---|---|
| Investisseuse IA, Europe | 0,80 |
| Ingénieur sécurité, Afrique (lieu élargi : aucun événement africain dans les données) | 0,80 |
| Étudiante chercheuse, données, en ligne | 0,20 |
| **Moyenne** (seuil MVP : 0,6) | **0,60** |

**Limites connues :**
- une seule source (Confs.tech), orientée développeurs, presque rien en Afrique, aucun événement
  d'investissement, aucun événement vérifié sur son site officiel ;
- 55 % des conférences n'entrent dans aucun des 20 thèmes : **décision attendue du fondateur**
  sur un thème « Développement logiciel » ;
- thèmes attribués par des règles (sujet Confs.tech + mots du titre), parfois imprécis : c'est la
  cause du 0,20 de l'étudiante ;
- mesure encore petite : 3 profils, une seule personne pour juger.

---

## Le moteur de pertinence en bref

Fichier : `ahead-ia/ahead/recommandation.py`. Il applique les règles du contrat C6 (Annexe B §8.2).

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
2. **Voir le moteur tourner** : `.venv\Scripts\python.exe -m outils.evaluer_recommandation`.
3. **Juger des recommandations** : ouvrir `evaluation/jugements.csv`, mettre 1 (pertinent) ou 0
   dans la colonne « pertinent », enregistrer **en CSV**, relancer le script pour obtenir la
   précision@5. Pour repartir de zéro, supprimer le fichier : le script le régénère.
4. **Ajouter un profil type** : une entrée de plus dans `evaluation/profils.yaml` (codes autorisés
   dans `contracts/enums.json`).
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
│   └── jugements.csv         top 5 par profil, noté 1/0 par l'équipe (généré, puis rempli à la main)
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
- **Recommandation par règles explicables** : pas d'apprentissage automatique tant qu'il n'y a pas
  d'utilisateurs (aucune donnée de comportement à apprendre). Chaque recommandation s'explique
  par des faits. La similarité sémantique viendra s'ajouter au classement.
- **Pas de framework d'IA** (LangChain…) : la chaîne est courte et chaque étape doit rester visible.
  Bibliothèques utilisées : Pydantic (contrats), google-genai (Gemini), pytest (tests).
- **Données de test** : Confs.tech (licence MIT, voir `donnees/evenements/`), en attendant les
  collectes du pôle Données.

