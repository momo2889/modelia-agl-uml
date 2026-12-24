# Bilan de l'Itération E1 — Validation des prototypes P1, P2, P3

- **Date** : 21 décembre 2026
- **Modèle testé** : `gemini-2.5-flash` via `PasserelleIA` (`prototypes/ai_gateway.py`)
- **Sécurité vérifiée** : clé API transmise en en-tête HTTP (`x-goog-api-key`) et masquée dans les logs d'erreur (`_sanitize_url`) ; nouvel essai automatique sur erreur temporaire HTTP 429/500/503/504.
- **Tests unitaires** : 25/25 réussis (`python3 -m unittest discover -s prototypes -p "test_*.py" -v`).

---

## 1. Résultats réels — Prototype P1 (Texte → Diagramme UML validé)

| ID | Énoncé | Statut validateur (UC3) | Essais nécessaires | Rappel classes attendues | Remarque |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **P1-01** | Bibliothèque | Valide (0 erreur) | 1 | **7 / 7 (100 %)** | Modèle complet conforme |
| **P1-02** | Réservation de billets | Valide (0 erreur) | 1 | **7 / 7 (100 %)** | Modèle complet conforme |
| **P1-03** | Inscription d'étudiants | Valide (0 erreur) | 1 | **8 / 9 (89 %)** | `AnneeAcademique` absente comme classe (probablement modélisée en attribut) |

**Moyenne de rappel** : **22 / 23 classes (95,7 %)** — **100 % des diagrammes générés valides dès le 1er essai**.

---

## 2. Résultats réels — Prototype P3 (Analyse et détection des incohérences — UC2)

| ID | Type de piège | Attendu | Détecté | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **P3-01** | Contradiction sur les multiplicités | 1 | 1 | Détectée (produit unique vs lignes multiples) |
| **P3-02** | Acteur / concept manquant | 2 | 2 | Détectées (acteurs absents + lien ordonnances/prescriptions flou) |
| **P3-03** | Synonymes (doublon terminologique) | 1 | 1 | Détectée (`adhérent`, `membre`, `lecteur`) |
| **P3-04** | Règle contradictoire sur les statuts | 1 | 2 | Détectée + 1 bonus pertinent (rôle `Comptable` non défini) |
| **P3-05** | Référence incomplète et relation floue | 2 | 2 | Détectées (`seuil` non défini + usage des badges flou) |

**Couverture de détection** : **5 / 5 énoncés piégés (100 %)**.

---

## 3. Conclusion E1 (risques critiques traités)

- **R1** (*modèles faux ou incohérences ratées*) : **réduit** — rappel de 95,7 % en P1 et détection 5/5 en P3.
- **R2** (*code invalide renvoyé par l'IA*) : **réduit** — validateur P2 déterministe + boucle de correction automatique (2 essais max).
- **R3** (*dépendance / panne du service d'IA*) : **réduit** — erreur 503 rencontrée en conditions réelles puis absorbée par le retry automatique avec délai progressif + `PasserelleIA` interchangeable (modèle de secours Gemini Flash Lite ou Ollama local).
- **Décision** : **`gemini-2.5-flash`** est retenu comme modèle principal pour l'Élaboration/Construction (temps global de la batterie de 8 appels : ~63 s, soit ~8 s/appel en moyenne, sous le seuil des 15 s).
