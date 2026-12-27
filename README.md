# Modelia — AGL de modélisation UML piloté par l'IA

Projet IPDL — ESP / UCAD — DIC 2 (Processus Unifié : 4 phases, 7 itérations, 14 semaines).

> **Démo en ligne (Render) :** https://modelia-agl-uml.onrender.com
> **Dépôt GitHub :** https://github.com/momo2889/modelia-agl-uml
>
> **Lancer en local (Modelia) :**
> ```bash
> python3 app_server.py
> # Ouvrir : http://127.0.0.1:8080
> # Admin démo : admin@agl-uml.local / Admin@2026!
> ```

## Documents Word (`.docx`) prêts à rendre et Cahier d'exercices

- [`docs/word/Rapport_Phase_Elaboration_J2.docx`](./docs/word/Rapport_Phase_Elaboration_J2.docx) — Rapport complet Phase 2 (**Jalon J2**)
- [`docs/word/Rapport_Phase_Construction_J3.docx`](./docs/word/Rapport_Phase_Construction_J3.docx) — Rapport complet Phase 3 (**Jalon J3**)
- [`docs/word/Rapport_Phase_Transition_J4.docx`](./docs/word/Rapport_Phase_Transition_J4.docx) — Dossier de Transition, Tests et Recette (**Jalon J4**)
- [`docs/word/Echantillons_Exercices_UML.docx`](./docs/word/Echantillons_Exercices_UML.docx) — **18 scénarios d'essai** (3 par type UML + 3 textes piégés)

## Respect du Processus Unifié — Tous les documents livrés

| Phase UP | Itérations & Jalon | Statut | Documents |
| :--- | :--- | :---: | :--- |
| **1. Inception** | I1 (**J1**) | Validée | [`Rapport_Phase_Inception_AGL_UML_v9.docx`](./Rapport_Phase_Inception_AGL_UML_v9.docx) |
| **2. Élaboration** | E1, E2 (**J2**) | Validée | [`Rapport_Phase_Elaboration_J2.md`](./docs/elaboration/Rapport_Phase_Elaboration_J2.md) · [`E1_fiches_UC2_UC3.md`](./docs/elaboration/E1_fiches_UC2_UC3.md) · [`E1_bilan_prototypes.md`](./docs/elaboration/E1_bilan_prototypes.md) · [`E2_fiches_UC5_UC8_a_UC12.md`](./docs/elaboration/E2_fiches_UC5_UC8_a_UC12.md) · [`E2_traceabilite_et_analyse_BCE.md`](./docs/elaboration/E2_traceabilite_et_analyse_BCE.md) · [`E2_schema_db.sql`](./docs/elaboration/E2_schema_db.sql) · [`E2_api_rest.md`](./docs/elaboration/E2_api_rest.md) · [`E2_etude_volet_processus.md`](./docs/elaboration/E2_etude_volet_processus.md) |
| **3. Construction** | C1, C2, C3 (**J3**) | **Livrée** | [`Rapport_Iteration_C1.md`](./docs/construction/Rapport_Iteration_C1.md) · [`Rapport_Iteration_C2_C3.md`](./docs/construction/Rapport_Iteration_C2_C3.md) |
| **4. Transition** | T1 (**J4**) | Prête | [`Plan_de_Tests_et_Recette_T1.md`](./docs/transition/Plan_de_Tests_et_Recette_T1.md) |

## Structure du projet

- `app_server.py` + `web/` : **application web finale** (ergonomie débutant, JWT, projets, versions, partage `lecture` / `modification`, admin confidentiel, 5 types UML).
- `backend/` : contrôleurs métier UC1–UC16, sécurité JWT/PBKDF2, base SQLite (alignée PostgreSQL), export Java (**UC14**), `requirements.txt` (FastAPI/PostgreSQL).
- `prototypes/` : moteur UML multi-diagrammes (`class`, `use_case`, `sequence`, `activity`, `state`), validateur, export PlantUML, prompts, `PasserelleIA`, jeux de test.
- `demo_server.py` + `demo_web/` : premier prototype exploratoire conservé pour traçabilité.

## Lancer toute la suite de vérifications

```bash
node --check web/app.js
node --check demo_web/app.js
python3 -m unittest discover -s prototypes -p "test_*.py" -v
python3 -m unittest discover -s backend -p "test_*.py" -v
```
