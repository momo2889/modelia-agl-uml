# Cahier d'échantillons et d'exercices UML

Ce recueil regroupe **18 textes prêts à copier-coller** dans **Modelia** pour tester les **5 types de diagrammes UML** ainsi que la **détection automatique d'incohérences**.

---

## 1. Diagrammes de classes (Les objets et leurs liens)

### Exercice 1.1 — Facile : Gestion de bibliothèque
> Une bibliothèque prête des livres à des adhérents. Chaque livre possède un ISBN, un titre, un auteur et un nombre d'exemplaires. Un adhérent (numéro de carte, nom, prénom, email) peut emprunter plusieurs livres en même temps. Chaque emprunt enregistre la date de sortie, la date de retour prévue et la date de retour effective.

- **Ce que vous devez vérifier** : classes `Bibliotheque`/`Livre`/`Adherent`/`Emprunt`, relations avec multiplicités (`0..*`, `1`).

### Exercice 1.2 — Intermédiaire : Clinique médicale
> Une clinique emploie des médecins (nom, spécialité, matricule) et suit des patients (nom, prénom, date de naissance, téléphone). Un patient peut prendre plusieurs rendez-vous avec un médecin à une date et une heure données, avec un statut (planifié, confirmé, annulé). À l'issue d'une consultation, le médecin rédige une ordonnance contenant un ou plusieurs médicaments prescrits (nom, dosage, durée). Une consultation génère une facture réglable par espèces, carte bancaire ou Wave.

- **Ce que vous devez vérifier** : `Medecin`, `Patient`, `RendezVous`/`Consultation`, `Ordonnance`, `Medicament`, `Facture`, énumération `ModePaiement` / `StatutRendezVous`.

### Exercice 1.3 — Avancé : Réseau de transport urbain (Dakar)
> Une société de transport exploite des lignes de bus identifiées par un numéro, un terminus de départ et un terminus d'arrivée. Chaque ligne passe par une liste ordonnée d'arrêts. Des bus (immatriculation, capacité, état : en service, en maintenance, hors service) sont conduits par des chauffeurs (matricule, nom, numéro de permis). Un usager peut acheter un abonnement mensuel ou un ticket unitaire. Les employés de la société (chauffeurs et contrôleurs) héritent d'une classe abstraite Employe.

- **Ce que vous devez vérifier** : héritage `Chauffeur`/`Controleur` → `Employe` (abstraite), composition ou agrégation `Ligne`–`Arret`, enum `EtatBus`.

---

## 2. Diagrammes de cas d'utilisation (Qui fait quoi ?)

### Exercice 2.1 — Facile : Distributrice / Guichet de scolarité
> À l'école, un étudiant peut consulter ses notes, télécharger son relevé et soumettre une réclamation. Avant d'accéder à ces fonctions, il doit obligatoirement s'authentifier. Le service de scolarité saisit les notes et traite les réclamations.

- **Ce que vous devez vérifier** : acteurs `Étudiant`, `Service scolarité`, `include` vers `S'authentifier`.

### Exercice 2.2 — Intermédiaire : Plateforme de covoiturage
> Un conducteur publie un trajet avec le prix et le nombre de places, puis accepte ou refuse les demandes de réservation. Un passager recherche un trajet, réserve une place et effectue le paiement en ligne (qui inclut la vérification de sécurité). En option, le passager peut laisser un avis après le voyage. Un administrateur modère les comptes et gère les litiges.

- **Ce que vous devez vérifier** : `Conducteur`, `Passager`, `Administrateur`, relation `include` (paiement → vérification) et `extend` (laisser un avis).

### Exercice 2.3 — Avancé : Banque digitale et Mobile Money
> Un client peut consulter son solde, effectuer un virement vers un compte bancaire, transférer de l'argent vers un portefeuille mobile money et payer une facture d'électricité. Toute opération financière inclut obligatoirement une authentification forte (code PIN ou biométrie). Si le montant dépasse un plafond journalier, une validation supplémentaire par SMS est déclenchée. Un conseiller bancaire valide les ouvertures de compte et bloque une carte en cas de perte.

- **Ce que vous devez vérifier** : `include` vers authentification forte, `extend` pour validation SMS, séparation claire des droits Client / Conseiller.

---

## 3. Diagrammes de séquence (Dans quel ordre ?)

### Exercice 3.1 — Facile : Connexion utilisateur
> L'utilisateur saisit son email et son mot de passe sur l'interface web. L'interface envoie les identifiants au contrôleur d'authentification. Le contrôleur interroge la base de données pour récupérer le compte, vérifie le mot de passe, génère un jeton JWT et renvoie la réponse de succès à l'interface, qui redirige l'utilisateur vers son tableau de bord.

- **Ce que vous devez vérifier** : participants `Utilisateur`, `InterfaceWeb`, `ControleurAuth`, `BaseDonnees`, messages numérotés 1, 2, 3… avec flèches de retour en pointillés.

### Exercice 3.2 — Intermédiaire : Paiement Wave / Mobile Money
> Le client confirme son panier dans l'application mobile. L'application appelle le serveur de commande, qui vérifie la disponibilité des produits dans la base de données. Le serveur envoie ensuite une demande de paiement à la passerelle Wave. La passerelle notifie le résultat du paiement au serveur, qui met à jour le statut de la commande, envoie une notification SMS au client et retourne le reçu à l'application mobile.

- **Ce que vous devez vérifier** : ordre chronologique exact (`Client`, `AppMobile`, `ServeurCommande`, `BaseDonnees`, `PasserelleWave`, `ServiceSMS`).

### Exercice 3.3 — Avancé : Réservation d'un billet d'avion avec échec possible
> Le voyageur lance la recherche d'un vol sur le site web. Le moteur de réservation consulte l'inventaire de la compagnie aérienne et retourne la liste des vols disponibles. Le voyageur sélectionne un vol et soumet sa carte bancaire. Le service de réservation verrouille temporairement le siège, demande l'autorisation à la banque, confirme le billet, enregistre la transaction et envoie le billet électronique par email au voyageur.

- **Ce que vous devez vérifier** : enchaînement complet verrouillage → paiement → confirmation → email.

---

## 4. Diagrammes d'activités (Les étapes du parcours)

### Exercice 4.1 — Facile : Retirer de l'argent au distributeur (DAB)
> Le client insère sa carte et saisit son code PIN. Le distributeur vérifie le code : s'il est incorrect, il affiche un message d'erreur et éjecte la carte ; s'il est correct, le client choisit un montant. Le distributeur vérifie le solde : si le solde est suffisant, il délivre les billets et le ticket puis éjecte la carte ; sinon, il indique un solde insuffisant et éjecte la carte.

- **Ce que vous devez vérifier** : nœud initial, 2 losanges de décision avec gardes (`code correct` / `code incorrect`, `solde suffisant` / `insuffisant`), nœud final.

### Exercice 4.2 — Intermédiaire : Traitement d'une commande e-commerce
> Dès qu'une commande est reçue, le système vérifie le stock. Si un article est indisponible, la commande est mise en attente et un email est envoyé au client. Si tout est en stock, la préparation du colis et la facturation sont lancées en parallèle. Une fois les deux terminées, le colis est confié au livreur et la commande est marquée comme expédiée.

- **Ce que vous devez vérifier** : décision sur le stock, **fork / join** (parallélisme préparation + facturation), fin.

### Exercice 4.3 — Avancé : Inscription administrative à l'université
> L'étudiant crée son dossier en ligne et téléverse ses justificatifs. La scolarité contrôle les pièces : si le dossier est incomplet, une demande de complément est envoyée et l'étudiant renvoie ses pièces ; s'il est complet, l'étudiant procède au paiement des frais. Après confirmation du paiement, la scolarité valide définitivement l'inscription et génère la carte d'étudiant numérique.

- **Ce que vous devez vérifier** : boucle de retour en cas de dossier incomplet, décision paiement, enchaînement clair vers le nœud final.

---

## 5. Diagrammes d'états-transitions (Changements de statut)

### Exercice 5.1 — Facile : Cycle de vie d'une commande
> Une commande démarre à l'état Brouillon. Quand le client la confirme, elle passe En attente de paiement. Une fois le paiement validé, elle devient Payée, puis En préparation, Expédiée et enfin Livrée (état final). Tant qu'elle n'est pas expédiée, le client peut l'annuler pour passer à l'état Annulée.

- **Ce que vous devez vérifier** : état initial, états `Brouillon`, `EnAttentePaiement`, `Payee`, `EnPreparation`, `Expediee`, `Livree`, `Annulee`, transitions avec événements.

### Exercice 5.2 — Intermédiaire : Statut d'un ticket de support informatique
> Un ticket créé est d'abord Ouvert. Quand un technicien le prend en charge, il passe En cours. Si le technicien a besoin d'informations, il le met En attente client (et revient En cours dès que le client répond). Lorsque le problème est corrigé, le ticket passe Résolu. Si le client valide la solution, il est Fermé (final) ; s'il la refuse dans les 48 heures, il est Réouvert et retourne En cours.

- **Ce que vous devez vérifier** : aller-retour `EnCours` ↔ `EnAttenteClient`, transition de réouverture `Resolu` → `EnCours`.

### Exercice 5.3 — Avancé : Cycle de vie d'un distributeur automatique de boissons
> À l'allumage, le distributeur entre dans l'état En attente. Dès qu'une pièce est insérée, il passe en Crédit en cours. Quand l'utilisateur choisit une boisson disponible et que le crédit suffit, il passe en Distribution, puis rend la monnaie et revient En attente. S'il n'a plus de monnaie ou que le stock global est vide, il bascule en Hors service jusqu'à ce qu'un technicien effectue le rechargement.

- **Ce que vous devez vérifier** : garde `[crédit suffisant et stock > 0]`, bascule vers `HorsService` et retour via événement `recharger`.

---

## 6. Textes piégés (Pour tester « Vérifier la cohérence du texte »)

### Piège 6.1 — Contradiction directe
> Dans une application de vente de billets, un passager ne peut réserver qu'un seul siège par commande. Plus loin, le client demande un tarif dégressif dès 3 billets achetés dans la même commande et l'attribution de sièges côte à côte pour les groupes.

- **Anomalie attendue** : contradiction entre « un seul siège par commande » et la réservation de « 3 billets / groupes » dans une même commande.

### Piège 6.2 — Synonymes ambigus (vocabulaire instable)
> Un adhérent peut emprunter jusqu'à 3 ouvrages par semaine. Si le membre rend un livre en retard, une alerte est envoyée. Chaque lecteur possède un numéro d'inscription et un historique des documents empruntés.

- **Anomalie attendue** : `adhérent`, `membre` et `lecteur` désignent la même personne ; `ouvrage`, `livre` et `document` se chevauchent.

### Piège 6.3 — Règle métier floue et acteur manquant
> Le système valide automatiquement une demande de prêt lorsque le score est suffisant et débloque les fonds sur le compte. Les demandes rejetées peuvent être réévaluées manuellement après vérification des garanties, puis archivées définitivement.

- **Anomalies attendues** : « score suffisant » non chiffré, acteur humain manquant pour la réévaluation manuelle, notion de « garantie » non définie.
