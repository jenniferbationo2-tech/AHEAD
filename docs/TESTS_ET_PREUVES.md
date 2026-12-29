# Tests et preuves — pôle IA d'AHEAD

Ce document permet de tout rejouer sans avoir suivi le projet. Chaque bloc « Sortie réelle » a été copié d'une commande
exécutée les 24 et 29 décembre 2026 (Windows 11, Python 3.12, sans carte graphique). Rien n'y est recopié à la main.

**En bref**

- Le code fonctionne : 7 vérifications techniques sur 7, 215 tests, couverture 92 %.
- La qualité n'est **pas encore prouvée** : aucune des 183 annonces du jeu de référence n'a été relue par un humain.
  Les métriques officielles sont donc « non mesuré », et la décision du rapport est « no go ».
- Les mesures indicatives, faites sur des étiquettes proposées par une IA, montrent déjà quatre seuils non atteints :
  champs obligatoires, thèmes, doublons et citations de l'assistant.

---

## 1. Installer

Voir le [README, partie 1](../README.md#1-installer). La procédure Linux est exécutée par les tests automatiques de GitHub ; macOS n'a pas été essayé.
Le choix des modèles est expliqué dans le [README, partie 3](../README.md#3-choisir-ses-modèles).

---

## 2. Tout vérifier en une commande

```
python -m outils.verifier_tout            # environ 1 minute
python -m outils.verifier_tout --rapide   # sans modèle ni Internet ; les chiffres de qualité n'ont alors aucun sens
```

**Résultat attendu :** sept lignes `PASS` et le code de sortie 0.

**Sortie réelle**

```
1. LE CODE FONCTIONNE-T-IL ?

  PASS  Tests unitaires et couverture     18.9 s   215 passed, couverture 92%
  PASS  Contrats générés à jour            0.7 s   16 fichiers identiques au code
  PASS  Jeu de référence conforme          0.9 s   183 annonces, 0 relues par un humain
  PASS  Aucun secret dans Git              0.1 s   144 fichiers, aucune clé
  PASS  Démonstration de bout en bout     29.6 s   tous les messages respectent contracts/*.schema.json.
  PASS  Intégration avec un backend       13.3 s   8 échanges vérifiés entre deux serveurs
  PASS  Rapport qualité généré            54.2 s   0 ligne(s) relue(s) par un humain sur 183

2. LA QUALITÉ ATTEINT-ELLE LES SEUILS DU MVP ?

  Tri : précision                        seuil 0.9   officiel      — (non mesuré)   indicatif  0.986 (atteint)
  Tri : rappel                           seuil 0.85  officiel      — (non mesuré)   indicatif  0.910 (atteint)
  Champs obligatoires corrects           seuil 0.9   officiel      — (non mesuré)   indicatif  0.898 (non atteint)
  Champs sans preuve                     seuil 0     officiel      — (non mesuré)   indicatif  0.000 (atteint)
  Type d'événement correct               seuil 0.9   officiel      — (non mesuré)   indicatif  0.922 (atteint)
  Thèmes : F1 macro                      seuil 0.8   officiel      — (non mesuré)   indicatif  0.469 (non atteint)
  Doublons : F1 sur les paires           seuil 0.9   officiel      — (non mesuré)   indicatif  0.833 (non atteint)
  Recommandation : précision@5           seuil 0.6   officiel      — (non mesuré)   indicatif      — (non mesuré)
  Recommandation : contraintes violées   seuil 0     officiel  0.000 (atteint)   indicatif  0.000 (atteint)
  Recherche : Recall@10                  seuil 0.8   officiel      — (non mesuré)   indicatif  0.975 (atteint)
  RAG : fidélité                         seuil 0.9   officiel      — (non mesuré)   indicatif      — (non mesuré)
  RAG : citations exactes                seuil 1.0   officiel      — (non mesuré)   indicatif  0.952 (non atteint)
  RAG : refus corrects                   seuil 1.0   officiel      — (non mesuré)   indicatif  1.000 (atteint)
  Décision : no_go: non mesurés (triage_precision, triage_recall, fields_required_accuracy, fields_without_evidence, event_type_accuracy, classification_themes_f1_macro, dedup_pair_f1, reco_precision_at_5, search_recall_at_10, rag_faithfulness, rag_citation_accuracy, rag_correct_refusals)

RÉSULTAT : PASS — 7/7 vérifications techniques. La qualité se lit dans le tableau 2.
```

Les deux tableaux répondent à deux questions différentes. Le premier dit si le code marche. Le second dit si la qualité est
prouvée. Un `PASS` global ne signifie pas que les seuils du MVP sont atteints.

**La vérification sait-elle échouer ?** Oui. En modifiant à la main un fichier de `contracts/`, on obtient `FAIL` et le code de
sortie 1 (essai fait le 24 décembre, puis fichier restauré).

---

## 3. Fonctionnalité par fonctionnalité

### 3.1. Démonstration de bout en bout

- **Ce que ça prouve :** une annonce traverse toute la chaîne (C1 → C2 → C3 → index → recherche → question → recommandation)
  et chaque message respecte son contrat.
- **Commande :** `python -m outils.demo_bout_en_bout`
- **Résultat attendu :** la dernière ligne commence par « Démonstration terminée ».

Trois annonces : l'exemple fictif de l'Annexe B, une vraie conférence de Confs.tech et une publicité fictive. La validation humaine et le
backend de Luc sont simulés (`outils/simulateur_luc.py`). La date du jour est figée au 24 décembre 2026.

<details><summary><b>Sortie réelle complète</b></summary>

```
────────────────────────────────────────────────────────────────────────────────────────
1. ANNONCES BRUTES (C1) -> FICHES CANDIDATES (C2), chaque valeur avec sa preuve
────────────────────────────────────────────────────────────────────────────────────────

▪ 1_exemple_fictif.json
  tri : yes — Données structurées d'événement : nom et date de début présents.
  title         Paris AI Investors Summit              <- « "name": "Paris AI Investors Summit 2027" » (structured_data, 0.98)
  start_date    2027-03-16                             <- « "startDate": "2027-03-16" » (structured_data, 0.98)
  end_date      2027-03-17                             <- « "endDate": "2027-03-17" » (structured_data, 0.98)
  city          Paris                                  <- « "addressLocality": "Paris" » (structured_data, 0.98)
  country_code  FR                                     <- « "addressCountry": "FR" » (structured_data, 0.98)
  event_format  in_person                              <- « "addressLocality": "Paris" » (rule, 0.85)
  price_min     290.0                                  <- « €290 » (rule, 0.75)
  thèmes        ai_ml (0.92), venture_capital (0.92)
  drapeaux      aucun
  décision      needs_review

▪ 2_conference_confs_tech.json
  tri : yes — Données structurées d'événement : nom et date de début présents.
  title         AI Conf Asia                           <- « "name": "AI Conf Asia" » (structured_data, 0.98)
  start_date    2027-01-09                             <- « "startDate": "2027-01-09" » (structured_data, 0.98)
  end_date      2027-01-10                             <- « "endDate": "2027-01-10" » (structured_data, 0.98)
  city          Kathmandu                              <- « "city": "Kathmandu" » (structured_data, 0.98)
  country_code  NP                                     <- « "country": "Nepal" » (structured_data, 0.98)
  event_format  in_person                              <- « "city": "Kathmandu" » (structured_data, 0.9)
  cfp_deadline  2026-11-01                             <- « "cfpEndDate": "2026-11-01" » (structured_data, 0.98)
  thèmes        ai_ml (0.92)
  drapeaux      aucun
  décision      needs_review

▪ 3_pas_un_evenement.json
  tri : no — Autre type de page : « Promo de la semaine ».
  drapeaux      aucun
  décision      rejected

────────────────────────────────────────────────────────────────────────────────────────
2. VALIDATION HUMAINE (simulée) -> ÉVÉNEMENTS PUBLIÉS (C3)
────────────────────────────────────────────────────────────────────────────────────────
  publié : Paris AI Investors Summit — manque encore : registration_deadline, registration_url
  publié : AI Conf Asia — manque encore : registration_deadline, venue_name, organizers, access_type, is_free, registration_url

────────────────────────────────────────────────────────────────────────────────────────
3. INDEXATION (C4) : les événements de la démo + le catalogue de test
────────────────────────────────────────────────────────────────────────────────────────
  premier envoi : 52 indexés ; même envoi répété : 0 indexé, 52 inchangés

────────────────────────────────────────────────────────────────────────────────────────
4. RECHERCHE : « rencontres IA et investisseurs à Paris au printemps »
────────────────────────────────────────────────────────────────────────────────────────
  filtres compris : {'date_from': '2027-03-01', 'date_to': '2027-05-31', 'city': ['paris']}
  - Paris AI Investors Summit (2027-03-16)

────────────────────────────────────────────────────────────────────────────────────────
5. QUESTIONS À L'ASSISTANT : réponses citées, ou « je ne trouve pas »
────────────────────────────────────────────────────────────────────────────────────────

  Q : Quel est le prix du Paris AI Investors Summit ?
  R : Paris AI Investors Summit : sommet du 16 mars 2027 au 17 mars 2027 ; lieu : Palais des Congrès, Paris, France. Prix : à partir de 290 EUR. [af36e791-53eb-5ed7-a932-ec55316b8d43]
      source : Paris AI Investors Summit — https://example-summit.org/press/2027-dates (champs : title, event_type, start_date, event_format, verification_status, city, country_code, is_free, price_min, price_max, currency)

  Q : Quels événements IA en Afrique ?
  R : 2 événements correspondent :
      - Deep Learning Indaba (fiche non vérifiée) : conférence du 11 juillet 2027 au 16 juillet 2027 ; lieu : Johannesburg, Afrique du Sud. [188199f0-d598-5bd2-b28e-426c87be80c4]
      - AI Expo Africa (fiche non vérifiée) : salon du 27 octobre 2027 au 28 octobre 2027 ; lieu : Johannesburg, Afrique du Sud. [8206a275-1857-5775-a0b6-5dc4f4b9b510]
      source : Deep Learning Indaba — https://deeplearningindaba.com/ (champs : title, event_type, start_date, event_format, verification_status, city, country_code)
      source : AI Expo Africa — https://aiexpoafrica.com/ (champs : title, event_type, start_date, event_format, verification_status, city, country_code)

  Q : Qui sont les intervenants du Paris AI Investors Summit ?
  R : Je ne trouve pas cela dans AHEAD. La fiche « Paris AI Investors Summit » existe, mais ne précise pas : intervenants annoncés.

  Q : Quel temps fera-t-il à Paris demain ?
  R : Je ne trouve pas cela dans AHEAD. Je réponds seulement aux questions sur les événements du catalogue.

────────────────────────────────────────────────────────────────────────────────────────
6. RECOMMANDATION (C6) : thèmes IA et investissement, Europe
────────────────────────────────────────────────────────────────────────────────────────

  1. Paris AI Investors Summit
     parce que : Correspond à vos thèmes : Intelligence artificielle, Investissement & capital-risque.
     parce que : A lieu dans votre zone : Paris, France.
     à faire   : Préparer votre venue, du 16 mars 2027 au 17 mars 2027 ; date limite d'inscription à confirmer sur le site officiel.

  2. AI in Production
     parce que : Correspond à vos thèmes : Intelligence artificielle.
     parce que : A lieu dans votre zone : Newcastle-Upon-Tyne, Royaume-Uni.
     parce que : Appel à intervenants ouvert jusqu'au 29 janvier 2027.
     à faire   : Proposer une intervention avant le 29 janvier 2027.

  3. betterCode() Agentic AI
     parce que : Correspond à vos thèmes : Intelligence artificielle.
     parce que : En ligne : accessible depuis chez vous.
     parce que : C'est bientôt : le 28 janvier 2027.
     à faire   : Préparer votre participation en ligne, le 28 janvier 2027 ; date limite d'inscription à confirmer sur le site officiel.

Démonstration terminée : tous les messages respectent contracts/*.schema.json.
```

</details>

### 3.2. Qualification : robustesse

- **Ce que ça prouve :** un cas difficile ne fait jamais tomber la chaîne et n'est jamais publié directement.
- **Commande :** `python -m pytest tests/test_qualification.py tests/test_dates.py`
- **Résultat attendu :** tout est vert. Le tableau montre les décisions prises, avec la publication directe **activée** pour l'essai.

**Sortie réelle**

```
cas                          décision      drapeaux                                     vérifications en échec
annonce vide                 refusée par le contrat C1 : Value error, il faut raw_text ou structured_data (au moins u
annonce complète             auto_publish  -                                            
date passée                  needs_review  date_in_past                                 start_in_future
fin avant début              needs_review  conflict                                     end_after_start
pays invalide (ZZ)           needs_review  missing_required                             required_fields
dates contradictoires        needs_review  conflict, low_confidence                     sources_agree_on_dates
doublon exact                auto_publish  -                                            
doublon incertain            needs_review  possible_duplicate                           
injection de prompt          needs_review  low_confidence                               prompt_injection
LLM en panne                 needs_review  low_confidence, missing_required             required_fields
LLM : mauvais JSON           needs_review  low_confidence, missing_required             required_fields
LLM : preuve inventée        needs_review  low_confidence, missing_required             required_fields
hors sujet                   rejected      -                                            
```

Un doublon exact porte la décision `auto_publish` : selon l'Annexe B §4.2, il est fusionné avec la fiche existante.

En temps normal, la publication directe est **désactivée** : tout passe par un humain tant que les seuils ne sont pas atteints.

### 3.3. Qualifier une annonce soi-même

- **Ce que ça prouve :** la commande produit un C2 valide ; une annonce non conforme est refusée avec une explication.
- **Commande :** `python -m outils.qualifier samples/raw/1_exemple_fictif.json --sans-llm --sans-reseau`
- **Résultat attendu :** une fiche JSON, identique dans sa forme à `samples/candidates/1_exemple_fictif.json`.

### 3.4. Le LLM propose, le code vérifie

- **Ce que ça prouve :** une citation inventée, une valeur absente de la citation ou une panne du LLM ne produit aucune valeur fausse.
- **Commande :** `python -m pytest tests/test_qualification.py -k llm` et `python -m pytest tests/test_llm.py`
- **Résultat attendu :** tout est vert. Aucun test n'appelle Internet ni un vrai LLM : `tests/conftest.py` fait échouer
  toute connexion.

**Essais avec de vrais modèles locaux** (Ollama, processeur sans carte graphique, 29 décembre)

| Tâche | Modèle | Résultat |
|---|---|---|
| Extraction, tri et résumé, une annonce | `llama3.2:3b` | titre retrouvé et prouvé, « pourquoi » rédigé en français maladroit ; **60 s** |
| Réponse de l'assistant | `llama3.2:3b` | dit à tort ne rien trouver ; le code ignore ce refus et répond lui-même |
| Réponse de l'assistant | `llama3.1` | phrase correcte et citée ; **60 s** |

Sans carte graphique, un LLM local dépasse donc les 30 s de l'exigence ENF-05 et les 8 s de l'assistant. L'adaptateur Gemini et les services en ligne n'ont pas
été essayés avec une vraie clé.

### 3.5. Changer de modèle

- **Ce que ça prouve :** chaque tâche a son modèle, un fournisseur s'ajoute sans code, et changer d'embeddings ne perd rien.
- **Commandes :** `python -m pytest tests/test_modeles.py`, puis `python -m outils.modeles tester`

**Sortie réelle** (`lmstudio` pointe ici sur la route compatible OpenAI d'Ollama, pour essayer ce type d'API)

```
  PASS    ollama:llama3.2:3b                                  13.2 s   {'ville': 'Dakar'}
  PASS    lmstudio:llama3.2:3b                                12.6 s   {'ville': 'Dakar'}
  PASS    ollama:all-minilm                                    9.0 s   384 dimensions, proche 0.54 > éloigné 0.29
```

**Aller-retour entre deux modèles d'embeddings, avec le vrai service et 318 événements**

```
== local:intfloat/multilingual-e5-small prêt en 37 s
  modèle intfloat/multilingual-e5-small, 318 fiches
"title":"Singapore FinTech Festival 2027","start_date":"2027-11-10"
"title":"FOSSASIA Summit 2027","start_date":"2027-03-08"
"title":"Cybersecurity, AI & Future Digital Infrastructure","start_date":"2027-06-09"
== ollama:all-minilm prêt en 43 s
  modèle ollama:all-minilm, 318 fiches
"title":"Singapore FinTech Festival 2027","start_date":"2027-11-10"
"title":"FOSSASIA Summit 2027","start_date":"2027-03-08"
"title":"International Conference on Cybersecurity, AI & Future Digital Infrastructure","start_date":"2027-06-09"
== local:intfloat/multilingual-e5-small prêt en 32 s
  modèle intfloat/multilingual-e5-small, 318 fiches
"title":"Singapore FinTech Festival 2027","start_date":"2027-11-10"
"title":"FOSSASIA Summit 2027","start_date":"2027-03-08"
"title":"AI Conf Asia","start_date":"2027-01-09"
intfloat-multilingual-e5-small-384.sqlite
ollama-all-minilm-384.sqlite
```

**Comparaison des modèles d'embeddings** (`python -m outils.comparer_embeddings ...`, 20 requêtes, indicatif)

| Modèle | Recherche complète, Recall@10 | Vecteurs seuls, Recall@10 | Vecteurs seuls, rang moyen (MRR) |
|---|---|---|---|
| `local:intfloat/multilingual-e5-small` | 0,975 | 0,900 | 0,873 |
| `ollama:all-minilm` | 0,975 | 0,725 | 0,623 |
| `local:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 0,963 | 0,875 | 0,812 |

### 3.6. Thèmes : le point faible corrigé, et mesuré

- **Ce que ça prouve :** la cause du 0,20 de l'étudiante chercheuse est réparée. Confs.tech range « DevOpsCon » dans le sujet
  « data », et l'ancienne règle en faisait un événement de données.
- **Commande :** `python -m outils.comparer_themes`

**Sortie réelle**

```
111 conférences réelles, étiquettes à relire (résultat indicatif)

avant : ensemble exact 65/111 | F1 micro 0.439 | F1 macro 0.347 | thèmes en trop 52 | thèmes oubliés 22
après : ensemble exact 95/111 | F1 micro 0.759 | F1 macro 0.477 | thèmes en trop 3 | thèmes oubliés 18
```

Ces étiquettes ont été proposées par une IA et restent à relire. Dans `evaluation/jugements.csv`, Jennifer avait jugé le top 5 de l'étudiante le 28 décembre à 0,60 avec
l'ancien classement. Le nouveau classement change ce top 5 : deux résultats restent à juger.

Sur la chaîne complète (lot `test`, non utilisé pour les réglages), avant et après les corrections du 24 décembre :

| Mesure indicative | Avant | Après | Seuil |
|---|---|---|---|
| Thèmes, F1 macro | 0,484 | 0,469 | 0,80 |
| Thèmes, F1 micro | 0,521 | 0,738 | — |
| Type d'événement | 0,831 | 0,922 | 0,90 |
| Doublons, F1 | 0,666 | 0,833 | 0,90 |
| Champs obligatoires | 0,891 | 0,898 | 0,90 |
| Tri, rappel | 0,897 | 0,910 | 0,85 |

Le F1 macro n'a pas progressé : il donne le même poids à chaque thème, et beaucoup n'ont qu'un ou deux exemples. Le « avant » est
l'ancienne version de `ahead/qualification/`, mesurée avec le code d'évaluation actuel.

### 3.7. Recherche et assistant

- **Ce que ça prouve :** les filtres de date et de lieu sont respectés, chaque réponse cite sa fiche et les champs utilisés, et
  l'assistant dit quand il ne sait pas.
- **Commande :** `python -m pytest tests/test_rag.py`, puis la partie 5 de la démonstration.
- **Résultat attendu :** tout est vert. Dans la démonstration, deux questions reçoivent une réponse citée et deux reçoivent
  « Je ne trouve pas cela dans AHEAD. »

Sans Gemini, les réponses sont assemblées par le code à partir des champs de la fiche : le style est sobre, mais rien ne peut être
inventé. Avec un LLM, toute phrase contenant un nombre, un mois ou un nom propre absent de la fiche est supprimée.

### 3.8. Recommandation

- **Ce que ça prouve :** aucune contrainte violée, des raisons en mots, une action fondée sur les dates de la fiche, moins d'une seconde.
- **Commande :** `python -m outils.evaluer_recommandation` et `python -m pytest tests/test_recommandation.py`

**Sortie réelle (extrait)**

```
■ investisseuse_ia_europe — Investisseuse en capital-risque qui suit l'IA et les données, basée en Europe
  temps de calcul (similarité comprise) : 60 ms
■ ingenieur_securite_afrique — Ingénieur cybersécurité et cloud en Afrique de l'Ouest, peu de budget de voyage
  temps de calcul (similarité comprise) : 47 ms
■ etudiante_chercheuse_donnees — Étudiante chercheuse en données et IA, ne peut suivre qu'en ligne ou en hybride
  temps de calcul (similarité comprise) : 43 ms
■ chercheur_cybersecurite_asie — Chercheur académique en cybersécurité et IA, basé en Asie, cherche à publier (CFP)
  temps de calcul (similarité comprise) : 36 ms
■ fondateur_fintech_mondial — Fondateur de startup fintech/blockchain, cherche investisseurs et réseaux, mobilité mondiale
  temps de calcul (similarité comprise) : 42 ms
Violations de contraintes : 0 (seuil : 0)
Précision@5 investisseuse_ia_europe : non mesurée, il reste des lignes à juger
Précision@5 ingenieur_securite_afrique : non mesurée, il reste des lignes à juger
Précision@5 etudiante_chercheuse_donnees : non mesurée, il reste des lignes à juger
Précision@5 chercheur_cybersecurite_asie : non mesurée, il reste des lignes à juger
Précision@5 fondateur_fintech_mondial : 1.00
```

### 3.9. Intégration avec un backend

- **Ce que ça prouve :** deux vrais serveurs échangent par HTTP comme en production, y compris quand le service tombe.
- **Commande :** `python -m outils.essai_integration`

**Sortie réelle**

```
  PASS  Le service IA lit les événements du backend                318 indexés, 0 refusés
  PASS  Sans la clé interne, le service refuse                     HTTP 401
  PASS  Écran -> backend -> recherche IA                           SSTIC
  PASS  Écran -> backend -> recommandations avec raisons           5 résultats
  PASS  Écran -> backend -> assistant, réponse citée               5 citations
  PASS  Une demande invalide reste une erreur 422 lisible          HTTP 422
  PASS  Un événement dépublié disparaît de la recherche            SSTIC
  PASS  Service IA arrêté : le backend répond 503, sans planter    HTTP 503

Intégration : PASS
```

### 3.10. Service HTTP

- **Ce que ça prouve :** les routes répondent, refusent une requête invalide au format d'erreur commun, et exigent la clé interne.
- **Commande :** `python -m pytest tests/test_service.py`, ou les appels `curl` de la partie 8.
- **Résultat attendu :** tout est vert.

### 3.11. Rapport qualité

- **Ce que ça prouve :** les métriques se calculent avec un seul script, et l'officiel n'est jamais confondu avec l'indicatif.
- **Commande :** `python -m outils.evaluer`
- **Résultat attendu :** `evaluation/rapports/rapport_AAAAMMJJ.json`, et le même en `.md` pour la soutenance.

---

## 4. Conformité aux contrats

Chaque sortie est validée contre `contracts/*.schema.json` dans les tests, dans la démonstration et dans la commande `qualifier`.

| Contrat | Schémas | Où c'est vérifié |
|---|---|---|
| C1 | `raw_announcement` | `test_contrats.py`, `test_demo.py` |
| C2 | `event_candidate` | toutes les fiches de `test_qualification.py` |
| C3 | `event`, `validation_decision` | démonstration, `test_jaures_outils.py` |
| C4 | `rag_document`, `embed_*`, `index_*`, `search_*`, `ask_*` | `test_service.py`, démonstration |
| C6 | `recommendation_request`, `recommendation_response` | `test_service.py`, démonstration |
| Tous | `contracts/` identique au code | `test_contracts_a_jour` |

Après une modification de `ahead/contrats.py` ou `ahead/enums.py` : `python -m outils.exporter_contrats`.

---

## 5. Matrice de traçabilité

« Fait » veut dire : codé et testé. « Partiel » : il manque quelque chose, indiqué dans la ligne. La qualité, elle, dépend de la relecture humaine.

| Exigence | Sujet | Preuve | État |
|---|---|---|---|
| EF-06, US-05 | Tri avec raison | `test_hors_sujet_rejete`, métriques de tri | Fait |
| EF-07, US-06, ENF-01 | Extraction avec preuve | `test_invention_du_llm_refusee`, 0 champ sans preuve | Fait |
| EF-08, US-07 | Vérification par le code | tableau 3.2 | Fait |
| EF-09, US-08 | Type et thèmes | `outils.comparer_themes` | Fait ; F1 macro indicatif sous le seuil |
| EF-10, US-09 | Doublons | `test_doublon_sur`, `test_doublon_incertain_va_en_relecture` | Fait ; F1 indicatif sous le seuil |
| EF-11 | Rattachement à une série | `test_autre_edition_n_est_pas_un_doublon` | Partiel : même titre seulement |
| EF-12, US-19 | « Pourquoi c'est important » | `test_pourquoi_important_sans_invention` | Fait ; désactivé par défaut (`resume = []`) |
| US-10 | Cas incertains vers un humain | `test_obligatoire_manquant_jamais_auto_publish` | Fait |
| US-12 | Corrections réutilisées dans le jeu | `test_decision_devient_reference` | Fait ; attend les décisions de Luc |
| EF-18, US-15 | Recherche sémantique | `outils.evaluer` (Recall@10) | Fait |
| EF-25, US-21 | Trois questions facultatives | `test_c6_contraintes_et_exclusions` | Fait côté IA |
| EF-26, US-22, ENF-14 | Raisons en mots, sans pourcentage | `test_raisons_en_mots_sans_pourcentage`, `test_le_score_ne_sort_pas` | Fait |
| EF-33, US-29 | Réponse citée | `test_reponse_citee` | Fait |
| EF-34, US-30 | « Je ne sais pas », fiches non vérifiées signalées | `test_refus_hors_catalogue`, `test_fiche_non_verifiee_signalee` | Fait |
| US-31 | Jeu de référence ≥ 100 annonces | `outils.valider_golden --bilan` | Partiel : 183 annonces, 0 relue |
| EF-36, US-32, UC-11 | Rapport automatique | `outils.evaluer` | Fait |
| US-34 | Contrats versionnés, données conformes | `test_contracts_a_jour`, `samples/` | Fait ; `.github/workflows/tests.yml` |
| UC-02 | Qualifier une annonce | démonstration, partie 1 | Fait ; seuils à prouver |
| UC-06 | Recommander | démonstration, partie 6 | Fait côté IA ; précision@5 à juger |
| UC-10 | Interroger l'assistant | démonstration, partie 5 | Fait côté IA ; fidélité à juger |
| ENF-02 | Traçabilité | `raw_ids`, `sources`, preuve par champ | Fait |
| ENF-03 | Neutralité | aucun champ « sponsorisé » dans le classement | Fait |
| ENF-05 | Moins de 30 s par annonce, recherche < 1 s | rapport qualité | Fait sans LLM ; 60 s avec le LLM local testé |
| ENF-07 | Secrets hors du code | étape « Aucun secret dans Git » | Fait |
| ENF-12 | Couverture ≥ 60 % | étape « Tests unitaires et couverture » | Fait |

---

## 6. Limites connues

- **Aucune relecture humaine.** Les étiquettes ont été proposées par une IA (Claude). Pire : la même IA a écrit une partie du code,
  les questions de test et leurs réponses attendues. Les chiffres indicatifs sont donc probablement optimistes.
- **Le lot `test` a été vu.** Il n'a pas servi à choisir les seuils, mais les pages des deux lots ont été parcourues avant de corriger la chaîne.
- **Une source domine dans le jeu de référence.** Ses annonces viennent surtout de Confs.tech, orientée développeurs, avec peu d'événements africains.
- **Quatre types de cas difficiles n'ont aucun exemple réel** : date approximative, mauvais format, contradiction, annulation ou report.
  Les tests unitaires couvrent trois d'entre eux avec des textes inventés ; le mauvais format (PDF, image) n'est pas traité du tout.
- **Deux tiers des conférences à venir de Confs.tech n'entrent dans aucun thème** (66 sur 99). Le contrat impose pourtant au moins un
  thème : la chaîne en propose alors un avec une confiance de 0,3 et envoie la fiche en relecture.
- **La détection d'injection est une liste de motifs** : elle ratera des formulations nouvelles. La vraie protection est ailleurs :
  aucune valeur n'est gardée sans preuve, et un humain relit.
- **Contrôle des phrases du LLM :** il vérifie nombres, mois et noms propres, pas le sens. Une négation inversée peut passer.
- **Villes et pays sont reconnus par des listes** écrites à la main, en français et en anglais. Les autres villes dépendent des données
  structurées ou du LLM.
- **Droits :** `evaluation/annonces_c1.jsonl` contient des extraits de pages officielles. Le fichier `robots.txt` de chaque site a été
  respecté, mais les conditions d'utilisation n'ont pas été lues. Le dépôt étant public, ce fichier **n'est pas dans Git** : `python -m outils.reconstruire_annonces` le
  recrée. Des pages auront changé entre-temps, donc les chiffres de ce document peuvent bouger un peu.

---

## 7. Check-list de recette

Date de la démonstration : **à confirmer** (le jalon du 22 novembre est passé).

**Avant**

- [ ] Au moins 100 annonces relues : `python -m outils.valider_golden --nom <prénom>`
- [ ] 20 % des annonces relues par une deuxième personne (`--seconde`), puis `python -m outils.valider_golden --accord`
- [ ] `evaluation/jugements.csv` complété (10 lignes), puis `python -m outils.evaluer_recommandation`
- [ ] `evaluation/jugements_rag.csv` complété (30 réponses)
- [ ] Requêtes et questions de test relues, puis passées à `"annotation": "validated"` dans leurs fichiers `.jsonl`
- [ ] Thèmes validés par le fondateur
- [ ] `python -m outils.evaluer` relancé, rapport lu en équipe

**Le jour même**

- [ ] `python -m outils.verifier_tout` : 7 `PASS`
- [ ] `python -m outils.modeles tester` : tous les modèles choisis répondent
- [ ] Modèle déjà téléchargé sur l'ordinateur de démonstration ; essai fait Wi-Fi coupé
- [ ] `python -m outils.demo_bout_en_bout` déroulé une fois en entier
- [ ] Service lancé et `GET /v1/health` répond `"status":"ok"`
- [ ] Chaque membre sait dire ce qui est mesuré et ce qui ne l'est pas

---

## 8. Guide d'intégration (pour Luc)

```bash
python -m uvicorn ahead.service:app --port 8001
```

La documentation interactive est sur `http://localhost:8001/docs`. Les corps ci-dessous sont dans `samples/api/`.
Toutes les routes sauf `/v1/health` demandent l'en-tête `X-Internal-Key` dès que `AHEAD_INTERNAL_KEY` est défini.

| Route | Corps | Réponse |
|---|---|---|
| `GET /v1/health` | — | état, modèle, nombre de fiches |
| `GET /v1/models` | — | modèles actifs |
| `POST /v1/reload` | — | relit `donnees/evenements/` |
| `POST /v1/embed` | `{"texts": [...], "kind": "query"\|"passage"}` | vecteurs normalisés (384 nombres avec le modèle livré) |
| `POST /v1/rag/index` | `{"events": [C3...]}` **ou** `{"updated_since": "..."}` | indexés, inchangés, supprimés, refusés |
| `DELETE /v1/rag/index/{event_id}` | — | 204, même si la fiche est déjà absente |
| `POST /v1/search` | `{"query", "filters", "top_k"}` | fiches classées, avec passage et citation |
| `POST /v1/ask` | `{"question", "language"}` | réponse, citations, `found` |
| `POST /v1/recommend` | contrat C6 | raisons et actions, sans score |

```bash
CLE="X-Internal-Key: $AHEAD_INTERNAL_KEY"; JSON="Content-Type: application/json"; URL=http://localhost:8001
curl -X POST $URL/v1/rag/index -H "$CLE" -H "$JSON" --data-binary @samples/api/index.request.json
curl -X POST $URL/v1/search    -H "$CLE" -H "$JSON" --data-binary @samples/api/search.request.json
curl -X POST $URL/v1/ask       -H "$CLE" -H "$JSON" --data-binary @samples/api/ask.request.json
curl -X POST $URL/v1/recommend -H "$CLE" -H "$JSON" --data-binary @samples/api/recommend.request.json
```

**Réponse réelle de `/v1/ask`** (`samples/api/ask.response.json`)

```json
{
  "answer": "Paris AI Investors Summit : sommet du 16 mars 2027 au 17 mars 2027 ; lieu : Palais des Congrès, Paris, France. Prix : à partir de 290 EUR. [af36e791-53eb-5ed7-a932-ec55316b8d43]",
  "citations": [
    {
      "event_id": "af36e791-53eb-5ed7-a932-ec55316b8d43",
      "title": "Paris AI Investors Summit",
      "official_url": "https://example-summit.org/press/2027-dates",
      "verification_status": "verified",
      "source_urls": [
        "https://example-summit.org/press/2027-dates"
      ],
      "observed_at": "2026-11-08T06:02:11Z",
      "fields": [
        "title",
        "event_type",
        "start_date",
        "event_format",
        "verification_status",
        "city",
        "country_code",
        "is_free",
        "price_min",
        "price_max",
        "currency"
      ]
    }
  ],
  "unverified_cited": [],
  "found": true,
  "mode": "extractive",
  "warnings": [],
  "model": {
    "llm": null,
    "embedding": "intfloat/multilingual-e5-small"
  },
  "latency_ms": 11
}
```

**Format d'erreur**, le même pour toutes les routes :

```json
{"error": {"code": "UNAUTHORIZED", "message": "En-tête X-Internal-Key absent ou incorrect.", "details": [], "retryable": false}}
```

**À savoir**

- **Vue d'ensemble et code à copier.** Voir le [README, partie 4](../README.md#4-intégrer-dans-le-projet) et `outils/exemple_backend.py`.
- **Synchronisation.** Avec `updated_since`, le service appelle `GET {AHEAD_BACKEND_URL}/internal/events?updated_since=…&limit=200` et attend
  `{"items": [C3...], "next_cursor": "..." ou null}`. L'Annexe B ne précise pas cette enveloppe : **à confirmer par Luc**. Il faut envoyer
  tous les statuts de publication, pour que les fiches archivées sortent de l'index.
- **Recommandation.** Sans `events` dans la demande, le service utilise les événements déjà indexés : c'est le mode rapide. Avec `events`, il
  doit tous les vectoriser et peut dépasser une seconde.
- **Champs ajoutés par rapport à l'Annexe.** `actions` dans C6 ; `mode`, `warnings` et `citations[].fields` dans `/v1/ask` ; `passage` et
  `citation` dans `/v1/search` ; les codes de raison `date_soon`, `online_access` et `upcoming`.
- **`score` dans `/v1/search`** sert au tri interne et ne doit jamais être affiché.
- **pgvector plus tard.** Il suffit d'écrire une classe avec les méthodes de `IndexVectoriel` (`ahead/rag/index.py`).
