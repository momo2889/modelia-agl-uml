# Phase 3 : Construction — Rapport d'avancement (Itération C1 + socle C2/C3)

- **Projet** : AGL de modélisation UML piloté par l'IA (IPDL — ESP / UCAD — DIC 2)
- **Phase** : Phase 3 — Construction
- **Objectif** : Livrer un noyau logiciel utilisable de bout en bout (génération multi-diagrammes, analyse, validation, édition interactive, persistance, sécurité, exports).

---

## 1. Composants livrés

### A. Moteur UML multi-diagrammes (`prototypes/`)
- [`uml_schema.py`](../../prototypes/uml_schema.py) : schéma pivot v1.1 pour **5 types** (`class`, `use_case`, `sequence`, `activity`, `state`).
- [`validator.py`](../../prototypes/validator.py) : validation structurelle et sémantique complète pour les **5 types** (cycles d'héritage / `include`, références inconnues, multiplicités, nœuds initiaux/finaux, gardes de décision).
- [`plantuml_exporter.py`](../../prototypes/plantuml_exporter.py) : export PlantUML déterministe pour les **5 types**.
- [`prompts.py`](../../prototypes/prompts.py) : prompts structurés spécialisés pour chacun des 5 types + analyse (**UC2**), réparation (**UC1 A2**), dialogue (**UC4**), explication (**UC6**) et évaluation (**UC7**).
- [`ai_gateway.py`](../../prototypes/ai_gateway.py) : `PasserelleIA` sécurisée (en-tête `x-goog-api-key`, redaction d'URL, retry 429/500/503/504, timeout 15 s, secours configurable).

### B. Backend métier, persistance et sécurité (`backend/`)
- [`config.py`](../../backend/config.py) : configuration centralisée via `.env`.
- [`security.py`](../../backend/security.py) : hashage `PBKDF2-HMAC-SHA256` et jetons **JWT HS256**.
- [`database.py`](../../backend/database.py) : persistance relationnelle alignée sur [`E2_schema_db.sql`](../elaboration/E2_schema_db.sql) (SQLite locale immédiate, compatible migration PostgreSQL).
- [`java_exporter.py`](../../backend/java_exporter.py) : génération de code Java (**UC14** : classes, classes abstraites, interfaces, énumérations, héritage, associations/listes).
- [`services.py`](../../backend/services.py) : contrôleurs métier couvrant **UC1 à UC16**, incluant le **cloisonnement strict de l'administrateur** (accès refusé aux diagrammes utilisateurs).

### C. Interface web interactive testable immédiatement (`demo_server.py` + `demo_web/`)
- Support visuel SVG des **5 types de diagrammes** (`class`, `use_case`, `sequence`, `activity`, `state`).
- **Corrections ergonomiques issues du test utilisateur** :
  - Mesure réelle de la largeur du texte (`canvas.measureText`) : plus aucun débordement de signatures de méthodes hors des boîtes.
  - Auto-layout dynamique par colonnes/lignes basé sur les tailles réelles : plus aucun chevauchement entre classes.
  - Nettoyage des incohérences obsolètes lors du changement d'énoncé.
- Boutons directs : **Analyser (UC2)**, **Générer (UC1)**, **Corriger en dialoguant (UC4)**, **Éditer à la souris (UC5)**, **Expliquer (UC6)**, **Évaluer (UC7)**, **Historique (UC8)**, **Java (UC14)**, **PlantUML / SVG / JSON (UC10)**.

---

## 2. Vérification et tests réalisés

| Suite de tests | Fichier | Couverture |
| :--- | :--- | :--- |
| Validateur UML & export PlantUML | `prototypes/test_validator.py` | 14 tests (classes, multiplicités, cycles, références) |
| Passerelle IA & pipelines P1/P3 | `prototypes/test_ai_pipeline.py` | 11 tests (retry auto, secours, sécurité clé API, 503) |
| Multi-diagrammes (5 types) | `prototypes/test_multidiagram.py` | 6 tests (`class`, `use_case`, `sequence`, `activity`, `state`) |
| Serveur web local | `prototypes/test_demo_server.py` | 4 tests d'intégration HTTP |
| Backend complet & sécurité | `backend/test_backend.py` | 2 tests E2E (JWT, RBAC, partage, confidentialité admin, UC1–UC16) |

---

## 3. Prochaine étape (Itération C2 / C3 → Transition T1)
1. Brancher l'authentification JWT, les projets/versions persistés, le partage (`UC9`) et l'espace admin (`UC15`/`UC16`) directement dans l'interface web.
2. Migrer la couche HTTP vers **FastAPI** (`backend/requirements.txt`) et **PostgreSQL** lors de l'installation des paquets.
3. Tester les **20 énoncés corrigés + 10 énoncés piégés** et préparer la soutenance finale (**Transition T1**).
