# CarbonLedger AI

Plateforme de pilotage **financier et carbone** pour PME et entreprises
industrielles. Elle rapproche dépenses, coût total de possession (TCO) et
émissions de gaz à effet de serre pour éclairer les décisions d'investissement,
suivre un plan d'action et produire des rapports professionnels.

> **Principe fondateur** : tous les calculs financiers et carbone sont réalisés
> par des moteurs Python déterministes et testés. L'assistant IA ne calcule
> rien : il interprète uniquement des résultats déjà calculés. Il ne doit ni
> inventer de chiffres, ni citer de sources externes, ni fabriquer de facteurs
> d'émission.

---

## 1. Périmètre fonctionnel

| Module | Contenu |
|---|---|
| **Tableau de bord** | KPI financiers, carbone et pilotage, graphiques, points d'attention, accès rapides. |
| **Profil de l'entreprise** | Identité, devise, période d'analyse, objectifs, logo, membres. |
| **Analyse financière et carbone** | Saisie unitaire, import Excel/CSV avec contrôle, opérations, synthèse par catégorie, traçabilité des facteurs. |
| **Comparateur d'investissements** | Jusqu'à 5 options, TCO, TCO actualisé, coût annualisé, émissions d'usage et de fabrication, ROI, délai de récupération, coût d'abattement. |
| **Simulateur de scénarios** | Hypothèses explicites (prix, volumes, consommation, facteurs, prix interne du carbone), comparaison initial/optimiste/pessimiste, sauvegarde. |
| **Assistant IA** | Conversation persistée, contexte calculé, mode LLM ou synthèse déterministe, contrôle des nombres non retrouvés dans le contexte. |
| **Plan d'action** | Actions priorisées, responsables, échéances, coûts, économies et réductions estimées, suggestions avec hypothèse explicite. |
| **Suivi des performances** | Prévisions mensuelles, réalisations, écarts favorables/défavorables, taux d'objectifs atteints. |
| **Rapports et exportations** | PDF (couverture, sommaire paginé, tableaux, graphiques, hypothèses, sources, incertitudes, recommandations, plan d'action) et Excel multi-feuilles. |
| **Paramètres** | Entreprise, compte et mot de passe, membres et rôles, bibliothèque des facteurs, exports complets, jeu de démonstration, journal d'audit. |
| **Accueil public** | Présentation, connexion, inscription, réinitialisation du mot de passe. |

---

## 2. Audit initial et décisions d'architecture

Le répertoire de travail était **vide** au démarrage : aucun code, aucune base,
aucun historique Git à préserver. L'application a donc été construite de zéro.
Les décisions suivantes ont été prises et sont assumées :

1. **Séparation stricte calcul / IA.** `carbonledger/calculations/` contient les
   moteurs purs, sans Streamlit ni base. `services/` orchestre les règles
   métier. `views/` ne fait que de l'affichage et de la collecte de saisie.
2. **Pas de dossier `pages/` à la racine.** Streamlit détecte automatiquement
   un dossier `pages/` et créerait une navigation parallèle contournant
   l'authentification. Les modules d'écran sont donc dans
   `carbonledger/views/`, routés par `app.py` après contrôle de session.
3. **Persistance réelle.** Toutes les données métier sont en base via
   SQLAlchemy (SQLite par défaut, PostgreSQL via `DATABASE_URL`). La session
   Streamlit ne contient que des identifiants et des états d'interface.
4. **Multi-entreprise par appartenance.** `Membership(user_id, company_id,
   role)` permet à un utilisateur d'appartenir à plusieurs entreprises avec des
   rôles différents. Aucun `company_id` global sur l'utilisateur.
5. **Traçabilité des facteurs.** Chaque opération conserve une « photographie »
   du facteur utilisé (nom, valeur, unité, source, incertitude). Une
   modification de la bibliothèque ne réécrit pas l'historique ; un bouton
   explicite permet de recalculer les opérations avec les facteurs actuels.
6. **Démonstration isolée.** Le jeu de démonstration crée une entreprise
   distincte marquée `is_demo=True`. Il n'est jamais injecté dans les données
   réelles et peut être supprimé depuis les paramètres.
7. **Pas de boutons décoratifs.** Chaque contrôle a un effet réel : calcul,
   enregistrement, export, navigation ou confirmation. Les actions destructives
   demandent une confirmation explicite.
8. **Aucune donnée fictive présentée comme réelle.** Les facteurs sont
   documentés avec source, année, géographie, qualité, incertitude et statut de
   vérification. Les ratios monétaires sont marqués « Faible » et « à
   calibrer ».

---

## 3. Structure du projet

```
app.py                              # point d'entrée Streamlit et routeur
requirements.txt
.env.example
.streamlit/config.toml
assets/styles.css                   # identité visuelle
carbonledger/
  config.py                         # constantes, devises, unités, rôles, formatage
  auth.py                           # session, contexte, permissions
  database/
    models.py                       # modèles SQLAlchemy
    connection.py                   # moteur, sessions, initialisation, healthcheck
    operations.py                   # repository (utilisateurs, données, audit)
    seed_factors.py                 # bibliothèque initiale documentée
  calculations/
    financial.py                    # TCO, VAN, TRI, écarts, ROI
    carbon.py                       # émissions physiques et monétaires, unités
    scenarios.py                    # base annuelle et scénarios déterministes
  services/
    ledger_service.py               # règles métier, agrégations, KPI
    demo_data.py                    # jeu de démonstration isolé
    import_service.py               # lecture, validation et import Excel/CSV
    insights_service.py             # contexte analytique, réponses locales
    ai_service.py                   # appel LLM encadré, repli déterministe
    report_service.py               # PDF ReportLab et Excel openpyxl
    mail_service.py                 # SMTP facultatif
  components/
    theme.py                        # composants d'interface
    charts.py                       # graphiques Plotly
    tables.py                       # tableaux et exports
    sidebar.py                      # navigation et sélection d'entreprise
  views/                            # écrans (pas de pages/ racine)
    public.py dashboard.py company_profile.py financial_analysis.py
    investment_comparator.py scenario_simulator.py ai_assistant.py
    action_plan.py performance_tracking.py reports.py settings.py
tests/                              # tests pytest
docs/FORMULES.md                    # formules et conventions détaillées
```

---

## 4. Installation locale

Prérequis : **Python 3.11 ou 3.12** (testé avec 3.12.10), `pip`, accès réseau
pour installer les dépendances.

### Windows (PowerShell)

```powershell
cd C:\Users\admin\Desktop\app
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

L'application est ensuite accessible sur `http://localhost:8501`.

Au premier lancement :

1. créez un compte depuis l'onglet **Créer un compte** ;
2. l'inscription crée automatiquement l'entreprise et le rôle
   **Administrateur** ;
3. complétez le profil (devise, période, objectifs) ;
4. saisissez ou importez des opérations, ou chargez le jeu de démonstration
   depuis le tableau de bord ou les paramètres.

### Base de données

- **Par défaut** : SQLite dans `data/carbonledger.db` (répertoire créé
  automatiquement).
- **PostgreSQL** : renseignez `DATABASE_URL`, par exemple
  `postgresql+psycopg://user:password@host:5432/carbonledger`, puis installez
  le pilote correspondant (`pip install "psycopg[binary]"`).
- Les tables sont créées automatiquement au démarrage (`create_all`). Il n'y a
  pas encore de migrations Alembic : pour un schéma évolutif en production,
  ajoutez Alembic avant les montées de version majeures.

---

## 5. Configuration des secrets

Copiez `.env.example` vers `.env` et renseignez uniquement les variables
nécessaires. `.env` et `.streamlit/secrets.toml` sont exclus de Git.

| Variable | Rôle | Obligatoire |
|---|---|---|
| `DATABASE_URL` | URL SQLAlchemy (PostgreSQL ou SQLite) | Non |
| `CARBONLEDGER_DATA_DIR` | Répertoire des données locales | Non |
| `AI_API_KEY` ou `OPENAI_API_KEY` | Clé de l'API de modèle de langage | Non |
| `AI_MODEL` | Nom du modèle (défaut `gpt-4o-mini`) | Non |
| `AI_BASE_URL` | Point d'accès compatible OpenAI | Non |
| `SMTP_HOST`, `SMTP_PORT` | Serveur d'envoi | Non |
| `SMTP_USER`, `SMTP_PASSWORD` | Identifiants SMTP | Non |
| `SMTP_FROM` | Expéditeur affiché | Non |

**Sans clé IA**, l'assistant fonctionne en mode déterministe : il met en forme
les valeurs calculées, sans génération de texte par modèle. C'est le mode par
défaut, sûr et reproductible.

**Sans SMTP**, la réinitialisation de mot de passe affiche le jeton uniquement
dans la session locale, avec un avertissement explicite. Ce mode est réservé au
développement.

Les clés ne sont jamais affichées dans l'interface. Elles sont lues depuis
l'environnement ou `st.secrets`, et ne sont jamais écrites en base.

---

## 6. Déploiement sur Streamlit Community Cloud

1. Poussez le projet dans un dépôt GitHub **privé** (recommandé) ou public.
2. Sur [share.streamlit.io](https://share.streamlit.io), créez une application :
   - dépôt : votre dépôt ;
   - branche : `main` ;
   - fichier principal : `app.py` ;
   - version Python : 3.12 si disponible.
3. Dans **Settings → Secrets**, collez un TOML :

```toml
DATABASE_URL = "postgresql+psycopg://user:password@host:5432/carbonledger"
AI_API_KEY = "sk-..."
AI_MODEL = "gpt-4o-mini"
AI_BASE_URL = "https://api.openai.com/v1"

# Facultatif
SMTP_HOST = "smtp.example.com"
SMTP_PORT = "587"
SMTP_USER = "no-reply@example.com"
SMTP_PASSWORD = "..."
SMTP_FROM = "no-reply@example.com"
```

4. Ajoutez `psycopg[binary]` à `requirements.txt` si vous utilisez PostgreSQL.
5. Déployez, puis créez le premier compte depuis l'application.

### Limites importantes de l'hébergement

- Le système de fichiers de Streamlit Cloud est **éphémère** : SQLite y perd
  ses données à chaque redéploiement ou réveil. Utilisez **PostgreSQL** pour
  toute donnée réelle.
- Streamlit Cloud peut mettre l'application en veille ; les données doivent
  donc vivre dans une base externe.
- Un seul processus : les traitements longs (génération PDF) doivent rester
  raisonnables. Le PDF est limité à 250 lignes d'annexe.
- Sauvegardez la base PostgreSQL selon la politique de votre hébergeur.

---

## 7. Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Les tests couvrent :

- conversions d'unités et calculs physiques/monétaires ;
- incertitudes et agrégations ;
- TCO, actualisation, remplacements, VAN, TRI, écarts, ROI, coût d'abattement ;
- scénarios (hypothèses nulles, variation de prix, prix interne du carbone) ;
- import (nombres français, dates, catégories, validation, modèle Excel) ;
- base de données, hachage des mots de passe, jetons de réinitialisation ;
- création du jeu de démonstration, contexte analytique, génération PDF/Excel.

Les tests utilisent une base SQLite temporaire et ne touchent pas aux données
réelles.

---

## 8. Jeu de démonstration

Le jeu de démonstration crée une entreprise fictive :
**« Atelier Mécanique Atlas (démo) »**, avec 12 mois d'opérations, des facteurs
monétaires spécifiques en MAD, trois options d'investissement, cinq actions et
36 enregistrements de performance.

Il est :

- **séparé** de l'entreprise réelle ;
- **identifié** par un bandeau dans tous les modules et une mention dans les
  rapports PDF ;
- **supprimable** depuis Paramètres → Données et démonstration.

Aucune donnée de démonstration n'est présentée comme un résultat réel.

---

## 9. Sécurité et permissions

- Mots de passe hachés avec **PBKDF2-SHA256**, 260 000 itérations, sel aléatoire.
- Jetons de réinitialisation hachés en SHA-256, durée de vie 30 minutes, usage
  unique.
- Rôles : Administrateur, Responsable financier, Responsable environnemental,
  Utilisateur standard. Les permissions sont vérifiées côté serveur dans chaque
  module.
- Protection contre la suppression du dernier administrateur et contre le
  retrait de son propre accès.
- Journal d'audit des actions sensibles (création, modification, import,
  rapports, membres, facteurs).
- Clés API et SMTP jamais affichées ni stockées en base.
- Validation des saisies : montants positifs, unités compatibles, devises
  cohérentes, catégories du référentiel, périodes valides.

### Limites de sécurité connues

- Pas encore de limitation de tentatives de connexion (rate limiting).
- Pas encore d'authentification à deux facteurs.
- Pas de politique de complexité de mot de passe au-delà de 8 caractères.
- Le contrôle des nombres de l'assistant IA est heuristique : il signale les
  valeurs absentes du contexte, il ne garantit pas à lui seul l'absence de
  toute hallucination. Le prompt système et le repli déterministe réduisent ce
  risque.

---

## 10. Choix de conception et écarts assumés

| Sujet | Décision | Raison |
|---|---|---|
| Navigation | `carbonledger/views/` + routeur `app.py` | Éviter la navigation automatique `pages/` qui contournerait l'authentification. |
| Calculs | Moteurs Python purs | Testabilité, reproductibilité, séparation stricte avec l'IA. |
| Facteurs | Bibliothèque documentée + facteurs d'entreprise | Traçabilité et adaptation au contexte, sans inventer de source. |
| Monétaire | Méthode distincte, signalée | Ne pas présenter une estimation grossière comme une mesure physique. |
| Démonstration | Entreprise séparée | Ne jamais mélanger fictif et réel. |
| PDF | ReportLab | Contrôle complet de la mise en page, sans dépendance à un service externe. |
| Excel | openpyxl | Feuilles nommées, en-têtes stylés, formats numériques. |
| IA | OpenAI-compatible + repli local | Fonctionne sans clé, évite le blocage et limite l'invention. |

---

## 11. Maintenance et évolution

- **Sauvegarde** : dump PostgreSQL régulier, ou copie du fichier SQLite et du
  répertoire `data/` (logos).
- **Mise à jour des facteurs** : Paramètres → Facteurs d'émission. Chaque
  modification est historisée. Les opérations existantes conservent l'ancienne
  valeur jusqu'à un recalcul explicite.
- **Ajout d'un module** : créer `carbonledger/views/mon_module.py`, ajouter la
  clé dans `NAV_ITEMS` (`components/sidebar.py`), puis vérifier les permissions.
- **Ajout d'un indicateur de performance** : compléter
  `PERFORMANCE_INDICATORS` dans `config.py` et la logique de sens dans
  `ledger_service.performance_rows`.
- **Migrations** : avant de faire évoluer les modèles en production, introduire
  Alembic et versionner les migrations.
- **Tests** : exécuter `pytest` avant tout déploiement. Les formules sont
  documentées dans `docs/FORMULES.md`.

---

## 12. Avertissement

CarbonLedger AI est un outil d'aide à la décision. Les résultats sont des
**estimations calculées** à partir des données saisies et de facteurs
documentés. Ils ne constituent ni un audit, ni une certification, ni un conseil
financier personnalisé. Les facteurs d'émission doivent être vérifiés dans leur
édition en cours avant tout usage réglementaire (bilan GES, CSRD, etc.).
