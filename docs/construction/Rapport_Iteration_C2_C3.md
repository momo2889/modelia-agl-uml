# Phase 3 : Construction — Rapport des Itérations C2 et C3 (« Modelia »)

- **Projet** : AGL de modélisation UML piloté par l'IA (**Modelia**) — IPDL, ESP / UCAD, DIC 2
- **Jalon visé** : **J3 — Capacité opérationnelle initiale**
- **Statut** : Application complète opérationnelle de bout en bout (prête pour recette Transition T1)

---

## 1. Refonte complète orientée utilisateur débutant (Ergonomie & Esthétique)

Le premier prototype technique (`demo_server.py` / `demo_web/`) servait uniquement à valider l'intégration Gemini et le moteur multi-diagrammes. Pour le produit livré (**`app_server.py` + `web/`**), l'interface a été entièrement reconstruite autour d'une personne **qui n'a jamais fait d'UML** :

- **Vocabulaire clair et naturel** : disparition des codes académiques (`UC1`, `UC2`, `UC3`, `ValidateurUML`) de l'interface principale.
- **Parcours guidé en 3 temps** :
  1. *Expliquez votre idée* (avec 6 exemples concrets prêts en 1 clic, dont un exemple contenant une contradiction volontaire).
  2. *Choisissez le type de vue* avec une explication en une phrase sous chaque carte (**Classes** : *les objets et leurs liens* · **Cas d'utilisation** : *qui fait quoi ?* · **Séquence** : *dans quel ordre ?* · **Activités** : *les étapes du parcours* · **États** : *changements de statut*).
  3. *Résultat visuel aéré* : grand canvas clair avec zoom (`−` / `+`), réorganisation automatique, barre de dialogue flottante en bas pour modifier en français naturel.
- **Fonctionnalités avancées / optionnelles rangées proprement** : conformément au retour de l'enseignant, la **création/édition manuelle (UC13/UC5)** ainsi que les exports techniques (`PlantUML`, `Java`, `JSON`) sont regroupés dans le menu **« Exporter ▾ »**, sans encombrer l'écran principal.

---

## 2. Sécurité, comptes et partage collaboratif (UC8, UC9, UC11, UC12, UC15, UC16)

- **Écran Connexion / Inscription** dédié avec mots de passe hashés (`PBKDF2-HMAC-SHA256` avec sel aléatoire) et sessions **JWT HS256**.
- **Tableau de bord personnel** : *Mes projets* et *Partagés avec moi* avec badges visuels explicites (`Propriétaire`, `Lecture seule`, `Modification`).
- **Partage à droits fins (UC9) — Lecture, Modification et Export** :
  - **Lecture seule (`read`)** : bandeau d'information et verrouillage côté client + refus strict `HTTP 403` côté serveur sur toute modification.
  - **Lecture et modification (`write`)** : droit de modifier (par IA ou manuellement) et de restaurer une version, mais interdiction de supprimer ou de repartager (`HTTP 403`).
  - **Droit d'export granulaire (`can_export`)** : case dédiée lors du partage permettant au propriétaire d'autoriser ou d'interdire le téléchargement (`PNG`, `SVG`, `PlantUML`, `Java`, `JSON`), vérifié côté interface **et** côté serveur (`HTTP 403`).
- **Design épuré « outil professionnel »** : refonte complète de `web/` (palette sobre monochrome blanc / gris doux / anthracite avec accent bleu ardoise `#0F4C81`, zéro effet néon/IA cliché, panneau latéral repliable, recherche instantanée sur le tableau de bord, export **PNG haute résolution**, mode **Auto** par défaut avec basculement 1 clic entre les 5 vues et flèches courbées SVG).
- **Compatibilité MySQL 8** : ajout du schéma [`E2_schema_db_mysql.sql`](../elaboration/E2_schema_db_mysql.sql) équivalent à PostgreSQL pour un déploiement MySQL / phpMyAdmin.
- **Console d'administration isolée (`role=admin`)** : gestion des comptes (`Actif` / `Désactivé`), KPIs agrégés d'usage IA (`appels`, `taux de réussite`, `latence`, `bascules de secours`), et **blocage strict `HTTP 403` sur tout contenu de diagramme utilisateur**.

---

## 3. Architecture des livrables finaux

| Couche | Fichiers | Rôle |
| :--- | :--- | :--- |
| **Serveur HTTP & API REST** | `app_server.py` | Expose toutes les routes `/api/v1/*` + sert `web/` |
| **Frontend final (Modelia)** | `web/index.html`, `web/styles.css`, `web/app.js` | Application SPA 4 vues (Auth, Dashboard, Studio, Admin) |
| **Services & Persistance** | `backend/config.py`, `security.py`, `database.py`, `services.py`, `java_exporter.py` | Logique métier UC1–UC16, RBAC, SQLite locale (alignée PostgreSQL) |
| **Moteur UML & IA** | `prototypes/uml_schema.py`, `validator.py`, `plantuml_exporter.py`, `prompts.py`, `ai_gateway.py` | 5 types UML, validation déterministe, `PasserelleIA` sécurisée |
| **Prototype initial (archive)** | `demo_server.py`, `demo_web/` | Conservé comme trace de l'itération exploratoire C1 |

---

## 4. Critère de sortie du jalon J3 (Capacité opérationnelle initiale)
- Toutes les fonctionnalités essentielles (**rang 1, rang 2 et rang 3 demandées**) sont implémentées et testées de bout en bout.
- L'application est utilisable immédiatement sur **`http://127.0.0.1:8080`** avec `python3 app_server.py`.
- **Prochaine phase** : **Phase 4 — Transition (T1)** : recette finale, tests avec des débutants, guide de soutenance et migration optionnelle vers FastAPI + PostgreSQL (`backend/requirements.txt`).
