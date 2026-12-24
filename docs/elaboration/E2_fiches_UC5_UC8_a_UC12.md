# Phase 2 : Élaboration (Itération E2) — Fiches détaillées UC5 et UC8 à UC12

Avec **UC1 et UC4** (rapport d'Inception p. 8) et **UC2 et UC3** ([`E1_fiches_UC2_UC3.md`](./E1_fiches_UC2_UC3.md)), ce document porte le modèle détaillé à **10 cas d'utilisation sur 16** (100 % des rangs 1 et 2 + partage UC9 — ~80 % des besoins fonctionnels du produit).

---

## Fiche détaillée – UC5 : Ajuster le diagramme à la souris

| Rubrique | Contenu |
| :--- | :--- |
| **Acteurs** | Principal : Utilisateur (propriétaire ou titulaire d'un droit `write` sur le diagramme). |
| **Précondition** | Un diagramme valide est ouvert dans l'éditeur React Flow (`InterfaceDiagramme`). |
| **Scénario nominal** | 1. L'utilisateur sélectionne une action graphique : déplacer une classe, ajouter/renommer/supprimer une classe, un attribut, une méthode ou une relation, modifier une multiplicité. 2. L'éditeur met à jour le JSON pivot en mémoire. 3. L'utilisateur clique sur « Enregistrer » (ou sauvegarde automatique). 4. Le backend exécute `ValidateurUML` (UC3). 5. La nouvelle version est persistée dans `diagram_versions` et le numéro de version est incrémenté. |
| **Alternative A1** | **Avertissements seuls** (ex. classe isolée) : l'enregistrement est accepté et un badge discret affiche les avertissements. |
| **Alternative A2** | **Annuler / Rétablir** : l'utilisateur annule localement ses dernières modifications avant sauvegarde (`Ctrl+Z` / `Ctrl+Y`). |
| **Incident E1** | **Modification rendant le diagramme invalide** (ex. cycle d'héritage) : l'enregistrement est bloqué, le message d'erreur précis s'affiche sur l'élément concerné et la dernière version valide reste intacte. |
| **Incident E2** | **Droit insuffisant** (`read` uniquement) : l'interface passe en lecture seule ; toute tentative `PUT`/`PATCH` directe est refusée par l'API (`HTTP 403`). |
| **Postcondition** | Le diagramme ajusté est sauvegardé comme nouvelle version valide dans le projet. |

---

## Fiche détaillée – UC8 : Gérer ses projets et les versions

| Rubrique | Contenu |
| :--- | :--- |
| **Acteurs** | Principal : Utilisateur authentifié. |
| **Précondition** | L'utilisateur est connecté (UC11). |
| **Scénario nominal** | 1. L'utilisateur accède à son tableau de bord de projets. 2. Il peut créer, renommer ou supprimer un projet, et créer/ouvrir/renommer/supprimer un diagramme dans un projet. 3. Depuis un diagramme ouvert, il ouvre l'historique des versions (`diagram_versions`). 4. Il prévisualise une version antérieure et clique sur « Restaurer ». 5. Le système crée une **nouvelle** version contenant le snapshot restauré (l'historique reste immuable et complet). |
| **Alternative A1** | **Suppression d'un projet** : confirmation explicite requise ; supprime en cascade ses diagrammes, versions, partages et exports associés. |
| **Incident E1** | **Accès à un projet/diagramme tiers non partagé** : refus strict (`HTTP 403` / `404`). |
| **Postcondition** | La liste des projets/diagrammes ou la version active du diagramme est à jour, sans perte d'historique. |

---

## Fiche détaillée – UC9 : Partager un diagramme (lecture / modification)

| Rubrique | Contenu |
| :--- | :--- |
| **Acteurs** | Principal : Utilisateur propriétaire du diagramme. |
| **Précondition** | L'utilisateur est propriétaire du diagramme et le destinataire possède un compte valide. |
| **Scénario nominal** | 1. Le propriétaire ouvre le panneau « Partager ». 2. Il saisit l'email du destinataire et choisit le droit : `read` (lecture seule) ou `write` (modification). 3. Le système crée ou met à jour l'entrée dans `shares`. 4. Le destinataire voit apparaître le diagramme dans « Partagés avec moi » avec le niveau de droit correspondant. |
| **Alternative A1** | **Changement de droit ou révocation** : le propriétaire peut passer `write` → `read` ou révoquer le partage à tout moment ; le changement est effectif dès la requête suivante. |
| **Incident E1** | **Email inconnu ou auto-partage** : message d'erreur clair (`HTTP 404` / `400`). |
| **Incident E2** | **Tentative de partage par un non-propriétaire** (même avec droit `write`) : refus strict (`HTTP 403`). |
| **Postcondition** | Les droits d'accès du diagramme sont enregistrés et immédiatement appliqués par l'API. |

---

## Fiche détaillée – UC10 : Exporter un diagramme

| Rubrique | Contenu |
| :--- | :--- |
| **Acteurs** | Principal : Utilisateur ayant au moins un droit `read` sur le diagramme. |
| **Précondition** | Le diagramme est valide et enregistré. |
| **Scénario nominal** | 1. L'utilisateur clique sur « Exporter » et choisit un format : `plantuml` (`.puml`), `svg`, `png` ou `pdf`. 2. Le système convertit le JSON pivot en PlantUML (`plantuml_exporter.py`). 3. Pour `plantuml`, le fichier `.puml` est renvoyé immédiatement. Pour `svg`/`png`/`pdf`, le moteur de rendu PlantUML génère le fichier. 4. L'export est tracé dans la table `exports` et téléchargé par le navigateur. |
| **Alternative A1** | **Export côté client SVG/PNG** : fallback possible directement depuis le canvas React Flow si le moteur de rendu serveur est indisponible. |
| **Incident E1** | **Moteur de rendu indisponible** : message clair proposant l'export `.puml` en secours immédiat. |
| **Postcondition** | Le fichier exporté est fourni à l'utilisateur et journalisé dans `exports`. |

---

## Fiche détaillée – UC11 : S'authentifier

| Rubrique | Contenu |
| :--- | :--- |
| **Acteurs** | Principal : Utilisateur ou Administrateur. Secondaire : Système d'authentification (JWT). |
| **Précondition** | L'acteur possède un compte actif. |
| **Scénario nominal** | 1. L'acteur saisit son email et son mot de passe. 2. Le backend vérifie l'existence du compte et compare le mot de passe au hash (`bcrypt`/`argon2`). 3. Si valide, le backend génère un jeton **JWT signé** contenant `sub` (user ID), `role` (`user`/`admin`) et `exp`. 4. Le client stocke le jeton et accède à l'espace correspondant à son rôle (AGL pour `user`, tableau d'administration pour `admin`). |
| **Incident E1** | **Identifiants incorrects** : `HTTP 401` avec message générique (ne révèle pas si l'email existe). |
| **Incident E2** | **Compte désactivé par l'administrateur** : `HTTP 403` avec message explicite. |
| **Incident E3** | **Jeton expiré ou altéré** : `HTTP 401`, redirection vers la page de connexion. |
| **Postcondition** | L'acteur est authentifié avec un JWT valide et ses permissions strictement appliquées. |

---

## Fiche détaillée – UC12 : Créer un compte

| Rubrique | Contenu |
| :--- | :--- |
| **Acteurs** | Principal : Visiteur (futur Utilisateur). Secondaire : Système d'authentification. |
| **Précondition** | Aucune session requise. |
| **Scénario nominal** | 1. Le visiteur saisit nom, prénom, email et mot de passe (min. 8 caractères). 2. Le système valide le format et l'unicité de l'email. 3. Le mot de passe est chiffré/hashé (`bcrypt`/`argon2`), jamais stocké en clair. 4. Le compte est créé avec le rôle `user` (jamais `admin` via inscription publique). 5. Un projet de bienvenue facultatif peut être initialisé et le visiteur reçoit son JWT. |
| **Incident E1** | **Email déjà utilisé** : `HTTP 409` avec message clair. |
| **Incident E2** | **Mot de passe trop faible ou email invalide** : `HTTP 422` détaillant la règle à respecter. |
| **Postcondition** | Un nouveau compte `user` actif est créé avec mot de passe hashé en base. |
