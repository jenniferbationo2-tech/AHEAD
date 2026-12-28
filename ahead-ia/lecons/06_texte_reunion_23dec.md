# Point du 23 décembre — texte à envoyer au fondateur

> Durée de lecture : 6 à 8 minutes.
> Les passages entre crochets [ ] sont des indications pour toi, pas à envoyer.
> Remplace les [X] par les chiffres réels du terminal avant d'envoyer.

---

## Bonjour,

Je vous fais un point complet sur l'avancement de la couche IA depuis notre dernière réunion
du 5 décembre.

Deux nouvelles importantes ce mois-ci : d'une part, **Élie ne fait plus partie du projet**.
D'autre part, en réponse à ça, j'ai repris sa partie moi-même et on a aujourd'hui
**beaucoup plus de données** qu'avant.

---

## 1. Ce qui a changé : on assure maintenant notre propre collecte

Jusqu'ici, on dépendait d'Élie pour nous livrer des annonces d'événements. Depuis son départ,
j'ai repris cette responsabilité directement dans le pôle IA.

La bonne nouvelle, c'est qu'on n'a pas eu besoin de scraper des centaines de sites à la main.
Il existe des sources publiques de très bonne qualité qu'on peut lire automatiquement.
J'en ai mis deux en place.

**Source 1 — Confs.tech** (déjà en place depuis novembre)
Un agenda de conférences tech publié sur GitHub sous licence MIT. Il couvrait surtout le
développement logiciel. Il nous donnait **55 conférences**, majoritairement en Europe.

**Source 2 — WikiCFP** (nouvelle, ajoutée cette semaine)
WikiCFP est la référence mondiale pour les **appels à communications scientifiques** (CFP =
Call For Papers). Des dizaines de milliers de chercheurs et organisateurs du monde entier y
publient leurs conférences : IA, cybersécurité, quantique, robotique, santé, fintech, startups…

J'ai écrit un script qui interroge WikiCFP sur **32 mots-clés** correspondant à nos 20 thèmes,
avec l'académique et l'investissement en priorité. Il scrape les fiches de conférence, extrait
les dates, les lieux, les deadlines CFP, et range tout dans notre format.

**Résultat :**
- **[X] événements** collectés sur WikiCFP
- Thèmes couverts : [coller la ligne « Thèmes : » du terminal]
- Continents couverts : [coller la ligne « Continents : » du terminal]

C'est un bond important par rapport à nos 55 conférences Confs.tech, qui ne couvrait
quasiment pas l'Afrique ni les événements académiques ou d'investissement.

---

## 2. Ce que ça change pour le moteur de recommandation

Le moteur tourne sur toutes les données disponibles. Avec WikiCFP, on a maintenant :

- Des **conférences académiques** (IEEE, ACM, NeurIPS, ICML...) pour le profil
  « étudiante chercheuse » qui avait une précision de 0,20 — ce profil devrait s'améliorer.
- Des événements sur des thèmes absents auparavant : **quantique, semi-conducteurs,
  spatial, défense, edtech**.
- Une **couverture mondiale** : Asie, Afrique, Moyen-Orient, Amérique du Sud.
- Des **deadlines CFP** pour le profil « proposer une intervention ».

Je relancerai la mesure de précision dès que j'aurai refait les jugements sur les nouvelles données.

---

## 3. Ce qui reste à faire

Je veux être transparent sur ce qui n'est pas encore fait, parce que ça a des conséquences
sur le planning.

**Court terme :**

1. **Brancher le moteur sur l'API de Luc** : transformer `recommander()` en service HTTP
   que le backend peut appeler. Besoin d'un point avec Luc pour fixer le format.
2. **Source complémentaire pour l'investissement / VC** : WikiCFP couvre bien l'académique,
   mais les événements de capital-risque (Slush, Web Summit, VivaTech) ne s'y trouvent pas.
   J'ai identifié Lu.ma comme source candidate — c'est la prochaine à intégrer.
3. **Relancer l'évaluation** (précision@5) sur les nouvelles données pour avoir des chiffres
   fiables.
4. **Recommandation d'action** : en plus de l'événement, dire quoi faire (s'inscrire,
   proposer une intervention, se préparer).

**Moyen terme :**
- Garde-fous et fiche technique du moteur.
- Chaîne d'extraction LLM (annonce brute → fiche candidate C2) : toujours en pause.
- Similarité sémantique via le service de Jaurès, dès qu'il est disponible.

---

## 4. Mes limites honnêtes

- **WikiCFP couvre bien l'académique**, mais le VC et les grands salons tech (Consumer
  Electronics Show, VivaTech...) ne s'y trouvent pas. Il faudra une source de plus.
- **Les thèmes sont attribués par règles** (mots-clés dans le titre), pas par compréhension
  du texte. C'est rapide mais imparfois imprécis.
- **La mesure reste petite** : 3 profils, une seule relectrice. Il faudra élargir avant
  de tirer des conclusions définitives.

---

## 5. Question pour vous

**Thème « Développement logiciel » :** 55 % des conférences de Confs.tech (JavaScript, Java,
DevOps...) n'entrent dans aucun de nos 20 thèmes. Faut-il ajouter ce thème, ou on assume
qu'AHEAD ne couvre pas ce public ? Cette décision conditionne le volume de données disponibles
pour la recommandation.

---

Bonne fin d'année à tous, et à très vite pour la suite.

Jennifer
