"""Prototype P2 – Validateur UML multi-diagrammes (syntaxe JSON + règles sémantiques).

Couvre les 5 types de diagrammes :
- class (classes, interfaces, classes abstraites, énumérations)
- use_case (acteurs, cas d'utilisation, include, extend, généralisation)
- sequence (participants/lignes de vie, messages ordonnés sync/async/return/create/destroy)
- activity (initial, final, actions, décisions, forks/joins, flux avec gardes)
- state (initial, final, états, choix, transitions événement [garde] / action)

Usage en ligne de commande :
    python3 prototypes/validator.py prototypes/datasets/exemple_valide_bibliotheque.json
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from prototypes.uml_schema import (
    VALID_ACTIVITY_FLOW_KINDS,
    VALID_ACTIVITY_KINDS,
    VALID_DIAGRAM_TYPES,
    VALID_ELEMENT_KINDS,
    VALID_RELATION_KINDS,
    VALID_SEQUENCE_KINDS,
    VALID_SEQUENCE_MSG_KINDS,
    VALID_STATE_KINDS,
    VALID_STATE_TRANS_KINDS,
    VALID_USE_CASE_KINDS,
    VALID_USE_CASE_REL_KINDS,
    VALID_VISIBILITIES,
)

_MULT_PATTERN = re.compile(r"^(?:\*|(\d+)(?:\.\.(\*|\d+))?)$")
_IDENT_PATTERN = re.compile(r"^[A-Za-zÀ-ÖØ-öø-ÿ_][A-Za-zÀ-ÖØ-öø-ÿ0-9_]*$")
_PASCAL_CASE = re.compile(r"^[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9]*$")
_CAMEL_CASE = re.compile(r"^[a-zà-öø-ÿ_][A-Za-zÀ-ÖØ-öø-ÿ0-9_]*$")


@dataclass
class ValidationIssue:
    code: str
    severity: str  # "error" ou "warning"
    path: str
    message: str
    suggestion: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "path": self.path,
            "message": self.message,
            "suggestion": self.suggestion,
        }


@dataclass
class ValidationResult:
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0

    def add_error(self, code: str, path: str, message: str, suggestion: str | None = None) -> None:
        self.issues.append(ValidationIssue(code, "error", path, message, suggestion))

    def add_warning(self, code: str, path: str, message: str, suggestion: str | None = None) -> None:
        self.issues.append(ValidationIssue(code, "warning", path, message, suggestion))

    def format_feedback_for_llm(self) -> str:
        """Formate les erreurs pour la boucle de correction automatique (UC1 A2)."""
        if self.is_valid:
            return "Diagramme valide : aucune erreur détectée."
        lines = [
            f"Le diagramme UML contient {len(self.errors)} erreur(s) à corriger obligatoirement :"
        ]
        for idx, err in enumerate(self.errors, start=1):
            hint = f" Suggestion : {err.suggestion}" if err.suggestion else ""
            lines.append(f"{idx}. [{err.code}] ({err.path}) {err.message}{hint}")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_valid": self.is_valid,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "errors": [e.to_dict() for e in self.errors],
            "warnings": [w.to_dict() for w in self.warnings],
        }


def _is_valid_multiplicity(mult: str) -> tuple[bool, str | None]:
    value = mult.strip()
    match = _MULT_PATTERN.match(value)
    if not match:
        return False, f"Format de multiplicité invalide : « {mult} »."
    low_str, high_str = match.group(1), match.group(2)
    if low_str is not None and high_str is not None and high_str != "*":
        low, high = int(low_str), int(high_str)
        if low > high:
            return False, f"Borne inférieure ({low}) supérieure à la borne supérieure ({high}) dans « {mult} »."
        if low == 0 and high == 0:
            return False, f"La multiplicité « {mult} » n'a pas de sens (aucune instance possible)."
    if low_str is not None and high_str is None and int(low_str) == 0:
        return False, "La multiplicité « 0 » seule est invalide ; utiliser « 0..1 » ou « 0..* »."
    return True, None


def _is_max_multiplicity_gt_one(mult: str) -> bool:
    value = mult.strip()
    if value == "*" or value.endswith("..*"):
        return True
    match = _MULT_PATTERN.match(value)
    if not match:
        return False
    high_str = match.group(2) or match.group(1)
    return bool(high_str and high_str.isdigit() and int(high_str) > 1)


def _detect_cycles(edges: dict[str, list[str]]) -> list[list[str]]:
    WHITE, GRAY, BLACK = 0, 1, 2
    color: dict[str, int] = {}
    stack: list[str] = []
    cycles: list[list[str]] = []

    def dfs(node: str) -> None:
        color[node] = GRAY
        stack.append(node)
        for nxt in edges.get(node, []):
            state = color.get(nxt, WHITE)
            if state == GRAY:
                cycles.append(stack[stack.index(nxt) :] + [nxt])
            elif state == WHITE:
                dfs(nxt)
        stack.pop()
        color[node] = BLACK

    for node in edges:
        if color.get(node, WHITE) == WHITE:
            dfs(node)
    return cycles


def validate_json_string(raw_json: str) -> ValidationResult:
    """Parse une chaîne JSON (tolère un bloc markdown ```json) puis la valide."""
    result = ValidationResult()
    cleaned = raw_json.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        result.add_error(
            "JSON_INVALID",
            "$",
            f"JSON malformé à la ligne {exc.lineno}, colonne {exc.colno} : {exc.msg}.",
            "Renvoyer strictement un objet JSON valide sans texte autour.",
        )
        return result
    return validate_diagram(data)


def validate_diagram(data: Any) -> ValidationResult:
    """Valide structurellement et sémantiquement un dictionnaire de diagramme UML."""
    result = ValidationResult()
    if not isinstance(data, dict):
        result.add_error(
            "ROOT_TYPE",
            "$",
            "La racine du diagramme doit être un objet JSON.",
            "Retourner un objet contenant title, diagram_type, elements et relations.",
        )
        return result

    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        result.add_error(
            "TITLE_MISSING",
            "$.title",
            "Le champ 'title' est obligatoire et doit être une chaîne non vide.",
            "Ajouter un titre court et descriptif au diagramme.",
        )

    diagram_type = data.get("diagram_type")
    if diagram_type not in VALID_DIAGRAM_TYPES:
        result.add_error(
            "DIAGRAM_TYPE_INVALID",
            "$.diagram_type",
            f"Type de diagramme inconnu : {diagram_type!r}.",
            f"Utiliser l'une des valeurs autorisées : {', '.join(VALID_DIAGRAM_TYPES)}.",
        )
        return result

    elements = data.get("elements")
    relations = data.get("relations")
    if not isinstance(elements, list):
        result.add_error("ELEMENTS_TYPE", "$.elements", "Le champ 'elements' doit être une liste.")
        return result
    if not isinstance(relations, list):
        result.add_error("RELATIONS_TYPE", "$.relations", "Le champ 'relations' doit être une liste.")
        return result
    if len(elements) == 0:
        result.add_error(
            "ELEMENTS_EMPTY",
            "$.elements",
            "Le diagramme ne contient aucun élément UML.",
            "Ajouter au moins un élément cohérent avec l'énoncé.",
        )
        return result

    if diagram_type == "class":
        _validate_class_diagram(elements, relations, result)
    elif diagram_type == "use_case":
        _validate_use_case_diagram(elements, relations, result)
    elif diagram_type == "sequence":
        _validate_sequence_diagram(elements, relations, result)
    elif diagram_type == "activity":
        _validate_activity_diagram(elements, relations, result)
    elif diagram_type == "state":
        _validate_state_diagram(elements, relations, result)

    return result


def _index_elements_basic(
    elements: list[Any],
    valid_kinds: tuple[str, ...],
    result: ValidationResult,
    require_name_for_kinds: set[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Indexe les éléments et valide id unique, sorte et nom."""
    by_id: dict[str, dict[str, Any]] = {}
    for idx, el in enumerate(elements):
        path = f"$.elements[{idx}]"
        if not isinstance(el, dict):
            result.add_error("ELEMENT_TYPE", path, "Chaque élément doit être un objet JSON.")
            continue
        el_id = el.get("id")
        if not isinstance(el_id, str) or not el_id.strip():
            result.add_error("ELEMENT_ID_MISSING", f"{path}.id", "Identifiant d'élément manquant.")
            continue
        if el_id in by_id:
            result.add_error("ELEMENT_ID_DUPLICATE", f"{path}.id", f"Identifiant dupliqué : « {el_id} ».")
            continue
        by_id[el_id] = el

        kind = el.get("kind")
        if kind not in valid_kinds:
            result.add_error(
                "ELEMENT_KIND_INVALID",
                f"{path}.kind",
                f"Sorte d'élément invalide : {kind!r}.",
                f"Utiliser l'une des valeurs : {', '.join(valid_kinds)}.",
            )

        name = el.get("name")
        if require_name_for_kinds is None or kind in require_name_for_kinds:
            if not isinstance(name, str) or not name.strip():
                result.add_error("ELEMENT_NAME_MISSING", f"{path}.name", f"Nom manquant pour l'élément '{el_id}'.")
    return by_id


def _validate_relation_base(
    rel: Any,
    idx: int,
    by_id: dict[str, dict[str, Any]],
    valid_kinds: tuple[str, ...],
    seen_rel_ids: set[str],
    result: ValidationResult,
) -> tuple[str, str, str] | None:
    path = f"$.relations[{idx}]"
    if not isinstance(rel, dict):
        result.add_error("RELATION_TYPE", path, "Chaque relation doit être un objet JSON.")
        return None
    rel_id = rel.get("id")
    if not isinstance(rel_id, str) or not rel_id.strip():
        result.add_error("RELATION_ID_MISSING", f"{path}.id", "Identifiant de relation manquant.")
    elif rel_id in seen_rel_ids:
        result.add_error("RELATION_ID_DUPLICATE", f"{path}.id", f"Identifiant de relation dupliqué : « {rel_id} ».")
    else:
        seen_rel_ids.add(rel_id)

    kind = rel.get("kind")
    if kind not in valid_kinds:
        result.add_error(
            "RELATION_KIND_INVALID",
            f"{path}.kind",
            f"Type de relation invalide : {kind!r}.",
            f"Utiliser l'une des valeurs : {', '.join(valid_kinds)}.",
        )

    src = rel.get("source")
    tgt = rel.get("target")
    src_ok = isinstance(src, str) and src in by_id
    tgt_ok = isinstance(tgt, str) and tgt in by_id
    if not src_ok:
        result.add_error(
            "RELATION_SOURCE_UNKNOWN",
            f"{path}.source",
            f"L'élément source « {src} » n'existe pas dans le diagramme.",
            "Corriger l'identifiant source ou créer l'élément manquant.",
        )
    if not tgt_ok:
        result.add_error(
            "RELATION_TARGET_UNKNOWN",
            f"{path}.target",
            f"L'élément cible « {tgt} » n'existe pas dans le diagramme.",
            "Corriger l'identifiant cible ou créer l'élément manquant.",
        )
    if not (src_ok and tgt_ok):
        return None
    return kind, src, tgt


# -----------------------------------------------------------------------------
# 1. Diagramme de classes
# -----------------------------------------------------------------------------
def _validate_class_diagram(
    elements: list[Any], relations: list[Any], result: ValidationResult
) -> None:
    elements_by_id: dict[str, dict[str, Any]] = {}
    seen_names_ci: dict[str, str] = {}

    for idx, el in enumerate(elements):
        path = f"$.elements[{idx}]"
        if not isinstance(el, dict):
            result.add_error("ELEMENT_TYPE", path, "Chaque élément doit être un objet JSON.")
            continue

        el_id = el.get("id")
        if not isinstance(el_id, str) or not el_id.strip():
            result.add_error("ELEMENT_ID_MISSING", f"{path}.id", "Chaque élément doit posséder un 'id' non vide.")
            continue
        if el_id in elements_by_id:
            result.add_error("ELEMENT_ID_DUPLICATE", f"{path}.id", f"Identifiant d'élément dupliqué : « {el_id} ».")
            continue
        elements_by_id[el_id] = el

        name = el.get("name")
        if not isinstance(name, str) or not name.strip():
            result.add_error("CLASS_NAME_MISSING", f"{path}.name", f"L'élément '{el_id}' n'a pas de nom.")
        else:
            name_stripped = name.strip()
            if not _IDENT_PATTERN.match(name_stripped):
                result.add_error(
                    "CLASS_NAME_INVALID",
                    f"{path}.name",
                    f"Nom de classe invalide : « {name} » (espaces ou caractères interdits).",
                    "Utiliser un identifiant sans espace en PascalCase (ex. LigneCommande).",
                )
            elif not _PASCAL_CASE.match(name_stripped):
                result.add_warning(
                    "CLASS_NAME_CONVENTION",
                    f"{path}.name",
                    f"Le nom « {name_stripped} » ne respecte pas la convention PascalCase.",
                )
            name_key = name_stripped.lower()
            if name_key in seen_names_ci:
                result.add_error(
                    "CLASS_NAME_DUPLICATE",
                    f"{path}.name",
                    f"Nom de classe en doublon : « {name_stripped} » (déjà défini comme « {seen_names_ci[name_key]} »).",
                )
            else:
                seen_names_ci[name_key] = name_stripped

        kind = el.get("kind", "class")
        if kind not in VALID_ELEMENT_KINDS:
            result.add_error(
                "ELEMENT_KIND_INVALID",
                f"{path}.kind",
                f"Sorte d'élément invalide : {kind!r}.",
                f"Utiliser l'une des valeurs : {', '.join(VALID_ELEMENT_KINDS)}.",
            )

        attrs = el.get("attributes", [])
        if not isinstance(attrs, list):
            result.add_error("ATTRS_TYPE", f"{path}.attributes", "'attributes' doit être une liste.")
            attrs = []
        seen_attrs: set[str] = set()
        for a_idx, attr in enumerate(attrs):
            a_path = f"{path}.attributes[{a_idx}]"
            if not isinstance(attr, dict):
                result.add_error("ATTR_TYPE", a_path, "Chaque attribut doit être un objet JSON.")
                continue
            a_name = attr.get("name")
            if not isinstance(a_name, str) or not _IDENT_PATTERN.match(a_name.strip()):
                result.add_error("ATTR_NAME_INVALID", f"{a_path}.name", f"Nom d'attribut invalide : {a_name!r}.")
            else:
                clean_name = a_name.strip()
                if clean_name.lower() in seen_attrs:
                    result.add_error("ATTR_DUPLICATE", f"{a_path}.name", f"Attribut « {clean_name} » dupliqué dans « {name} ».")
                seen_attrs.add(clean_name.lower())
                if kind != "enum" and not _CAMEL_CASE.match(clean_name):
                    result.add_warning("ATTR_CONVENTION", f"{a_path}.name", f"L'attribut « {clean_name} » devrait suivre la convention camelCase.")
            vis = attr.get("visibility", "-")
            if vis not in VALID_VISIBILITIES:
                result.add_error("ATTR_VISIBILITY_INVALID", f"{a_path}.visibility", f"Visibilité invalide : {vis!r}.")

        methods = el.get("methods", [])
        if not isinstance(methods, list):
            result.add_error("METHODS_TYPE", f"{path}.methods", "'methods' doit être une liste.")
            methods = []
        seen_method_sigs: set[tuple[str, int]] = set()
        for m_idx, method in enumerate(methods):
            m_path = f"{path}.methods[{m_idx}]"
            if not isinstance(method, dict):
                result.add_error("METHOD_TYPE", m_path, "Chaque méthode doit être un objet JSON.")
                continue
            m_name = method.get("name")
            if not isinstance(m_name, str) or not _IDENT_PATTERN.match(m_name.strip()):
                result.add_error("METHOD_NAME_INVALID", f"{m_path}.name", f"Nom de méthode invalide : {m_name!r}.")
                continue
            if method.get("visibility", "+") not in VALID_VISIBILITIES:
                result.add_error("METHOD_VISIBILITY_INVALID", f"{m_path}.visibility", "Visibilité de méthode invalide.")
            params = method.get("params", [])
            if not isinstance(params, list):
                result.add_error("PARAMS_TYPE", f"{m_path}.params", "'params' doit être une liste.")
                params = []
            seen_params: set[str] = set()
            for p_idx, param in enumerate(params):
                if not isinstance(param, dict) or not isinstance(param.get("name"), str) or not param["name"].strip():
                    result.add_error("PARAM_INVALID", f"{m_path}.params[{p_idx}]", "Paramètre invalide.")
                    continue
                p_name = param["name"].strip().lower()
                if p_name in seen_params:
                    result.add_error("PARAM_DUPLICATE", f"{m_path}.params[{p_idx}].name", f"Paramètre « {param['name']} » dupliqué.")
                seen_params.add(p_name)

            sig = (m_name.strip().lower(), len(params))
            if sig in seen_method_sigs:
                result.add_error("METHOD_DUPLICATE", f"{m_path}.name", f"Méthode « {m_name} » ({len(params)} param.) dupliquée dans « {name} ».")
            seen_method_sigs.add(sig)

            if method.get("is_abstract") and kind == "class":
                result.add_error(
                    "ABSTRACT_METHOD_IN_CONCRETE_CLASS",
                    m_path,
                    f"La méthode abstraite « {m_name} » ne peut pas appartenir à la classe concrète « {name} ».",
                    "Passer la classe en kind='abstract' ou mettre is_abstract=false.",
                )

        if kind == "enum" and len(attrs) == 0:
            result.add_warning("ENUM_EMPTY", path, f"L'énumération « {name} » ne définit aucune valeur.")
        if kind == "class" and len(attrs) == 0 and len(methods) == 0:
            result.add_warning("CLASS_EMPTY", path, f"La classe « {name} » n'a ni attribut ni méthode.")

    seen_rel_ids: set[str] = set()
    connected_ids: set[str] = set()
    inheritance_edges: dict[str, list[str]] = {}

    for idx, rel in enumerate(relations):
        base = _validate_relation_base(rel, idx, elements_by_id, VALID_RELATION_KINDS, seen_rel_ids, result)
        if not base:
            continue
        kind, src, tgt = base
        path = f"$.relations[{idx}]"
        connected_ids.add(src)
        connected_ids.add(tgt)
        src_el, tgt_el = elements_by_id[src], elements_by_id[tgt]
        src_kind, tgt_kind = src_el.get("kind", "class"), tgt_el.get("kind", "class")

        src_mult = rel.get("source_multiplicity")
        tgt_mult = rel.get("target_multiplicity")
        for side_label, mult in (("source_multiplicity", src_mult), ("target_multiplicity", tgt_mult)):
            if mult is not None and mult != "":
                if not isinstance(mult, str):
                    result.add_error("MULT_TYPE", f"{path}.{side_label}", "La multiplicité doit être une chaîne.")
                else:
                    ok, err_msg = _is_valid_multiplicity(mult)
                    if not ok:
                        result.add_error("MULT_INVALID", f"{path}.{side_label}", err_msg or "Multiplicité invalide.", "Exemples : '1', '0..1', '*', '0..*', '1..*'.")

        if kind in ("inheritance", "realization"):
            if src == tgt:
                result.add_error("SELF_INHERITANCE", path, f"Auto-héritage interdit sur « {src_el.get('name', src)} ».")
            if src_mult or tgt_mult:
                result.add_error("INHERITANCE_MULTIPLICITY", path, f"Une relation « {kind} » ne doit pas avoir de multiplicités.")
            inheritance_edges.setdefault(src, []).append(tgt)

        if kind == "inheritance":
            if src_kind == "enum" or tgt_kind == "enum":
                result.add_error("ENUM_INHERITANCE", path, "Une énumération ne peut ni hériter ni être héritée.")
            if src_kind == "interface" and tgt_kind in ("class", "abstract"):
                result.add_error("INTERFACE_EXTENDS_CLASS", path, f"L'interface « {src_el.get('name')} » ne peut pas hériter d'une classe.")

        if kind == "realization" and tgt_kind != "interface":
            result.add_error(
                "REALIZATION_TARGET_NOT_INTERFACE",
                f"{path}.target",
                f"La cible d'une réalisation doit être une interface (actuellement {tgt_kind!r}).",
            )

        if kind == "composition" and isinstance(src_mult, str) and _is_max_multiplicity_gt_one(src_mult):
            result.add_warning(
                "COMPOSITION_SOURCE_MULT",
                f"{path}.source_multiplicity",
                f"Composition avec multiplicité côté composite « {src_mult} » : préférer 0..1 ou 1.",
            )

    for cycle in _detect_cycles(inheritance_edges):
        names = " → ".join(elements_by_id[nid].get("name", nid) for nid in cycle)
        result.add_error("INHERITANCE_CYCLE", "$.relations", f"Cycle d'héritage détecté : {names}.")

    if len(elements_by_id) >= 2:
        for el_id, el in elements_by_id.items():
            if el_id not in connected_ids:
                result.add_warning("ISOLATED_ELEMENT", f"$.elements[{el_id}]", f"L'élément « {el.get('name', el_id)} » n'est relié à aucune autre classe.")


# -----------------------------------------------------------------------------
# 2. Diagramme de cas d'utilisation
# -----------------------------------------------------------------------------
def _validate_use_case_diagram(
    elements: list[Any], relations: list[Any], result: ValidationResult
) -> None:
    by_id = _index_elements_basic(elements, VALID_USE_CASE_KINDS, result)
    actors = [eid for eid, e in by_id.items() if e.get("kind") == "actor"]
    use_cases = [eid for eid, e in by_id.items() if e.get("kind") == "use_case"]
    if not actors:
        result.add_warning("UC_NO_ACTOR", "$.elements", "Aucun acteur défini dans le diagramme de cas d'utilisation.")
    if not use_cases:
        result.add_error("UC_NO_USE_CASE", "$.elements", "Un diagramme de cas d'utilisation doit contenir au moins un cas d'utilisation (kind='use_case').")

    seen_rel_ids: set[str] = set()
    connected: set[str] = set()
    include_edges: dict[str, list[str]] = {}
    for idx, rel in enumerate(relations):
        base = _validate_relation_base(rel, idx, by_id, VALID_USE_CASE_REL_KINDS, seen_rel_ids, result)
        if not base:
            continue
        kind, src, tgt = base
        path = f"$.relations[{idx}]"
        connected.add(src)
        connected.add(tgt)
        sk, tk = by_id[src].get("kind"), by_id[tgt].get("kind")

        if kind in ("include", "extend"):
            if sk != "use_case" or tk != "use_case":
                result.add_error("UC_REL_INVALID", path, f"Une relation « {kind} » ne peut relier que deux cas d'utilisation.")
            if src == tgt:
                result.add_error("UC_SELF_REL", path, f"Auto-relation « {kind} » interdite.")
            if kind == "include":
                include_edges.setdefault(src, []).append(tgt)
        elif kind == "inheritance" and sk != tk:
            result.add_error("UC_INHERITANCE_MISMATCH", path, "La généralisation doit relier deux acteurs ou deux cas d'utilisation.")

    for cycle in _detect_cycles(include_edges):
        names = " → ".join(by_id[nid].get("name", nid) for nid in cycle)
        result.add_error("UC_INCLUDE_CYCLE", "$.relations", f"Cycle « include » détecté : {names}.")

    for eid in actors + use_cases:
        if eid not in connected:
            result.add_warning("ISOLATED_ELEMENT", f"$.elements[{eid}]", f"L'élément « {by_id[eid].get('name', eid)} » n'est relié à rien.")


# -----------------------------------------------------------------------------
# 3. Diagramme de séquence
# -----------------------------------------------------------------------------
def _validate_sequence_diagram(
    elements: list[Any], relations: list[Any], result: ValidationResult
) -> None:
    by_id = _index_elements_basic(elements, VALID_SEQUENCE_KINDS, result)
    if len(by_id) < 2:
        result.add_warning("SEQ_FEW_PARTICIPANTS", "$.elements", "Un diagramme de séquence comporte généralement au moins 2 participants.")
    if len(relations) == 0:
        result.add_error("SEQ_NO_MESSAGES", "$.relations", "Le diagramme de séquence ne contient aucun message.")

    seen_rel_ids: set[str] = set()
    orders: list[int] = []
    for idx, rel in enumerate(relations):
        base = _validate_relation_base(rel, idx, by_id, VALID_SEQUENCE_MSG_KINDS, seen_rel_ids, result)
        if not base:
            continue
        path = f"$.relations[{idx}]"
        if not isinstance(rel.get("label"), str) or not rel["label"].strip():
            result.add_warning("SEQ_MSG_NO_LABEL", f"{path}.label", "Un message de séquence devrait porter un libellé explicite.")
        order = rel.get("order")
        if order is not None:
            if not isinstance(order, int) or order < 1:
                result.add_error("SEQ_ORDER_INVALID", f"{path}.order", "L'attribut 'order' doit être un entier >= 1.")
            else:
                orders.append(order)

    if len(orders) != len(set(orders)):
        result.add_warning("SEQ_DUPLICATE_ORDER", "$.relations", "Plusieurs messages partagent le même numéro d'ordre.")


# -----------------------------------------------------------------------------
# 4. Diagramme d'activités
# -----------------------------------------------------------------------------
def _validate_activity_diagram(
    elements: list[Any], relations: list[Any], result: ValidationResult
) -> None:
    by_id = _index_elements_basic(
        elements,
        VALID_ACTIVITY_KINDS,
        result,
        require_name_for_kinds={"action"},
    )
    initials = [eid for eid, e in by_id.items() if e.get("kind") == "initial"]
    finals = [eid for eid, e in by_id.items() if e.get("kind") in ("final", "flow_final")]
    actions = [eid for eid, e in by_id.items() if e.get("kind") == "action"]

    if not initials:
        result.add_error("ACT_NO_INITIAL", "$.elements", "Un diagramme d'activités doit posséder un nœud initial (kind='initial').")
    if not finals:
        result.add_warning("ACT_NO_FINAL", "$.elements", "Aucun nœud final (kind='final') défini.")
    if not actions:
        result.add_error("ACT_NO_ACTION", "$.elements", "Un diagramme d'activités doit contenir au moins une action (kind='action').")

    seen_rel_ids: set[str] = set()
    outgoing: dict[str, list[dict[str, Any]]] = {}
    connected: set[str] = set()
    for idx, rel in enumerate(relations):
        base = _validate_relation_base(rel, idx, by_id, VALID_ACTIVITY_FLOW_KINDS, seen_rel_ids, result)
        if not base:
            continue
        _, src, tgt = base
        path = f"$.relations[{idx}]"
        connected.add(src)
        connected.add(tgt)
        outgoing.setdefault(src, []).append(rel)
        if by_id[src].get("kind") in ("final", "flow_final"):
            result.add_error("ACT_OUT_FROM_FINAL", path, "Un nœud final ne peut pas avoir de transition sortante.")
        if by_id[tgt].get("kind") == "initial":
            result.add_error("ACT_IN_TO_INITIAL", path, "Le nœud initial ne devrait pas avoir de transition entrante.")

    for eid, el in by_id.items():
        if el.get("kind") == "decision":
            outs = outgoing.get(eid, [])
            if len(outs) >= 2 and any(not (r.get("guard") or r.get("label")) for r in outs):
                result.add_warning("ACT_DECISION_UNGUARDED", f"$.elements[{eid}]", "Une décision devrait avoir une garde ([condition]) sur chaque branche sortante.")
        if len(by_id) >= 2 and eid not in connected:
            result.add_warning("ISOLATED_ELEMENT", f"$.elements[{eid}]", f"Le nœud « {el.get('name') or eid} » est isolé.")


# -----------------------------------------------------------------------------
# 5. Diagramme d'états-transitions
# -----------------------------------------------------------------------------
def _validate_state_diagram(
    elements: list[Any], relations: list[Any], result: ValidationResult
) -> None:
    by_id = _index_elements_basic(
        elements,
        VALID_STATE_KINDS,
        result,
        require_name_for_kinds={"state"},
    )
    initials = [eid for eid, e in by_id.items() if e.get("kind") == "initial"]
    states = [eid for eid, e in by_id.items() if e.get("kind") == "state"]
    if not initials:
        result.add_error("STATE_NO_INITIAL", "$.elements", "Un diagramme d'états doit contenir un état initial (kind='initial').")
    if not states:
        result.add_error("STATE_NO_STATE", "$.elements", "Un diagramme d'états doit contenir au moins un état (kind='state').")

    seen_rel_ids: set[str] = set()
    connected: set[str] = set()
    for idx, rel in enumerate(relations):
        base = _validate_relation_base(rel, idx, by_id, VALID_STATE_TRANS_KINDS, seen_rel_ids, result)
        if not base:
            continue
        _, src, tgt = base
        path = f"$.relations[{idx}]"
        connected.add(src)
        connected.add(tgt)
        if by_id[src].get("kind") == "final":
            result.add_error("STATE_OUT_FROM_FINAL", path, "Un état final ne peut pas avoir de transition sortante.")
        if by_id[tgt].get("kind") == "initial":
            result.add_error("STATE_IN_TO_INITIAL", path, "L'état initial ne doit pas avoir de transition entrante.")

    for eid in states:
        if len(by_id) >= 2 and eid not in connected:
            result.add_warning("ISOLATED_ELEMENT", f"$.elements[{eid}]", f"L'état « {by_id[eid].get('name', eid)} » est inaccessible/isolé.")


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage : python3 prototypes/validator.py <chemin_diagramme.json>")
        return 2
    file_path = Path(sys.argv[1])
    if not file_path.exists():
        print(f"Fichier introuvable : {file_path}")
        return 2
    raw = file_path.read_text(encoding="utf-8")
    res = validate_json_string(raw)
    print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
    return 0 if res.is_valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
