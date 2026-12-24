"""Passerelle IA interchangeable — traite le risque critique R3 et prépare UC16.

Isole le service d'IA derrière une interface commune pour pouvoir changer de modèle
(Gemini, Mistral, OpenAI, Ollama local ou Mock hors ligne) sans modifier la logique métier.

Aucune dépendance externe : utilise uniquement la bibliothèque standard Python.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_DEFAULT_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def load_dotenv(env_path: Path = _DEFAULT_ENV_PATH) -> None:
    """Charge un fichier .env simple sans écraser les variables déjà définies."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


class LLMProviderError(RuntimeError):
    """Erreur levée lorsqu'un fournisseur d'IA échoue ou dépasse le délai imparti."""


@dataclass
class LLMCallRecord:
    """Trace d'un appel IA (alimente le futur suivi d'usage UC16)."""

    provider: str
    model: str
    operation: str
    latency_ms: int
    success: bool
    used_fallback: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "operation": self.operation,
            "latency_ms": self.latency_ms,
            "success": self.success,
            "used_fallback": self.used_fallback,
            "error": self.error,
        }


class LLMProvider(ABC):
    """Contrat commun de tous les fournisseurs de modèle de langage."""

    name: str
    model: str

    @abstractmethod
    def complete(self, system_prompt: str, user_prompt: str, timeout_s: float = 15.0) -> str:
        """Envoie un prompt au modèle et renvoie le texte brut de la réponse."""


def _sanitize_url(url: str) -> str:
    """Masque toute clé API éventuelle dans une URL avant journalisation/affichage."""
    return re.sub(r"([?&]key=)[^&]+", r"\1***REDACTED***", url, flags=re.IGNORECASE)


def _http_post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout_s: float,
    max_transient_retries: int = 2,
    retry_delay_s: float = 1.5,
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    safe_url = _sanitize_url(url)
    last_exc: Exception | None = None

    for attempt in range(max_transient_retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                raw = resp.read().decode("utf-8")
            break
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            last_exc = LLMProviderError(f"HTTP {exc.code} sur {safe_url} : {body[:300]}")
            # Nouvel essai court sur surcharge temporaire (429 / 500 / 503 / 504)
            if exc.code in (429, 500, 503, 504) and attempt < max_transient_retries:
                time.sleep(retry_delay_s * (2**attempt))
                continue
            raise last_exc from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise LLMProviderError(f"Erreur réseau/délai sur {safe_url} : {exc}") from exc
    else:
        raise LLMProviderError(str(last_exc))

    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LLMProviderError(f"Réponse HTTP non-JSON sur {safe_url} : {exc}") from exc


class GeminiProvider(LLMProvider):
    """Adaptateur REST pour Google Gemini (clé transmise par en-tête HTTP)."""

    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash") -> None:
        self.api_key = api_key
        self.model = model

    def complete(self, system_prompt: str, user_prompt: str, timeout_s: float = 15.0) -> str:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        data = _http_post_json(
            url,
            payload,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            timeout_s=timeout_s,
        )
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(f"Format de réponse Gemini inattendu : {data}") from exc


class OpenAICompatibleProvider(LLMProvider):
    """Adaptateur REST compatible OpenAI et Mistral."""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        provider_name: str = "openai",
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.name = provider_name

    def complete(self, system_prompt: str, user_prompt: str, timeout_s: float = 15.0) -> str:
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        data = _http_post_json(url, payload, headers=headers, timeout_s=timeout_s)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(f"Format de réponse {self.name} inattendu : {data}") from exc


class OllamaProvider(LLMProvider):
    """Adaptateur local Ollama (secours hors ligne — risque R3 / R4)."""

    name = "ollama"

    def __init__(
        self,
        model: str = "qwen2.5-coder:7b",
        base_url: str = "http://localhost:11434",
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")

    def complete(self, system_prompt: str, user_prompt: str, timeout_s: float = 15.0) -> str:
        url = f"{self.base_url}/api/chat"
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        data = _http_post_json(
            url,
            payload,
            headers={"Content-Type": "application/json"},
            timeout_s=timeout_s,
        )
        try:
            return data["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise LLMProviderError(f"Format de réponse Ollama inattendu : {data}") from exc


class MockLLMProvider(LLMProvider):
    """Fournisseur simulé hors ligne pour tester P1, P2 et P3 sans clé API."""

    name = "mock"

    def __init__(
        self,
        handler: Callable[[str, str], str] | None = None,
        model: str = "mock-uml-v1",
        fail_with: str | None = None,
    ) -> None:
        self.handler = handler
        self.model = model
        self.fail_with = fail_with
        self.call_count = 0

    def complete(self, system_prompt: str, user_prompt: str, timeout_s: float = 15.0) -> str:
        self.call_count += 1
        if self.fail_with:
            raise LLMProviderError(self.fail_with)
        if self.handler is not None:
            return self.handler(system_prompt, user_prompt)
        return _default_mock_response(system_prompt, user_prompt)


def _default_mock_response(system_prompt: str, user_prompt: str) -> str:
    """Réponses déterministes réalistes pour les jeux d'essai P1, P3 et les 5 types UML."""
    sys_low = system_prompt.lower()
    if "choisis le type de diagramme uml le plus adapté" in sys_low:
        return _mock_detect_type_response(user_prompt)
    if "cohérence" in sys_low or "incoherences" in sys_low:
        return _mock_analysis_response(user_prompt)
    if "enseignant en génie logiciel" in sys_low:
        return (
            "### Explication du modèle\n"
            "1. Ce diagramme modélise la structure et les responsabilités principales du besoin.\n"
            "2. Les entités et acteurs sont reliés selon leurs rôles métier.\n"
            "3. Piste d'amélioration : vérifier les multiplicités limites et les cas d'erreur."
        )
    if "correcteur expert en uml" in sys_low:
        return json.dumps(
            {
                "score": 84,
                "summary": "Modèle globalement cohérent et bien structuré (mode simulé).",
                "errors": [],
                "advice": [
                    "Préciser les cas d'erreur ou d'annulation.",
                    "Vérifier que chaque classe possède au moins un attribut identifiant.",
                ],
            },
            ensure_ascii=False,
        )
    return _mock_generation_response(user_prompt)


def _mock_detect_type_response(user_prompt: str) -> str:
    low = user_prompt.lower()
    if any(k in low for k in ("statut", "état", "brouillon", "livrée", "cycle de vie")):
        return json.dumps({
            "diagram_type": "state",
            "label": "États",
            "reason": "Votre texte décrit les changements de statut d'un élément au fil du temps.",
        }, ensure_ascii=False)
    if any(k in low for k in ("envoie", "appelle", "retourne", "serveur", "base de données")):
        return json.dumps({
            "diagram_type": "sequence",
            "label": "Séquence",
            "reason": "Votre texte décrit un échange chronologique de messages entre plusieurs composants.",
        }, ensure_ascii=False)
    if any(k in low for k in ("si le", "sinon", "en parallèle", "processus", "étapes", "vérifie le")):
        return json.dumps({
            "diagram_type": "activity",
            "label": "Activités",
            "reason": "Votre texte décrit un parcours étape par étape avec des décisions ou branches.",
        }, ensure_ascii=False)
    if any(k in low for k in ("peut consulter", "peut réserver", "s'authentifier", "administrateur gère")):
        return json.dumps({
            "diagram_type": "use_case",
            "label": "Cas d'utilisation",
            "reason": "Votre texte décrit ce que chaque acteur peut faire avec le système.",
        }, ensure_ascii=False)
    return json.dumps({
        "diagram_type": "class",
        "label": "Classes",
        "reason": "Votre texte décrit des objets métier, leurs informations et leurs liens.",
    }, ensure_ascii=False)


def _mock_analysis_response(user_prompt: str) -> str:
    low = user_prompt.lower()
    incoherences: list[dict[str, str]] = []

    if "un seul produit unique" in low and "différents produits" in low:
        incoherences.append(
            {
                "type": "contradiction",
                "severite": "critique",
                "extrait": "un seul produit unique / différents produits",
                "description": "Une commande ne peut pas à la fois être limitée à un seul produit et contenir plusieurs produits.",
                "suggestion": "Préciser qu'une commande contient une ou plusieurs lignes de commande (1..*).",
            }
        )
    if "clinique" in low and "facturées" in low:
        incoherences.append(
            {
                "type": "oubli",
                "severite": "majeure",
                "extrait": "consultations et d'émettre des ordonnances",
                "description": "Les acteurs Médecin et Patient ne sont pas explicitement définis.",
                "suggestion": "Déclarer explicitement les rôles Médecin et Patient ainsi que leurs liens avec Consultation.",
            }
        )
        incoherences.append(
            {
                "type": "oubli",
                "severite": "majeure",
                "extrait": "validées et facturées",
                "description": "L'entité Facture / Paiement n'est pas décrite.",
                "suggestion": "Ajouter une classe Facture (numéro, montant, date, statut) liée à Consultation.",
            }
        )
    if "adhérent" in low and "membre" in low and "lecteur" in low:
        incoherences.append(
            {
                "type": "ambiguite_terminologique",
                "severite": "majeure",
                "extrait": "adhérent / membre / lecteur",
                "description": "Plusieurs synonymes semblent désigner la même entité utilisateur (et ouvrage / livre).",
                "suggestion": "Uniformiser les termes (ex. garder uniquement Adhérent et Livre).",
            }
        )
    if "jamais être modifiée ni supprimée" in low and "supprimer toutes les factures" in low:
        incoherences.append(
            {
                "type": "contradiction",
                "severite": "critique",
                "extrait": "jamais être modifiée ni supprimée / supprimer toutes les factures",
                "description": "Conflit entre l'interdiction de supprimer une facture payée et la purge de toutes les factures > 30 jours.",
                "suggestion": "Exclure les factures payées de la règle de suppression automatique (archivage seul).",
            }
        )
    if "seuil est atteint" in low:
        incoherences.append(
            {
                "type": "ambiguite",
                "severite": "majeure",
                "extrait": "lorsque le seuil est atteint",
                "description": "Le critère de réussite (« le seuil ») n'est pas quantifié.",
                "suggestion": "Préciser la règle exacte (ex. moyenne >= 10/20 et présence >= 80 %).",
            }
        )
    if "badges d'accès" in low:
        incoherences.append(
            {
                "type": "oubli",
                "severite": "mineure",
                "extrait": "badges d'accès",
                "description": "Aucun lien ne précise à qui sont attribués les badges ni quelles salles ils ouvrent.",
                "suggestion": "Préciser les associations entre Badge, Inscrit/Enseignant et Salle.",
            }
        )

    return json.dumps(
        {"coherent": len(incoherences) == 0, "incoherences": incoherences},
        ensure_ascii=False,
    )


def _mock_generation_response(user_prompt: str) -> str:
    low = user_prompt.lower()
    if "type 'use_case'" in low:
        return json.dumps(
            {
                "title": "Cas d'utilisation du système",
                "diagram_type": "use_case",
                "version": 1,
                "schema_version": "1.1",
                "elements": [
                    {"id": "a_user", "name": "Utilisateur", "kind": "actor"},
                    {"id": "a_admin", "name": "Administrateur", "kind": "actor"},
                    {"id": "uc_auth", "name": "S'authentifier", "kind": "use_case"},
                    {"id": "uc_main", "name": "Effectuer l'opération principale", "kind": "use_case"},
                    {"id": "uc_check", "name": "Vérifier les données", "kind": "use_case"},
                    {"id": "uc_manage", "name": "Gérer les comptes", "kind": "use_case"},
                ],
                "relations": [
                    {"id": "r1", "kind": "association", "source": "a_user", "target": "uc_main"},
                    {"id": "r2", "kind": "include", "source": "uc_main", "target": "uc_auth"},
                    {"id": "r3", "kind": "include", "source": "uc_main", "target": "uc_check"},
                    {"id": "r4", "kind": "association", "source": "a_admin", "target": "uc_manage"},
                    {"id": "r5", "kind": "include", "source": "uc_manage", "target": "uc_auth"},
                ],
            },
            ensure_ascii=False,
        )
    if "type 'sequence'" in low:
        return json.dumps(
            {
                "title": "Scénario nominal principal",
                "diagram_type": "sequence",
                "version": 1,
                "schema_version": "1.1",
                "elements": [
                    {"id": "p_user", "name": "Utilisateur", "kind": "actor"},
                    {"id": "p_ui", "name": "InterfaceWeb", "kind": "boundary"},
                    {"id": "p_ctrl", "name": "Controleur", "kind": "control"},
                    {"id": "p_db", "name": "BaseDonnees", "kind": "database"},
                ],
                "relations": [
                    {"id": "m1", "kind": "sync", "source": "p_user", "target": "p_ui", "label": "soumettreDemande()", "order": 1},
                    {"id": "m2", "kind": "sync", "source": "p_ui", "target": "p_ctrl", "label": "traiter(donnees)", "order": 2},
                    {"id": "m3", "kind": "sync", "source": "p_ctrl", "target": "p_db", "label": "enregistrer()", "order": 3},
                    {"id": "m4", "kind": "return", "source": "p_db", "target": "p_ctrl", "label": "confirmation", "order": 4},
                    {"id": "m5", "kind": "return", "source": "p_ctrl", "target": "p_ui", "label": "resultatOK", "order": 5},
                    {"id": "m6", "kind": "return", "source": "p_ui", "target": "p_user", "label": "afficherConfirmation()", "order": 6},
                ],
            },
            ensure_ascii=False,
        )
    if "type 'activity'" in low:
        return json.dumps(
            {
                "title": "Flux métier principal",
                "diagram_type": "activity",
                "version": 1,
                "schema_version": "1.1",
                "elements": [
                    {"id": "n_init", "name": "Début", "kind": "initial"},
                    {"id": "n_saisie", "name": "Saisir la demande", "kind": "action"},
                    {"id": "n_dec", "name": "Demande valide ?", "kind": "decision"},
                    {"id": "n_traiter", "name": "Exécuter le traitement", "kind": "action"},
                    {"id": "n_erreur", "name": "Signaler l'erreur", "kind": "action"},
                    {"id": "n_fin", "name": "Fin", "kind": "final"},
                ],
                "relations": [
                    {"id": "f1", "kind": "control_flow", "source": "n_init", "target": "n_saisie"},
                    {"id": "f2", "kind": "control_flow", "source": "n_saisie", "target": "n_dec"},
                    {"id": "f3", "kind": "control_flow", "source": "n_dec", "target": "n_traiter", "guard": "oui"},
                    {"id": "f4", "kind": "control_flow", "source": "n_dec", "target": "n_erreur", "guard": "non"},
                    {"id": "f5", "kind": "control_flow", "source": "n_traiter", "target": "n_fin"},
                    {"id": "f6", "kind": "control_flow", "source": "n_erreur", "target": "n_fin"},
                ],
            },
            ensure_ascii=False,
        )
    if "type 'state'" in low:
        return json.dumps(
            {
                "title": "Cycle de vie principal",
                "diagram_type": "state",
                "version": 1,
                "schema_version": "1.1",
                "elements": [
                    {"id": "s_init", "name": "", "kind": "initial"},
                    {"id": "s_brouillon", "name": "Brouillon", "kind": "state", "entry_action": "initialiser()"},
                    {"id": "s_valide", "name": "Validé", "kind": "state"},
                    {"id": "s_annule", "name": "Annulé", "kind": "state"},
                    {"id": "s_fin", "name": "", "kind": "final"},
                ],
                "relations": [
                    {"id": "t1", "kind": "transition", "source": "s_init", "target": "s_brouillon", "event": "creer"},
                    {"id": "t2", "kind": "transition", "source": "s_brouillon", "target": "s_valide", "event": "valider", "guard": "donneesComplet"},
                    {"id": "t3", "kind": "transition", "source": "s_brouillon", "target": "s_annule", "event": "annuler"},
                    {"id": "t4", "kind": "transition", "source": "s_valide", "target": "s_fin", "event": "archiver"},
                    {"id": "t5", "kind": "transition", "source": "s_annule", "target": "s_fin", "event": "cloturer"},
                ],
            },
            ensure_ascii=False,
        )
    if "billets" in low or "trajets" in low:
        diagram = {
            "title": "Plateforme de réservation de billets",
            "diagram_type": "class",
            "version": 1,
            "schema_version": "1.0",
            "elements": [
                {"id": "c_client", "name": "Client", "kind": "class", "attributes": [{"name": "nom", "type": "String", "visibility": "-"}], "methods": []},
                {"id": "c_reservation", "name": "Reservation", "kind": "class", "attributes": [{"name": "date", "type": "Date", "visibility": "-"}], "methods": []},
                {"id": "c_billet", "name": "Billet", "kind": "class", "attributes": [{"name": "passager", "type": "String", "visibility": "-"}, {"name": "numeroSiege", "type": "String", "visibility": "-"}, {"name": "tarif", "type": "double", "visibility": "-"}], "methods": [{"name": "annuler", "params": [], "return_type": "void", "visibility": "+"}]},
                {"id": "c_trajet", "name": "Trajet", "kind": "class", "attributes": [{"name": "villeDepart", "type": "String", "visibility": "-"}, {"name": "villeArrivee", "type": "String", "visibility": "-"}, {"name": "dateHeure", "type": "DateTime", "visibility": "-"}], "methods": []},
                {"id": "c_vehicule", "name": "Vehicule", "kind": "class", "attributes": [{"name": "nbPlaces", "type": "int", "visibility": "-"}], "methods": []},
                {"id": "c_paiement", "name": "Paiement", "kind": "class", "attributes": [{"name": "montant", "type": "double", "visibility": "-"}, {"name": "date", "type": "Date", "visibility": "-"}, {"name": "mode", "type": "ModePaiement", "visibility": "-"}], "methods": []},
                {"id": "e_mode", "name": "ModePaiement", "kind": "enum", "attributes": [{"name": "CARTE", "type": "enum", "visibility": "+"}, {"name": "MOBILE_MONEY", "type": "enum", "visibility": "+"}, {"name": "ESPECES", "type": "enum", "visibility": "+"}], "methods": []},
            ],
            "relations": [
                {"id": "r1", "kind": "association", "source": "c_client", "target": "c_reservation", "source_multiplicity": "1", "target_multiplicity": "0..*"},
                {"id": "r2", "kind": "composition", "source": "c_reservation", "target": "c_billet", "source_multiplicity": "1", "target_multiplicity": "1..*"},
                {"id": "r3", "kind": "association", "source": "c_reservation", "target": "c_paiement", "source_multiplicity": "1", "target_multiplicity": "1"},
                {"id": "r4", "kind": "association", "source": "c_billet", "target": "c_trajet", "source_multiplicity": "0..*", "target_multiplicity": "1"},
                {"id": "r5", "kind": "association", "source": "c_trajet", "target": "c_vehicule", "source_multiplicity": "0..*", "target_multiplicity": "1"},
                {"id": "r6", "kind": "dependency", "source": "c_paiement", "target": "e_mode"},
            ],
        }
    elif "inscription" in low or "filière" in low or "filiere" in low:
        diagram = {
            "title": "Inscription administrative des étudiants",
            "diagram_type": "class",
            "version": 1,
            "schema_version": "1.0",
            "elements": [
                {"id": "c_etudiant", "name": "Etudiant", "kind": "class", "attributes": [{"name": "matricule", "type": "String", "visibility": "-"}, {"name": "nom", "type": "String", "visibility": "-"}, {"name": "prenom", "type": "String", "visibility": "-"}, {"name": "email", "type": "String", "visibility": "-"}], "methods": []},
                {"id": "c_inscription", "name": "Inscription", "kind": "class", "attributes": [{"name": "date", "type": "Date", "visibility": "-"}], "methods": []},
                {"id": "c_annee", "name": "AnneeAcademique", "kind": "class", "attributes": [{"name": "libelle", "type": "String", "visibility": "-"}], "methods": []},
                {"id": "c_filiere", "name": "Filiere", "kind": "class", "attributes": [{"name": "nom", "type": "String", "visibility": "-"}], "methods": []},
                {"id": "c_departement", "name": "Departement", "kind": "class", "attributes": [{"name": "nom", "type": "String", "visibility": "-"}], "methods": []},
                {"id": "c_module", "name": "Module", "kind": "class", "attributes": [{"name": "code", "type": "String", "visibility": "-"}, {"name": "intitule", "type": "String", "visibility": "-"}, {"name": "credits", "type": "int", "visibility": "-"}], "methods": []},
                {"id": "c_enseignant", "name": "Enseignant", "kind": "class", "attributes": [{"name": "nom", "type": "String", "visibility": "-"}], "methods": []},
                {"id": "c_evaluation", "name": "Evaluation", "kind": "class", "attributes": [{"name": "type", "type": "String", "visibility": "-"}, {"name": "coefficient", "type": "double", "visibility": "-"}, {"name": "date", "type": "Date", "visibility": "-"}], "methods": []},
                {"id": "c_note", "name": "Note", "kind": "class", "attributes": [{"name": "valeur", "type": "double", "visibility": "-"}], "methods": []},
            ],
            "relations": [
                {"id": "r1", "kind": "association", "source": "c_etudiant", "target": "c_inscription", "source_multiplicity": "1", "target_multiplicity": "1..*"},
                {"id": "r2", "kind": "association", "source": "c_inscription", "target": "c_annee", "source_multiplicity": "0..*", "target_multiplicity": "1"},
                {"id": "r3", "kind": "association", "source": "c_inscription", "target": "c_filiere", "source_multiplicity": "0..*", "target_multiplicity": "1"},
                {"id": "r4", "kind": "aggregation", "source": "c_departement", "target": "c_filiere", "source_multiplicity": "1", "target_multiplicity": "1..*"},
                {"id": "r5", "kind": "aggregation", "source": "c_filiere", "target": "c_module", "source_multiplicity": "1", "target_multiplicity": "1..*"},
                {"id": "r6", "kind": "association", "source": "c_enseignant", "target": "c_module", "source_multiplicity": "1", "target_multiplicity": "0..*"},
                {"id": "r7", "kind": "composition", "source": "c_module", "target": "c_evaluation", "source_multiplicity": "1", "target_multiplicity": "0..*"},
                {"id": "r8", "kind": "association", "source": "c_etudiant", "target": "c_note", "source_multiplicity": "1", "target_multiplicity": "0..*"},
                {"id": "r9", "kind": "association", "source": "c_note", "target": "c_module", "source_multiplicity": "0..*", "target_multiplicity": "1"},
            ],
        }
    else:
        diagram = {
            "title": "Gestion de bibliothèque",
            "diagram_type": "class",
            "version": 1,
            "schema_version": "1.0",
            "elements": [
                {"id": "c_utilisateur", "name": "Utilisateur", "kind": "abstract", "attributes": [{"name": "nom", "type": "String", "visibility": "-"}], "methods": []},
                {"id": "c_etudiant", "name": "Etudiant", "kind": "class", "attributes": [{"name": "quotaMax", "type": "int", "visibility": "-"}], "methods": []},
                {"id": "c_enseignant", "name": "Enseignant", "kind": "class", "attributes": [{"name": "quotaMax", "type": "int", "visibility": "-"}], "methods": []},
                {"id": "c_livre", "name": "Livre", "kind": "class", "attributes": [{"name": "isbn", "type": "String", "visibility": "-"}, {"name": "titre", "type": "String", "visibility": "-"}, {"name": "auteur", "type": "String", "visibility": "-"}], "methods": []},
                {"id": "c_exemplaire", "name": "Exemplaire", "kind": "class", "attributes": [{"name": "codeBarre", "type": "String", "visibility": "-"}, {"name": "etat", "type": "EtatExemplaire", "visibility": "-"}], "methods": []},
                {"id": "c_emprunt", "name": "Emprunt", "kind": "class", "attributes": [{"name": "dateEmprunt", "type": "Date", "visibility": "-"}, {"name": "dateRetourPrevue", "type": "Date", "visibility": "-"}, {"name": "dateRetourEffective", "type": "Date", "visibility": "-"}], "methods": []},
                {"id": "e_etat", "name": "EtatExemplaire", "kind": "enum", "attributes": [{"name": "DISPONIBLE", "type": "enum", "visibility": "+"}, {"name": "EMPRUNTE", "type": "enum", "visibility": "+"}, {"name": "ENDOMMAGE", "type": "enum", "visibility": "+"}], "methods": []},
            ],
            "relations": [
                {"id": "r1", "kind": "inheritance", "source": "c_etudiant", "target": "c_utilisateur"},
                {"id": "r2", "kind": "inheritance", "source": "c_enseignant", "target": "c_utilisateur"},
                {"id": "r3", "kind": "composition", "source": "c_livre", "target": "c_exemplaire", "source_multiplicity": "1", "target_multiplicity": "1..*"},
                {"id": "r4", "kind": "association", "source": "c_utilisateur", "target": "c_emprunt", "source_multiplicity": "1", "target_multiplicity": "0..*"},
                {"id": "r5", "kind": "association", "source": "c_exemplaire", "target": "c_emprunt", "source_multiplicity": "1", "target_multiplicity": "0..*"},
                {"id": "r6", "kind": "dependency", "source": "c_exemplaire", "target": "e_etat"},
            ],
        }
    return json.dumps(diagram, ensure_ascii=False)


@dataclass
class PasserelleIA:
    """Façade unique d'accès à l'IA avec délai maximal et bascule de secours."""

    primary: LLMProvider
    fallback: LLMProvider | None = None
    timeout_s: float = 15.0
    usage_log: list[LLMCallRecord] = field(default_factory=list)

    def complete(self, system_prompt: str, user_prompt: str, operation: str = "generic") -> str:
        """Appelle le fournisseur principal, puis bascule sur le secours en cas d'échec."""
        start = time.monotonic()
        try:
            output = self.primary.complete(system_prompt, user_prompt, timeout_s=self.timeout_s)
            latency_ms = int((time.monotonic() - start) * 1000)
            self.usage_log.append(
                LLMCallRecord(
                    provider=self.primary.name,
                    model=self.primary.model,
                    operation=operation,
                    latency_ms=latency_ms,
                    success=True,
                )
            )
            return output
        except LLMProviderError as primary_err:
            latency_ms = int((time.monotonic() - start) * 1000)
            self.usage_log.append(
                LLMCallRecord(
                    provider=self.primary.name,
                    model=self.primary.model,
                    operation=operation,
                    latency_ms=latency_ms,
                    success=False,
                    error=str(primary_err),
                )
            )
            if self.fallback is None:
                raise

            fb_start = time.monotonic()
            try:
                output = self.fallback.complete(
                    system_prompt, user_prompt, timeout_s=self.timeout_s
                )
                fb_latency = int((time.monotonic() - fb_start) * 1000)
                self.usage_log.append(
                    LLMCallRecord(
                        provider=self.fallback.name,
                        model=self.fallback.model,
                        operation=operation,
                        latency_ms=fb_latency,
                        success=True,
                        used_fallback=True,
                    )
                )
                return output
            except LLMProviderError as fb_err:
                fb_latency = int((time.monotonic() - fb_start) * 1000)
                self.usage_log.append(
                    LLMCallRecord(
                        provider=self.fallback.name,
                        model=self.fallback.model,
                        operation=operation,
                        latency_ms=fb_latency,
                        success=False,
                        used_fallback=True,
                        error=str(fb_err),
                    )
                )
                raise LLMProviderError(
                    f"Échec principal ({self.primary.name} : {primary_err}) "
                    f"et secours ({self.fallback.name} : {fb_err})."
                ) from fb_err


def build_gateway_from_env(
    provider_override: str | None = None, load_env_file: bool = True
) -> PasserelleIA:
    """Construit la PasserelleIA à partir du .env et des variables d'environnement."""
    if load_env_file:
        load_dotenv()
    choice = (provider_override or os.getenv("AI_PROVIDER") or "auto").lower()
    timeout_s = float(os.getenv("AI_TIMEOUT_SECONDS", "15"))

    primary: LLMProvider
    if choice == "mock":
        primary = MockLLMProvider()
    elif choice == "gemini" or (choice == "auto" and os.getenv("GEMINI_API_KEY")):
        api_key = os.getenv("GEMINI_API_KEY", "")
        if not api_key:
            raise LLMProviderError("Variable GEMINI_API_KEY manquante.")
        primary = GeminiProvider(api_key, model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    elif choice == "mistral" or (choice == "auto" and os.getenv("MISTRAL_API_KEY")):
        api_key = os.getenv("MISTRAL_API_KEY", "")
        if not api_key:
            raise LLMProviderError("Variable MISTRAL_API_KEY manquante.")
        primary = OpenAICompatibleProvider(
            api_key=api_key,
            model=os.getenv("MISTRAL_MODEL", "mistral-small-latest"),
            base_url="https://api.mistral.ai/v1",
            provider_name="mistral",
        )
    elif choice == "openai" or (choice == "auto" and os.getenv("OPENAI_API_KEY")):
        api_key = os.getenv("OPENAI_API_KEY", "")
        if not api_key:
            raise LLMProviderError("Variable OPENAI_API_KEY manquante.")
        primary = OpenAICompatibleProvider(
            api_key=api_key,
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            provider_name="openai",
        )
    elif choice == "ollama":
        primary = OllamaProvider(
            model=os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b"),
            base_url=os.getenv("OLLAMA_URL", "http://localhost:11434"),
        )
    else:
        # Mode sûr hors ligne tant qu'aucune clé API n'est configurée
        primary = MockLLMProvider()

    fallback: LLMProvider | None = None
    gemini_fallback_model = os.getenv("GEMINI_FALLBACK_MODEL", "").strip()
    if (
        primary.name == "gemini"
        and gemini_fallback_model
        and gemini_fallback_model != primary.model
        and os.getenv("GEMINI_API_KEY")
    ):
        fallback = GeminiProvider(os.getenv("GEMINI_API_KEY", ""), model=gemini_fallback_model)
    elif os.getenv("OLLAMA_FALLBACK_ENABLED", "false").lower() == "true" and primary.name != "ollama":
        fallback = OllamaProvider(
            model=os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b"),
            base_url=os.getenv("OLLAMA_URL", "http://localhost:11434"),
        )

    return PasserelleIA(primary=primary, fallback=fallback, timeout_s=timeout_s)
