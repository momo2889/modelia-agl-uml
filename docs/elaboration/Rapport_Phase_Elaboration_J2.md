# Phase 2 : Élaboration — Rapport de Jalon J2 (« Architecture du cycle de vie »)

- **Projet** : AGL de modélisation UML piloté par l'IA (IPDL — ESP / UCAD — DIC 2)
- **Phase présentée** : Phase 2 : Élaboration (Itérations E1 et E2, semaines 3 à 6)
- **Jalon visé** : **J2 — Architecture du cycle de vie**
- **Statut** : Prêt pour validation et passage en Phase 3 (Construction)

---

## 1. Objectifs de la phase et livrables produits

Conformément au Processus Unifié simplifié du cours et au plan de la section 11 du rapport d'Inception :

| Objectif UP | Réponse livrée | Document / Preuve |
| :--- | :--- | :--- |
| Détailler ~80 % des besoins (rangs 1 & 2 + partage) | **10/16 cas d'utilisation détaillés** (UC1, UC2, UC3, UC4, UC5, UC8, UC9, UC10, UC11, UC12) | [`E1_fiches_UC2_UC3.md`](./E1_fiches_UC2_UC3.md), [`E2_fiches_UC5_UC8_a_UC12.md`](./E2_fiches_UC5_UC8_a_UC12.md) |
| Réduire les risques critiques (R1, R2, R3) par prototypage | Prototypes **P1, P2, P3** exécutés sur **`gemini-2.5-flash`** (rappel 95,7 %, détection 5/5) | [`E1_bilan_prototypes.md`](./E1_bilan_prototypes.md) |
| Figer le format d'échange interne et l'architecture | **ADR-001** (JSON pivot UML multi-diagrammes) + **API REST / JSON** + **Schéma PostgreSQL** | [`E2_schema_db.sql`](./E2_schema_db.sql), [`E2_api_rest.md`](./E2_api_rest.md) |
| Clarifier le volet « accompagnement du processus » (R8) | Maintenu hors v1 avec architecture extensible | [`E2_etude_volet_processus.md`](./E2_etude_volet_processus.md) |

---

## 2. Raffinement du modèle de domaine et extension multi-diagrammes

Le format pivot JSON initialement centré sur le diagramme de classes (v1.0) a été **étendu à la version v1.1** afin de couvrir explicitement **5 types de diagrammes UML** :
1. **`class`** — diagramme de classes (périmètre v1)
2. **`use_case`** — diagramme de cas d'utilisation (périmètre v1)
3. **`sequence`** — diagramme de séquence (périmètre v1)
4. **`activity`** — diagramme d'activités (périmètre v1)
5. **`state`** — diagramme d'états-transitions *(extension bonus ajoutée pour renforcer la couverture pédagogique)*

Chaque type possède : son prompt dédié (`prototypes/prompts.py`), ses règles de validation sémantique (`prototypes/validator.py`), et son export PlantUML déterministe (`prototypes/plantuml_exporter.py`).

---

## 3. Décisions d'architecture (ADR)

- **ADR-001 (Format pivot JSON UML)** : l'IA ne génère jamais de PlantUML brut comme source de vérité ; elle produit un JSON pivot validé, éditable dans le navigateur, puis converti déterministement vers PlantUML et vers Java.
- **ADR-002 (Sécurité & confidentialité)** :
  - Clé API transmise uniquement côté serveur via l'en-tête HTTP `x-goog-api-key` et masquée dans les logs.
  - Mots de passe hashés (`PBKDF2-HMAC-SHA256` en stdlib dev / `bcrypt` en déploiement PostgreSQL), sessions signées **JWT HS256**.
  - **Cloisonnement administrateur** : l'administrateur gère les comptes (`UC15`) et consulte les métriques IA anonymisées (`UC16`), mais **n'a jamais accès au contenu des diagrammes utilisateurs** (`HTTP 403`).
- **ADR-003 (Résilience IA — Risque R3)** : `PasserelleIA` interchangeable (`gemini`, `mistral`, `openai`, `ollama`, `mock`), retry automatique avec backoff sur erreurs HTTP `429/500/503/504`, timeout 15 s et modèle de secours configurable.

---

## 4. État actualisé des risques critiques

| ID | Risque | Statut après Élaboration |
| :--- | :--- | :--- |
| **R1** | Modèles faux / incohérences ratées | **Réduit** (95,7 % rappel P1 ; 5/5 pièges P3 sur Gemini 2.5 Flash) |
| **R2** | Code invalide produit par l'IA | **Réduit** (validateur déterministe couvrant les 5 types + 2 corrections auto) |
| **R3** | Indisponibilité API / quota | **Réduit** (retry 503 validé en réel + `PasserelleIA` + modèle de secours) |
| **R4** | Confidentialité des données | **En cours** (option Ollama prête + logs anonymisés UC16) |
| **R5** | Complexité de l'éditeur graphique | **Réduit** (rendu SVG interactif + auto-layout dynamique sans chevauchement) |

---

## 5. Décision du jalon J2
Tous les critères de l'Élaboration sont satisfaits : architecture validée, risques critiques maîtrisés par mesures réelles, contrat d'API et modèle de données complets. **Passage validé vers la Phase 3 : Construction (Itérations C1, C2, C3).**
