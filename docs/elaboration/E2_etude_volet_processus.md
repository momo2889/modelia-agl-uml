# Étude du volet « Accompagnement du processus » (E2 — Risque R8)

- **Origine** : Rapport d'Inception, p. 4 (hors périmètre v1), p. 13 (Risque R8) et p. 14 (plan E2).
- **Objectif** : Clarifier ce volet en Élaboration sans retarder la livraison de la v1 de l'AGL UML.

## Concept envisagé (Version 2)
Transformer l'AGL de modélisation UML en un compagnon méthodologique capable d'orienter un étudiant ou une équipe selon le processus choisi :
- **Bibliothèque de processus** : modèles guidés pour **Processus Unifié (UP)**, **Scrum** et **eXtreme Programming (XP)**.
- **Checklists d'artefacts et de jalons** : suivi des livrables attendus par phase (ex. Inception, Élaboration, Construction, Transition).
- **Agents IA spécialisés (coach)** : aide à la rédaction de user stories / fiches UC, revue critique d'architecture, vérification de cohérence entre le modèle du domaine et les cas d'utilisation.

## Analyse de faisabilité et impact
- **Réutilisation directe de la v1** : notre architecture modulaire (`PasserelleIA`, format JSON pivot, projets/versions, droits de partage) est **entièrement compatible** avec l'ajout d'un module `process_guides` ultérieur.
- **Risque si intégré en v1** : élargissement fort du périmètre (semestre chargé — risque R9) au détriment de la qualité du cœur UML + IA.

## Décision (Jalon J2)
Le volet « accompagnement du processus » reste **explicitement hors v1** (livré dans une v2 future). Seule une **extension de schéma simple** (attribut optionnel `methodology` sur `projects` si besoin en C3) est prévue pour ne bloquer aucune évolution.
