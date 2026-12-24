"""Schéma pivot JSON multi-diagrammes UML de l'AGL.

Supporte :
- Les 4 diagrammes du périmètre v1 (Rapport d'Inception p. 4) :
    class, use_case, sequence, activity
- Extension bonus demandée :
    state (diagramme d'états-transitions)

Décision d'architecture (ADR-001) :
    L'IA génère un JSON conforme à ce schéma (et non du PlantUML brut).
    - Validation structurelle et sémantique stricte et fiable (P2 / UC3).
    - Rendu interactif éditable côté frontend.
    - Export PlantUML déterministe (UC10 / rendu SVG, PNG, PDF).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

VALID_DIAGRAM_TYPES = ("class", "use_case", "sequence", "activity", "state")

# Types d'éléments valides par type de diagramme
VALID_ELEMENT_KINDS = ("class", "abstract", "interface", "enum")
VALID_USE_CASE_KINDS = ("actor", "use_case", "system")
VALID_SEQUENCE_KINDS = ("actor", "participant", "boundary", "control", "entity", "database")
VALID_ACTIVITY_KINDS = ("initial", "final", "flow_final", "action", "decision", "merge", "fork", "join")
VALID_STATE_KINDS = ("initial", "final", "state", "choice")

VALID_VISIBILITIES = ("+", "-", "#", "~")

# Types de relations valides par type de diagramme
VALID_RELATION_KINDS = (
    "association",
    "aggregation",
    "composition",
    "inheritance",
    "realization",
    "dependency",
)
VALID_USE_CASE_REL_KINDS = ("association", "include", "extend", "inheritance")
VALID_SEQUENCE_MSG_KINDS = ("sync", "async", "return", "create", "destroy")
VALID_ACTIVITY_FLOW_KINDS = ("control_flow", "object_flow")
VALID_STATE_TRANS_KINDS = ("transition",)


@dataclass
class UMLParameter:
    name: str
    type: str = "Any"


@dataclass
class UMLAttribute:
    name: str
    type: str = "String"
    visibility: str = "-"
    is_static: bool = False


@dataclass
class UMLMethod:
    name: str
    params: list[UMLParameter] = field(default_factory=list)
    return_type: str = "void"
    visibility: str = "+"
    is_abstract: bool = False
    is_static: bool = False


@dataclass
class UMLPosition:
    x: float
    y: float


@dataclass
class UMLElement:
    id: str
    name: str
    kind: str = "class"
    attributes: list[UMLAttribute] = field(default_factory=list)
    methods: list[UMLMethod] = field(default_factory=list)
    stereotype: str | None = None
    swimlane: str | None = None
    entry_action: str | None = None
    exit_action: str | None = None
    position: UMLPosition | None = None


@dataclass
class UMLRelation:
    id: str
    kind: str
    source: str
    target: str
    label: str | None = None
    source_multiplicity: str | None = None
    target_multiplicity: str | None = None
    # Champs optionnels selon le type de diagramme
    order: int | None = None  # sequence
    guard: str | None = None  # activity / state
    event: str | None = None  # state
    action: str | None = None  # state


@dataclass
class UMLDiagram:
    title: str
    diagram_type: str
    elements: list[UMLElement] = field(default_factory=list)
    relations: list[UMLRelation] = field(default_factory=list)
    version: int = 1
    schema_version: str = "1.1"

    def to_dict(self) -> dict[str, Any]:
        """Convertit le diagramme en dictionnaire JSON-sérialisable."""
        return asdict(self)


def diagram_from_dict(data: dict[str, Any]) -> UMLDiagram:
    """Instancie un UMLDiagram à partir d'un dict déjà validé structurellement."""
    elements: list[UMLElement] = []
    for raw_el in data.get("elements", []):
        attrs = [
            UMLAttribute(
                name=a["name"],
                type=a.get("type", "String"),
                visibility=a.get("visibility", "-"),
                is_static=bool(a.get("is_static", False)),
            )
            for a in raw_el.get("attributes", [])
            if isinstance(a, dict) and "name" in a
        ]
        methods = [
            UMLMethod(
                name=m["name"],
                params=[
                    UMLParameter(name=p["name"], type=p.get("type", "Any"))
                    for p in m.get("params", [])
                    if isinstance(p, dict) and "name" in p
                ],
                return_type=m.get("return_type", "void"),
                visibility=m.get("visibility", "+"),
                is_abstract=bool(m.get("is_abstract", False)),
                is_static=bool(m.get("is_static", False)),
            )
            for m in raw_el.get("methods", [])
            if isinstance(m, dict) and "name" in m
        ]
        pos_raw = raw_el.get("position")
        pos = (
            UMLPosition(x=float(pos_raw["x"]), y=float(pos_raw["y"]))
            if isinstance(pos_raw, dict) and "x" in pos_raw and "y" in pos_raw
            else None
        )
        elements.append(
            UMLElement(
                id=raw_el["id"],
                name=raw_el.get("name", ""),
                kind=raw_el.get("kind", "class"),
                attributes=attrs,
                methods=methods,
                stereotype=raw_el.get("stereotype"),
                swimlane=raw_el.get("swimlane"),
                entry_action=raw_el.get("entry_action"),
                exit_action=raw_el.get("exit_action"),
                position=pos,
            )
        )

    relations = [
        UMLRelation(
            id=r["id"],
            kind=r.get("kind", "association"),
            source=r["source"],
            target=r["target"],
            label=r.get("label"),
            source_multiplicity=r.get("source_multiplicity"),
            target_multiplicity=r.get("target_multiplicity"),
            order=int(r["order"]) if r.get("order") is not None else None,
            guard=r.get("guard"),
            event=r.get("event"),
            action=r.get("action"),
        )
        for r in data.get("relations", [])
        if isinstance(r, dict)
    ]

    return UMLDiagram(
        title=data["title"],
        diagram_type=data["diagram_type"],
        elements=elements,
        relations=relations,
        version=int(data.get("version", 1)),
        schema_version=str(data.get("schema_version", "1.1")),
    )
