# Phase 2 : Élaboration (Itération E1) — Fiches détaillées UC2, UC3 et ADR-001

Ce document complète les fiches détaillées **UC1** et **UC4** déjà rédigées dans le rapport d'Inception (`Rapport_Phase_Inception_AGL_UML_v9.docx`, page 8), afin de couvrir **100 % des cas d'utilisation de rang 1** (UC1, UC2, UC3).

---

## Fiche détaillée – UC2 : Analyser le texte et signaler les incohérences

| Rubrique | Contenu |
| :--- | :--- |
| **Acteurs** | Principal : Utilisateur (appelé par inclusion depuis UC1, ou directement avant génération). Secondaire : Service d'IA. |
| **Précondition** | L'utilisateur est connecté et a saisi ou importé un texte non vide (F1). |
| **Scénario nominal** | 1. L'utilisateur soumet son texte (énoncé, cahier des charges, scénario, script). 2. Le système transmet le texte à la `PasserelleIA` avec une consigne structurée d'analyse métier (contradictions, oublis d'acteurs/concepts, synonymes ambigus, multiplicités floues). 3. Le service d'IA renvoie un JSON d'anomalies structuré (`type`, `gravité`, `extrait`, `description`, `suggestion`). 4. Le système enregistre les `Incohérences` liées à la `Requête` (0 à plusieurs). 5. Si aucune incohérence n'est détectée, le système informe l'utilisateur que le texte est cohérent et prêt pour la génération (UC1). |
| **Alternative A1** | **Incohérences détectées (étape 4)** : le système affiche chaque incohérence avec sa gravité (`critique`, `majeure`, `mineure`), le passage concerné et une suggestion de reformulation. L'utilisateur peut : (a) modifier son texte et relancer l'analyse, (b) appliquer une suggestion, ou (c) ignorer l'alerte et poursuivre la génération (UC1). |
| **Alternative A2** | **Texte trop court ou hors sujet** : le système signale que la description manque d'informations modélisables (ex. aucune entité ou action détectée) et propose un exemple de formulation. |
| **Incident E1** | **Réponse IA non structurée (JSON invalide)** : le système relance une demande de formatage (1 essai). En cas de nouvel échec, il prévient l'utilisateur sans bloquer la saisie et conserve le texte. |
| **Incident E2** | **Service d'IA indisponible ou lent (> 15 s)** : le texte est sauvegardé, l'utilisateur est averti et la `PasserelleIA` bascule sur le modèle local de secours (Ollama). |
| **Postcondition** | Les incohérences détectées (ou l'absence d'incohérence) sont enregistrées avec la `Requête` et affichées clairement à l'utilisateur. |

### Format JSON attendu pour l'analyse (P3)
```json
{
  "coherent": false,
  "incoherences": [
    {
      "type": "contradiction | oubli | ambiguite_terminologique | ambiguite",
      "severite": "critique | majeure | mineure",
      "extrait": "passage exact du texte",
      "description": "explication claire en français",
      "suggestion": "proposition de correction concrète"
    }
  ]
}
```

---

## Fiche détaillée – UC3 : Valider le diagramme

| Rubrique | Contenu |
| :--- | :--- |
| **Acteurs** | Système (exécuté automatiquement par inclusion depuis UC1 et UC4, ou sur demande manuelle après UC5/UC13). Aucun acteur secondaire externe requis (validation déterministe locale). |
| **Précondition** | Un diagramme UML candidat au format pivot JSON est produit par l'IA ou modifié par l'utilisateur. |
| **Scénario nominal** | 1. Le `ValidateurUML` vérifie la validité syntaxique du JSON (tolérance d'un éventuel bloc markdown ` ```json `). 2. Il vérifie la structure obligatoire (`title`, `diagram_type`, `elements`, `relations`). 3. Il applique les règles sémantiques propres au type de diagramme (ex. pour `class` : identifiants et noms uniques, références `source`/`target` existantes, multiplicités valides, absence d'auto-héritage et de cycle d'héritage, cible d'une `realization` de type `interface`, pas de méthode abstraite dans une classe concrète, pas de multiplicité sur un héritage). 4. Il collecte aussi les avertissements non bloquants (classes isolées, conventions PascalCase/camelCase, composition avec multiplicité côté tout > 1). 5. Le résultat `ValidationResult` (`is_valid = true`, `errors = []`, `warnings`) est retourné et le diagramme est autorisé à l'affichage / à la sauvegarde. |
| **Alternative A1** | **Erreurs détectées lors d'une génération IA (UC1 / UC4)** : le validateur produit un retour structuré (`format_feedback_for_llm()`) listant chaque code d'erreur, son chemin JSON et une suggestion. Le contrôleur le renvoie automatiquement à l'IA pour correction (2 essais maximum). |
| **Alternative A2** | **Avertissements seuls (`is_valid = true`, `warnings` non vide)** : le diagramme est affiché et éditable, accompagné d'indicateurs discrets signalant les améliorations conseillées. |
| **Incident E1** | **Diagramme toujours invalide après les tentatives autorisées** : aucun diagramme erroné n'est affiché sans avertissement (exigence de fiabilité section 3). L'état précédent est conservé (dans UC4) ou le texte est conservé (dans UC1) avec un message d'erreur clair. |
| **Postcondition** | L'état de validité exact du diagramme (erreurs bloquantes et avertissements) est connu et tracé avant tout affichage ou enregistrement. |

---

## ADR-001 – Décision d'architecture : Format pivot JSON UML

- **Statut** : Adoptée (E1)
- **Contexte** : L'architecture candidate (section 7 du rapport) utilise **React Flow** pour l'édition interactive et **PlantUML** pour l'export/rendu (SVG, PNG, PDF, `.puml`). Demander directement à l'IA de générer du PlantUML oblige à maintenir un parseur PlantUML complet et fragile pour convertir ensuite le résultat en nœuds/arêtes React Flow et valider les règles UML.
- **Décision** : L'IA génère et modifie **exclusivement un JSON pivot conforme au schéma défini dans `prototypes/uml_schema.py`**.
  - **Validateur UML** : opère directement sur le JSON (`prototypes/validator.py`).
  - **Éditeur React Flow** : mappe directement `elements` → nœuds et `relations` → arêtes.
  - **Export PlantUML / rendu** : convertisseur déterministe JSON → PlantUML (`prototypes/plantuml_exporter.py`).
- **Conséquences** :
  - Validation rapide, testable unitairement et sans dépendance réseau.
  - Aucune perte d'information lors des aller-retours édition souris ↔ dialogue IA (UC4/UC5).
  - Ajout facilité des 3 autres types de diagrammes (`use_case`, `sequence`, `activity`) en conservant la même enveloppe JSON.
