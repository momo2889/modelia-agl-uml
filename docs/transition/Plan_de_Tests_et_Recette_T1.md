# Phase 4 : Transition — Plan de Tests, Fiche de Recette et Guide Utilisateur (T1)

- **Projet** : Modelia — AGL de modélisation UML piloté par l'IA
- **Jalon visé** : **J4 — Livraison du produit**

---

## 1. Stratégie de tests (alignée section 8 du rapport d'Inception)

| Type de test | Outil / Fichier | Scénarios clés vérifiés |
| :--- | :--- | :--- |
| **Unitaires** | `prototypes/test_validator.py` | Rejet d'une relation vers élément inexistant, multiplicités invalides, cycles d'héritage, réalisations non-interfaces, JSON malformé |
| **Multi-diagrammes** | `prototypes/test_multidiagram.py` | Validation et export PlantUML des 5 types (`class`, `use_case`, `sequence`, `activity`, `state`) |
| **IA & Résilience** | `prototypes/test_ai_pipeline.py` | Auto-correction (2 essais max), conservation du texte en cas d'échec, bascule secours, retry HTTP 503, masquage de clé API |
| **Intégration Backend** | `backend/test_backend.py` | Hashage mot de passe, JWT, projets, versions immuables, partage `read`/`write`, UC6/UC7/UC14/UC15/UC16 |
| **Intégration HTTP & RBAC** | `backend/test_app_server.py` | Routes `/api/v1/*`, `401` sans jeton, `403` admin sur diagramme, `403` partage lecture seule sur `PUT`, `200` partage modification |
| **Syntaxe Frontend** | `node --check web/app.js` | Vérification statique de l'application web finale |
| **Qualité IA réelle** | `p1_text_to_diagram.py`, `p3_text_analysis.py` | Gemini 2.5 Flash : rappel **95,7 %** (P1) et détection **5/5** (P3) |

---

## 2. Scénario de recette pour la soutenance (10 minutes)

1. **Inscription débutant (UC12)** : créer un compte *Alice* (`alice@esp.sn`) et constater la création automatique de *« Mon premier projet »*.
2. **Détection d'incohérence (UC2)** : choisir l'exemple *« Texte avec contradiction »* → cliquer **Vérifier la cohérence du texte** → montrer l'explication et le conseil.
3. **Génération multi-diagrammes (UC1 + UC3)** : générer un diagramme de **Classes**, puis de **Cas d'utilisation**, **Séquence**, **Activités** et **États** → souligner la pastille **Vérifié ✓**.
4. **Dialogue IA (UC4)** : taper *« Ajoute une classe Paiement liée à Commande »* dans la barre flottante → constater la création automatique de **v2**.
5. **Historique (UC8)** : ouvrir **Versions** et restaurer **v1** → constater la création de **v3** (historique immuable).
6. **Partage à droits fins (UC9)** : créer un compte *Bob* (`bob@esp.sn`), partager le diagramme depuis Alice en **Lecture seule** → vérifier sur Bob que le bandeau jaune s'affiche et que la modification est bloquée → passer en **Modification** → vérifier que Bob peut modifier.
7. **Aide & Exports (UC6, UC7, UC10, UC14)** : tester **Comprendre**, **Évaluer**, puis **Exporter ▾** (`SVG`, `PlantUML`, `Java`).
8. **Console Admin confidentielle (UC15, UC16)** : se connecter avec `admin@agl-uml.local` / `Admin@2026!` → montrer les KPIs d'usage IA et la désactivation de compte, puis démontrer que l'administrateur **ne voit aucun diagramme**.

---

## 3. Lancement rapide

```bash
# 1. Démarrer l'application finale Modelia
python3 app_server.py

# 2. Ouvrir dans le navigateur
# http://127.0.0.1:8080

# 3. Compte administrateur de démonstration
# admin@agl-uml.local / Admin@2026!
```

> **Note de déploiement cible** : pour passer de la base SQLite locale au serveur PostgreSQL/FastAPI de production, utiliser le schéma [`E2_schema_db.sql`](../elaboration/E2_schema_db.sql) et les dépendances listées dans [`backend/requirements.txt`](../../backend/requirements.txt).
