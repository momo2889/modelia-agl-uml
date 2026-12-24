# Phase 2 : Élaboration (Itération E2) — Contrat d'API REST / JSON (FastAPI)

- **Préfixe global** : `/api/v1`
- **Authentification** : `Authorization: Bearer <JWT>` (sauf `/auth/register`, `/auth/login`, `/health`)
- **Format** : JSON UTF-8 (sauf téléchargements binaires/texte sur `/exports`)

---

## 1. Matrice des autorisations (RBAC & confidentialité)

| Ressource / Action | Propriétaire | Partagé `write` | Partagé `read` | Admin (`role=admin`) |
| :--- | :---: | :---: | :---: | :---: |
| Lire le contenu d'un diagramme | Oui | Oui | Oui | **Non** (exigence sécurité p. 5) |
| Modifier un diagramme (UC4 / UC5) | Oui | Oui | Non (`403`) | **Non** |
| Supprimer / partager un diagramme (UC9) | Oui | Non (`403`) | Non (`403`) | **Non** |
| Exporter un diagramme (UC10) | Oui | Oui | Oui | **Non** |
| Gérer les comptes utilisateurs (UC15) | Non | Non | Non | **Oui** |
| Consulter les métriques IA anonymisées (UC16) | Non | Non | Non | **Oui** |

---

## 2. Endpoints détaillés

### Santé & configuration
| Méthode | Route | Description | Auth |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/health` | État du serveur, version et fournisseur IA actif (sans clé) | Public |

### Authentification (UC11, UC12)
| Méthode | Route | Corps (requête) | Réponse principale |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/register` | `{ first_name, last_name, email, password }` | `201` `{ access_token, token_type, user }` |
| `POST` | `/api/v1/auth/login` | `{ email, password }` | `200` `{ access_token, token_type, user }` |
| `GET` | `/api/v1/auth/me` | — | `200` `{ id, first_name, last_name, email, role }` |

### Assistant IA — Cœur du produit (UC1, UC2, UC3, UC4, UC6, UC7)
| Méthode | Route | Corps (requête) | Réponse principale |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/ai/analyze` | `{ text, project_id? }` | `200` `{ request_id, coherent, incoherences[] }` |
| `POST` | `/api/v1/ai/generate` | `{ text, diagram_type, project_id, title?, skip_analysis? }` | `200` `{ diagram_id, version, content_json, plantuml, validation, attempts }` |
| `POST` | `/api/v1/ai/validate` | `{ content_json }` | `200` `{ is_valid, error_count, warning_count, errors[], warnings[] }` |
| `POST` | `/api/v1/diagrams/{id}/ai-correct` | `{ message }` | `200` `{ status: "ok"|"clarification", question?, version?, content_json?, validation? }` |
| `POST` | `/api/v1/diagrams/{id}/ai-explain` | `{ focus? }` | `200` `{ explanation }` (C3) |
| `POST` | `/api/v1/diagrams/{id}/ai-evaluate` | `{ reference_model_id? }` | `200` `{ score, errors[], advice[] }` (C3) |

### Projets, Diagrammes et Versions (UC5, UC8)
| Méthode | Route | Description | Réponse principale |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/projects` | Liste des projets de l'utilisateur | `200` `Project[]` |
| `POST` | `/api/v1/projects` | Créer un projet `{ name, description? }` | `201` `Project` |
| `PATCH` | `/api/v1/projects/{id}` | Renommer / mettre à jour | `200` `Project` |
| `DELETE` | `/api/v1/projects/{id}` | Supprimer un projet et son contenu | `204` |
| `GET` | `/api/v1/projects/{id}/diagrams` | Diagrammes du projet | `200` `DiagramSummary[]` |
| `GET` | `/api/v1/diagrams/shared-with-me` | Diagrammes partagés avec l'utilisateur | `200` `SharedDiagramSummary[]` |
| `POST` | `/api/v1/projects/{id}/diagrams` | Créer un diagramme (ex. palette UC13) | `201` `DiagramDetail` |
| `GET` | `/api/v1/diagrams/{id}` | Lire le diagramme + permission courante | `200` `DiagramDetail` |
| `PUT` | `/api/v1/diagrams/{id}` | Sauvegarder une édition souris (validé via UC3) | `200` `{ version, content_json, validation }` |
| `DELETE` | `/api/v1/diagrams/{id}` | Supprimer (propriétaire uniquement) | `204` |
| `GET` | `/api/v1/diagrams/{id}/versions` | Historique des versions | `200` `VersionSummary[]` |
| `POST` | `/api/v1/diagrams/{id}/versions/{v}/restore` | Restaurer une version (crée une nouvelle version) | `200` `DiagramDetail` |

### Partage (UC9)
| Méthode | Route | Corps (requête) | Réponse principale |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/diagrams/{id}/shares` | — (propriétaire uniquement) | `200` `Share[]` |
| `POST` | `/api/v1/diagrams/{id}/shares` | `{ recipient_email, permission: "read"|"write" }` | `201` `Share` |
| `DELETE` | `/api/v1/diagrams/{id}/shares/{share_id}` | — (propriétaire uniquement) | `204` |

### Exports & Code Java (UC10, UC14)
| Méthode | Route | Description | Réponse |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/diagrams/{id}/export?format=plantuml|svg|png|pdf|java` | Export immédiat | Fichier téléchargeable (`Content-Disposition: attachment`) |

### Administration (UC15, UC16 — rôle `admin` requis)
| Méthode | Route | Description | Réponse |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/admin/users` | Liste des comptes (sans leurs diagrammes) | `200` `UserAdminView[]` |
| `PATCH` | `/api/v1/admin/users/{id}` | Activer / désactiver un compte `{ is_active }` | `200` `UserAdminView` |
| `GET` | `/api/v1/admin/ai-usage` | Statistiques agrégées : volume, erreurs, latence, secours, coûts | `200` `AIUsageStats` |

---

## 3. Codes d'erreur standardisés
- `400` : requête métier invalide (ex. auto-partage, restauration d'une version inexistante)
- `401` : jeton absent, invalide ou expiré
- `403` : permissions insuffisantes (y compris un administrateur tentant de lire un diagramme)
- `404` : ressource introuvable
- `409` : conflit (email déjà existant)
- `422` : validation de schéma ou **validation UML échouée** (retourne `errors[]` + `warnings[]`)
- `502` / `503` : fournisseur d'IA indisponible après retries et secours
