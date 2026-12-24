# Preuve du Processus Unifié : Matrice de traçabilité et Modèle d'analyse (BCE)

Ce document complète les artefacts d'Inception ([`Rapport_Phase_Inception_AGL_UML_v9.docx`](../../Rapport_Phase_Inception_AGL_UML_v9.docx)) et d'Élaboration ([`Rapport_Phase_Elaboration_J2.md`](./Rapport_Phase_Elaboration_J2.md)) pour **prouver formellement** que chaque exigence, fonctionnalité et cas d'utilisation est relié jusqu'au code et aux tests automatisés.

---

## 1. Respect des 4 phases du Processus Unifié (Preuves vérifiables)

| Phase UP | Itérations | Jalon | Question UP | Livrables produits dans le dépôt |
| :--- | :---: | :--- | :--- | :--- |
| **1. Inception** | I1 | J1 — Objectifs du cycle de vie | Le projet est-il faisable ? | `Rapport_Phase_Inception_AGL_UML_v9.docx` (11 artefacts d'ébauche) |
| **2. Élaboration** | E1, E2 | J2 — Architecture du cycle de vie | L'architecture et les risques sont-ils maîtrisés ? | `E1_fiches_UC2_UC3.md`, `E1_bilan_prototypes.md`, `E2_fiches_UC5_UC8_a_UC12.md`, `E2_schema_db.sql`, `E2_api_rest.md`, `E2_etude_volet_processus.md`, `E2_traceabilite_et_analyse_BCE.md`, `Rapport_Phase_Elaboration_J2.md` |
| **3. Construction** | C1, C2, C3 | J3 — Capacité opérationnelle initiale | Le logiciel complet fonctionne-t-il ? | `Rapport_Iteration_C1.md`, `Rapport_Iteration_C2_C3.md`, `prototypes/`, `backend/`, `app_server.py`, `web/` |
| **4. Transition** | T1 | J4 — Livraison du produit | Est-il prêt, testé et documenté pour l'utilisateur ? | `Plan_de_Tests_et_Recette_T1.md` + suites de tests automatisés |

---

## 2. Matrice de traçabilité complète (F1–F17 ↔ UC ↔ Backend ↔ Interface ↔ Tests)

| Code | Fonctionnalité | UC | Priorité | Contrôleur / Fichier | Route API | Écran `web/` | Preuve de test |
| :--- | :--- | :--- | :---: | :--- | :--- | :--- | :--- |
| F1 | Saisir un texte ou choisir un exemple | UC1, UC2 | 1 | `services.py` | `/ai/analyze`, `/ai/generate` | Studio (étape 1) | `test_backend.py`, `test_app_server.py` |
| F2 | Analyser le texte et signaler les incohérences | UC2 | 1 | `p3_text_analysis.py` | `POST /ai/analyze` | Studio (Vérifier) | `test_ai_pipeline.py`, P3 Gemini 5/5 |
| F3 | Générer un diagramme UML (5 types) | UC1 | 1 | `p1_text_to_diagram.py` | `POST /ai/generate` | Studio (étapes 2–3) | `test_multidiagram.py`, P1 Gemini 95,7 % |
| F4 | Valider le diagramme (syntaxe & règles UML) | UC3 | 1 | `validator.py` | `POST /ai/validate` | Pastille statut | `test_validator.py` (14 tests) |
| F5 | Afficher un vrai diagramme éditable | UC1, UC5 | 1 | `web/app.js` (SVG) | `GET /diagrams/{id}` | Studio (canvas) | `node --check web/app.js` |
| F6 | Corriger en dialoguant avec l'IA | UC4 | 2 | `services.chat_correct` | `POST /diagrams/{id}/ai-correct` | Barre flottante IA | `test_demo_server.py` |
| F7 | Ajuster à la souris (option avancée) | UC5 | 2 | `services.save_diagram_edit` | `PUT /diagrams/{id}` | Menu Plus → Édition | `test_backend.py` |
| F8 | Gérer projets et historique des versions | UC8 | 2 | `database.py`, `services.py` | `/projects`, `/versions` | Dashboard + Versions | `test_backend.py`, `test_app_server.py` |
| F9 | Partager (lecture seule / modification) | UC9 | 2 | `services.share_diagram` | `/diagrams/{id}/shares` | Modale Partager | `test_backend.py`, `test_app_server.py` |
| F10 | Exporter (SVG, PlantUML, JSON) | UC10 | 2 | `plantuml_exporter.py` | `/diagrams/{id}/export` | Menu Exporter ▾ | `test_backend.py` |
| F11 | Créer un compte et se connecter (JWT) | UC11, UC12 | 2 | `security.py`, `services.py` | `/auth/register`, `/auth/login` | Écran Connexion | `test_backend.py`, `test_app_server.py` |
| F12 | Faire expliquer un modèle par l'IA | UC6 | 3 | `services.explain_diagram` | `POST /diagrams/{id}/ai-explain` | Bouton Comprendre | `test_backend.py` |
| F13–14 | Évaluer / comparer un diagramme | UC7 | 3 | `services.evaluate_diagram` | `POST /diagrams/{id}/ai-evaluate` | Bouton Évaluer | `test_backend.py` |
| F15 | Palette / création manuelle (**option bonus**) | UC13 | Bonus | Relégué en mode optionnel | `PUT /diagrams/{id}` | Menu Plus | Hors priorité v1 (consigne prof.) |
| F16 | Générer le code Java (option) | UC14 | 3 | `java_exporter.py` | `GET .../export?format=java` | Menu Exporter ▾ | `test_backend.py` |
| F17 | Administrer comptes & usage IA | UC15, UC16 | 3 | `services.admin_*` | `/admin/users`, `/admin/ai-usage` | Console Admin | `test_backend.py`, `test_app_server.py` |

---

## 3. Modèle d'analyse BCE — Diagrammes de séquence clés

### A. Générer un diagramme à partir d'un texte (UC1 + UC2 + UC3)

```mermaid
sequenceDiagram
    actor U as Utilisateur
    participant B as StudioWeb (Frontière)
    participant C as BackendServices (Contrôle)
    participant P as PasserelleIA (Frontière ext.)
    participant V as ValidateurUML (Contrôle)
    participant DB as BaseDonnees (Entités)

    U->>B: Saisit son texte et choisit le type UML
    B->>C: POST /api/v1/ai/analyze
    C->>P: Analyse sémantique (UC2)
    P-->>C: Liste d'incohérences (JSON)
    C->>DB: Enregistre Requête + Incohérences
    C-->>B: Retourne alertes et suggestions
    U->>B: Clique « Créer mon diagramme »
    B->>C: POST /api/v1/ai/generate
    loop 1 essai initial + 2 corrections max
        C->>P: Prompt structuré selon type UML
        P-->>C: Diagramme JSON candidat
        C->>V: Valider structure & règles UML (UC3)
    end
    V-->>C: ValidationResult (is_valid = true)
    C->>DB: Crée Diagramme + VersionDiagramme v1 + ai_call_logs
    C-->>B: Diagramme validé + PlantUML
    B-->>U: Affiche le diagramme interactif
```

### B. Partager un diagramme avec droits fins (UC9)

```mermaid
sequenceDiagram
    actor P as Propriétaire
    actor D as Destinataire
    participant UI as ModalePartage (Frontière)
    participant API as BackendServices (Contrôle)
    participant DB as BaseDonnees (Entités)

    P->>UI: Saisit email + choisit « Lecture seule » ou « Modification »
    UI->>API: POST /api/v1/diagrams/{id}/shares
    API->>API: Vérifie rôle != admin et owner_id == P.id
    API->>DB: Upsert Partage (diagram_id, recipient_id, permission)
    API-->>UI: Confirmation du partage
    D->>API: PUT /api/v1/diagrams/{id}
    alt permission == read
        API-->>D: HTTP 403 Forbidden (modification refusée)
    else permission == write
        API->>DB: Crée une nouvelle version (historique conservé)
        API-->>D: HTTP 200 OK (v2 enregistrée)
    end
```

### C. Cloisonnement de l'administrateur (Sécurité UC15 / UC16)

- Un utilisateur de rôle `admin` authentifié par JWT accède **exclusivement** à `/api/v1/admin/users` et `/api/v1/admin/ai-usage`.
- Toute tentative d'accès à `/api/v1/projects`, `/api/v1/diagrams/{id}` ou `/api/v1/diagrams/{id}/export` retourne systématiquement **`HTTP 403 Forbidden`**.
- La table `ai_call_logs` enregistre uniquement des métadonnées techniques (`provider`, `model`, `operation`, `latency_ms`, `success`, `used_fallback`), **jamais** le texte ni le contenu UML.
