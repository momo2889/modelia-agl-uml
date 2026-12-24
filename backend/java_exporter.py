"""Générateur de code Java à partir d'un diagramme de classes UML (UC14 / F16).

Génère des classes, classes abstraites, interfaces et énumérations Java propres
avec visibilité, héritage, implémentations, champs dérivés des relations et stubs de méthodes.
"""

from __future__ import annotations

from prototypes.uml_schema import UMLDiagram, UMLElement

_VIS_MAP = {
    "+": "public ",
    "-": "private ",
    "#": "protected ",
    "~": "",
}

_TYPE_MAP = {
    "string": "String",
    "str": "String",
    "int": "int",
    "integer": "Integer",
    "float": "float",
    "double": "double",
    "bool": "boolean",
    "boolean": "boolean",
    "date": "LocalDate",
    "datetime": "LocalDateTime",
    "void": "void",
    "any": "Object",
}


def _java_type(raw_type: str) -> str:
    clean = (raw_type or "Object").strip()
    return _TYPE_MAP.get(clean.lower(), clean)


def _default_return(return_type: str) -> str:
    low = return_type.lower()
    if low == "void":
        return ""
    if low == "boolean":
        return "return false;"
    if low in ("int", "long", "short", "byte"):
        return "return 0;"
    if low in ("float", "double"):
        return "return 0.0;"
    return "return null;"


def _to_camel(name: str) -> str:
    if not name:
        return "item"
    return name[0].lower() + name[1:]


def _is_many_multiplicity(mult: str | None) -> bool:
    if not mult:
        return False
    m = mult.strip()
    return m == "*" or m.endswith("..*") or (m.split("..")[-1].isdigit() and int(m.split("..")[-1]) > 1)


def generate_java_files(diagram: UMLDiagram) -> dict[str, str]:
    """Retourne un mapping { 'NomClasse.java': code_source }."""
    if diagram.diagram_type != "class":
        raise ValueError("La génération de code Java (UC14) s'applique aux diagrammes de classes.")

    by_id = {el.id: el for el in diagram.elements}
    files: dict[str, str] = {}

    for el in diagram.elements:
        files[f"{el.name}.java"] = _render_java_element(el, diagram, by_id)
    return files


def generate_java_bundle(diagram: UMLDiagram) -> str:
    """Concatène les classes Java générées dans un unique aperçu/fichier lisible."""
    files = generate_java_files(diagram)
    sections = [f"// ===== {filename} =====\n{code}" for filename, code in files.items()]
    return "\n\n".join(sections)


def _render_java_element(
    el: UMLElement, diagram: UMLDiagram, by_id: dict[str, UMLElement]
) -> str:
    imports: set[str] = set()
    extends_name: str | None = None
    implements_names: list[str] = []
    extra_fields: list[str] = []

    for rel in diagram.relations:
        if rel.source == el.id and rel.target in by_id:
            tgt = by_id[rel.target]
            if rel.kind == "inheritance":
                extends_name = tgt.name
            elif rel.kind == "realization":
                implements_names.append(tgt.name)
            elif rel.kind in ("association", "aggregation", "composition"):
                if _is_many_multiplicity(rel.target_multiplicity):
                    imports.add("import java.util.List;")
                    extra_fields.append(f"    private List<{tgt.name}> {_to_camel(tgt.name)}s;")
                else:
                    extra_fields.append(f"    private {tgt.name} {_to_camel(tgt.name)};")

    for attr in el.attributes:
        jt = _java_type(attr.type)
        if jt == "LocalDate":
            imports.add("import java.time.LocalDate;")
        elif jt == "LocalDateTime":
            imports.add("import java.time.LocalDateTime;")

    for method in el.methods:
        rt = _java_type(method.return_type)
        if rt == "LocalDate":
            imports.add("import java.time.LocalDate;")
        elif rt == "LocalDateTime":
            imports.add("import java.time.LocalDateTime;")
        for p in method.params:
            pt = _java_type(p.type)
            if pt == "LocalDate":
                imports.add("import java.time.LocalDate;")
            elif pt == "LocalDateTime":
                imports.add("import java.time.LocalDateTime;")

    lines: list[str] = []
    if imports:
        lines.extend(sorted(imports))
        lines.append("")

    if el.kind == "enum":
        lines.append(f"public enum {el.name} {{")
        vals = [a.name.upper() for a in el.attributes]
        if vals:
            lines.append("    " + ",\n    ".join(vals))
        lines.append("}")
        return "\n".join(lines) + "\n"

    decl_kind = {
        "class": "public class",
        "abstract": "public abstract class",
        "interface": "public interface",
    }.get(el.kind, "public class")
    header = f"{decl_kind} {el.name}"
    if extends_name:
        header += f" extends {extends_name}"
    if implements_names:
        kw = "extends" if el.kind == "interface" else "implements"
        header += f" {kw} {', '.join(implements_names)}"
    lines.append(f"{header} {{")

    if el.kind != "interface":
        for attr in el.attributes:
            vis = _VIS_MAP.get(attr.visibility, "private ")
            static = "static " if attr.is_static else ""
            lines.append(f"    {vis}{static}{_java_type(attr.type)} {attr.name};")
        for f_line in extra_fields:
            lines.append(f_line)
        if el.attributes or extra_fields:
            lines.append("")

    for method in el.methods:
        vis = _VIS_MAP.get(method.visibility, "public ")
        static = "static " if method.is_static else ""
        rt = _java_type(method.return_type)
        params = ", ".join(f"{_java_type(p.type)} {p.name}" for p in method.params)
        if el.kind == "interface" or method.is_abstract:
            prefix = "abstract " if (el.kind == "abstract" and method.is_abstract) else ""
            lines.append(f"    {vis}{prefix}{rt} {method.name}({params});")
        else:
            lines.append(f"    {vis}{static}{rt} {method.name}({params}) {{")
            ret_stmt = _default_return(rt)
            if ret_stmt:
                lines.append(f"        {ret_stmt}")
            lines.append("    }")
        lines.append("")

    if lines[-1] == "":
        lines.pop()
    lines.append("}")
    return "\n".join(lines) + "\n"
