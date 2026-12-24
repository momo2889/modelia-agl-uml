"""Convertisseur déterministe JSON pivot UML → syntaxe PlantUML.

Supporte les 5 types de diagrammes :
- class
- use_case
- sequence
- activity
- state
"""

from __future__ import annotations

from prototypes.uml_schema import UMLDiagram, UMLElement

_CLASS_ARROWS = {
    "association": "--",
    "aggregation": "o--",
    "composition": "*--",
    "inheritance": "--|>",
    "realization": "..|>",
    "dependency": "..>",
}

_SEQ_ARROWS = {
    "sync": "->",
    "async": "->>",
    "return": "-->",
    "create": "->*",
    "destroy": "->x",
}


def _safe_alias(raw_id: str) -> str:
    return "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in raw_id)


def _render_class_element(el: UMLElement) -> list[str]:
    keyword = {
        "class": "class",
        "abstract": "abstract class",
        "interface": "interface",
        "enum": "enum",
    }.get(el.kind, "class")
    stereo = f" <<{el.stereotype}>>" if el.stereotype else ""
    lines = [f"{keyword} {el.name}{stereo} {{"]
    if el.kind == "enum":
        for attr in el.attributes:
            lines.append(f"  {attr.name}")
    else:
        for attr in el.attributes:
            static = "{static} " if attr.is_static else ""
            lines.append(f"  {static}{attr.visibility}{attr.name} : {attr.type}")
        for method in el.methods:
            mods = ""
            if method.is_abstract:
                mods += "{abstract} "
            if method.is_static:
                mods += "{static} "
            params = ", ".join(f"{p.name} : {p.type}" for p in method.params)
            lines.append(f"  {mods}{method.visibility}{method.name}({params}) : {method.return_type}")
    lines.append("}")
    return lines


def _export_class(diagram: UMLDiagram) -> list[str]:
    lines: list[str] = []
    id_to_name = {el.id: el.name for el in diagram.elements}
    for el in diagram.elements:
        lines.extend(_render_class_element(el))
        lines.append("")
    for rel in diagram.relations:
        src = id_to_name.get(rel.source, rel.source)
        tgt = id_to_name.get(rel.target, rel.target)
        arrow = _CLASS_ARROWS.get(rel.kind, "--")
        src_m = f'"{rel.source_multiplicity}" ' if rel.source_multiplicity else ""
        tgt_m = f' "{rel.target_multiplicity}"' if rel.target_multiplicity else ""
        label = f" : {rel.label}" if rel.label else ""
        lines.append(f"{src} {src_m}{arrow}{tgt_m} {tgt}{label}")
    return lines


def _export_use_case(diagram: UMLDiagram) -> list[str]:
    lines = ["left to right direction", ""]
    actors = [e for e in diagram.elements if e.kind == "actor"]
    use_cases = [e for e in diagram.elements if e.kind == "use_case"]
    for a in actors:
        lines.append(f'actor "{a.name}" as {_safe_alias(a.id)}')
    lines.append("")
    lines.append(f'rectangle "{diagram.title}" {{')
    for uc in use_cases:
        lines.append(f'  usecase "{uc.name}" as {_safe_alias(uc.id)}')
    lines.append("}")
    lines.append("")
    for rel in diagram.relations:
        src, tgt = _safe_alias(rel.source), _safe_alias(rel.target)
        if rel.kind == "include":
            lines.append(f"{src} ..> {tgt} : <<include>>")
        elif rel.kind == "extend":
            lines.append(f"{src} ..> {tgt} : <<extend>>")
        elif rel.kind == "inheritance":
            lines.append(f"{src} --|> {tgt}")
        else:
            lines.append(f"{src} --> {tgt}")
    return lines


def _export_sequence(diagram: UMLDiagram) -> list[str]:
    lines = ["autonumber", ""]
    for el in diagram.elements:
        kw = el.kind if el.kind in ("actor", "participant", "boundary", "control", "entity", "database") else "participant"
        lines.append(f'{kw} "{el.name}" as {_safe_alias(el.id)}')
    lines.append("")
    ordered = sorted(
        enumerate(diagram.relations),
        key=lambda pair: (pair[1].order if pair[1].order is not None else 10_000 + pair[0]),
    )
    for _, rel in ordered:
        arrow = _SEQ_ARROWS.get(rel.kind, "->")
        label = rel.label or ""
        lines.append(f"{_safe_alias(rel.source)} {arrow} {_safe_alias(rel.target)} : {label}")
    return lines


def _export_activity(diagram: UMLDiagram) -> list[str]:
    """Export PlantUML d'un diagramme d'activités via syntaxe graphe explicite."""
    lines: list[str] = []
    by_id = {e.id: e for e in diagram.elements}
    # Représentation PlantUML compatible avec tous graphes arbitraires (forks/merges/boucles)
    for el in diagram.elements:
        alias = _safe_alias(el.id)
        if el.kind == "initial":
            lines.append(f'circle "Début" as {alias} #0f172a')
        elif el.kind in ("final", "flow_final"):
            lines.append(f'circle "Fin" as {alias} #dc2626')
        elif el.kind in ("decision", "merge"):
            lines.append(f'diamond "{el.name or "Décision"}" as {alias}')
        elif el.kind in ("fork", "join"):
            lines.append(f'queue "──" as {alias}')
        else:
            lines.append(f'card "{el.name}" as {alias}')
    lines.append("")
    for rel in diagram.relations:
        src = _safe_alias(rel.source)
        tgt = _safe_alias(rel.target)
        guard = rel.guard or rel.label or ""
        suffix = f" : [{guard}]" if guard and by_id.get(rel.source) and by_id[rel.source].kind == "decision" else (f" : {guard}" if guard else "")
        lines.append(f"{src} --> {tgt}{suffix}")
    return lines


def _export_state(diagram: UMLDiagram) -> list[str]:
    lines: list[str] = []
    by_id = {e.id: e for e in diagram.elements}
    for el in diagram.elements:
        alias = _safe_alias(el.id)
        if el.kind == "state":
            lines.append(f'state "{el.name}" as {alias}')
            if el.entry_action:
                lines.append(f"{alias} : entry / {el.entry_action}")
            if el.exit_action:
                lines.append(f"{alias} : exit / {el.exit_action}")
        elif el.kind == "choice":
            lines.append(f"state {alias} <<choice>>")
    lines.append("")
    for rel in diagram.relations:
        src_el = by_id.get(rel.source)
        tgt_el = by_id.get(rel.target)
        src = "[*]" if src_el and src_el.kind == "initial" else _safe_alias(rel.source)
        tgt = "[*]" if tgt_el and tgt_el.kind == "final" else _safe_alias(rel.target)
        parts: list[str] = []
        if rel.event:
            parts.append(rel.event)
        elif rel.label:
            parts.append(rel.label)
        if rel.guard:
            parts.append(f"[{rel.guard}]")
        if rel.action:
            parts.append(f"/ {rel.action}")
        suffix = f" : {' '.join(parts)}" if parts else ""
        lines.append(f"{src} --> {tgt}{suffix}")
    return lines


def to_plantuml(diagram: UMLDiagram) -> str:
    """Génère le code PlantUML pour l'un des 5 types de diagrammes."""
    lines = ["@startuml", f"title {diagram.title}", ""]
    if diagram.diagram_type == "class":
        lines.extend(_export_class(diagram))
    elif diagram.diagram_type == "use_case":
        lines.extend(_export_use_case(diagram))
    elif diagram.diagram_type == "sequence":
        lines.extend(_export_sequence(diagram))
    elif diagram.diagram_type == "activity":
        lines.extend(_export_activity(diagram))
    elif diagram.diagram_type == "state":
        lines.extend(_export_state(diagram))
    else:
        raise NotImplementedError(f"Type de diagramme non supporté : {diagram.diagram_type}")
    lines.append("@enduml")
    return "\n".join(lines)
