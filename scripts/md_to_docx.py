"""Générateur OOXML (.docx) 100 % bibliothèque standard Python.

Convertit les livrables Markdown du Processus Unifié en véritables fichiers
Microsoft Word (.docx) professionnels, reprenant l'identité visuelle du rapport
d'Inception ESP / UCAD (couverture, titres numérotés, tableaux stylés, encadrés,
blocs de code, en-tête et pied de page).
"""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

# Palette inspirée du Rapport_Phase_Inception_AGL_UML_v9.docx
NAVY = "0F172A"
BLUE = "1E3A8A"
ACCENT = "2563EB"
LIGHT_BLUE = "EFF6FF"
ZEBRA = "F8FAFC"
BORDER = "CBD5E1"
MUTED = "64748B"
CODE_BG = "F1F5F9"
TEXT = "1E293B"

CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>
  <Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>
"""

RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>
"""

DOC_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>
</Relationships>
"""

STYLES_XML = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault>
      <w:rPr>
        <w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>
        <w:color w:val="{TEXT}"/>
        <w:sz w:val="21"/>
        <w:szCs w:val="21"/>
      </w:rPr>
    </w:rPrDefault>
    <w:pPrDefault>
      <w:pPr><w:spacing w:after="100" w:line="260" w:lineRule="auto"/></w:pPr>
    </w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
    <w:pPr>
      <w:keepNext/>
      <w:spacing w:before="280" w:after="120"/>
      <w:pBdr><w:bottom w:val="single" w:sz="12" w:space="4" w:color="{ACCENT}"/></w:pBdr>
    </w:pPr>
    <w:rPr><w:b/><w:color w:val="{BLUE}"/><w:sz w:val="30"/><w:szCs w:val="30"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/>
    <w:pPr><w:keepNext/><w:spacing w:before="200" w:after="80"/></w:pPr>
    <w:rPr><w:b/><w:color w:val="{NAVY}"/><w:sz w:val="25"/><w:szCs w:val="25"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading3">
    <w:name w:val="heading 3"/>
    <w:pPr><w:keepNext/><w:spacing w:before="140" w:after="60"/></w:pPr>
    <w:rPr><w:b/><w:color w:val="{ACCENT}"/><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr>
  </w:style>
</w:styles>
"""


def _core_xml(title: str) -> str:
    t = escape(title)
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
                   xmlns:dc="http://purl.org/dc/elements/1.1/">
  <dc:title>{t}</dc:title>
  <dc:creator>Équipe Projet IPDL — ESP / UCAD (DIC 2)</dc:creator>
  <dc:description>Livrable Processus Unifié — AGL de modélisation UML piloté par l'IA (Modelia)</dc:description>
</cp:coreProperties>
"""


def _header_xml(phase_label: str) -> str:
    lbl = escape(phase_label)
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:p>
    <w:pPr>
      <w:pBdr><w:bottom w:val="single" w:sz="4" w:space="4" w:color="{BORDER}"/></w:pBdr>
      <w:spacing w:after="60"/>
    </w:pPr>
    <w:r><w:rPr><w:b/><w:color w:val="{BLUE}"/><w:sz w:val="18"/></w:rPr><w:t>Modelia — AGL UML piloté par l’IA</w:t></w:r>
    <w:r><w:rPr><w:color w:val="{MUTED}"/><w:sz w:val="18"/></w:rPr><w:t xml:space="preserve">   |   {lbl}</w:t></w:r>
  </w:p>
</w:hdr>
"""


def _footer_xml() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:p>
    <w:pPr>
      <w:jc w:val="center"/>
      <w:pBdr><w:top w:val="single" w:sz="4" w:space="4" w:color="{BORDER}"/></w:pBdr>
    </w:pPr>
    <w:r><w:rPr><w:color w:val="{MUTED}"/><w:sz w:val="17"/></w:rPr><w:t xml:space="preserve">Projet IPDL – ESP / UCAD – DIC 2   |   Page </w:t></w:r>
    <w:r><w:fldChar w:fldCharType="begin"/></w:r>
    <w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>
    <w:r><w:fldChar w:fldCharType="separate"/></w:r>
    <w:r><w:rPr><w:color w:val="{MUTED}"/><w:sz w:val="17"/></w:rPr><w:t>1</w:t></w:r>
    <w:r><w:fldChar w:fldCharType="end"/></w:r>
    <w:r><w:rPr><w:color w:val="{MUTED}"/><w:sz w:val="17"/></w:rPr><w:t xml:space="preserve"> / </w:t></w:r>
    <w:r><w:fldChar w:fldCharType="begin"/></w:r>
    <w:r><w:instrText xml:space="preserve"> NUMPAGES </w:instrText></w:r>
    <w:r><w:fldChar w:fldCharType="separate"/></w:r>
    <w:r><w:rPr><w:color w:val="{MUTED}"/><w:sz w:val="17"/></w:rPr><w:t>1</w:t></w:r>
    <w:r><w:fldChar w:fldCharType="end"/></w:r>
  </w:p>
</w:ftr>
"""


# Parseur inline markdown minimal : **gras**, *italique*, `code`, [texte](lien)
_INLINE_RE = re.compile(
    r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\)|\*[^*\s][^*]*\*)"
)


def _render_inline_runs(text: str, base_color: str = TEXT, base_size: int = 21) -> str:
    parts: list[str] = []
    pos = 0
    for m in _INLINE_RE.finditer(text):
        if m.start() > pos:
            plain = escape(text[pos : m.start()])
            parts.append(
                f'<w:r><w:rPr><w:color w:val="{base_color}"/><w:sz w:val="{base_size}"/></w:rPr>'
                f'<w:t xml:space="preserve">{plain}</w:t></w:r>'
            )
        tok = m.group(0)
        if tok.startswith("**") and tok.endswith("**"):
            inner = escape(tok[2:-2].replace("`", ""))
            parts.append(
                f'<w:r><w:rPr><w:b/><w:color w:val="{base_color}"/><w:sz w:val="{base_size}"/></w:rPr>'
                f'<w:t xml:space="preserve">{inner}</w:t></w:r>'
            )
        elif tok.startswith("`") and tok.endswith("`"):
            inner = escape(tok[1:-1])
            parts.append(
                f'<w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/>'
                f'<w:color w:val="{BLUE}"/><w:sz w:val="{max(16, base_size - 2)}"/>'
                f'<w:shd w:val="clear" w:color="auto" w:fill="{CODE_BG}"/></w:rPr>'
                f'<w:t xml:space="preserve">{inner}</w:t></w:r>'
            )
        elif tok.startswith("[") and "](" in tok:
            label = escape(tok[1 : tok.index("](")].replace("`", ""))
            parts.append(
                f'<w:r><w:rPr><w:color w:val="{ACCENT}"/><w:u w:val="single"/><w:sz w:val="{base_size}"/></w:rPr>'
                f'<w:t xml:space="preserve">{label}</w:t></w:r>'
            )
        elif tok.startswith("*") and tok.endswith("*"):
            inner = escape(tok[1:-1].replace("`", ""))
            parts.append(
                f'<w:r><w:rPr><w:i/><w:color w:val="{base_color}"/><w:sz w:val="{base_size}"/></w:rPr>'
                f'<w:t xml:space="preserve">{inner}</w:t></w:r>'
            )
        pos = m.end()

    if pos < len(text):
        plain = escape(text[pos:])
        parts.append(
            f'<w:r><w:rPr><w:color w:val="{base_color}"/><w:sz w:val="{base_size}"/></w:rPr>'
            f'<w:t xml:space="preserve">{plain}</w:t></w:r>'
        )
    return "".join(parts)


def _para(text: str, style: str | None = None, left_indent: int = 0, bullet: bool = False) -> str:
    ppr_parts: list[str] = []
    if style:
        ppr_parts.append(f'<w:pStyle w:val="{style}"/>')
    if left_indent:
        ppr_parts.append(f'<w:ind w:left="{left_indent}" w:hanging="180"/>')
    ppr = f"<w:pPr>{''.join(ppr_parts)}</w:pPr>" if ppr_parts else ""
    prefix = (
        f'<w:r><w:rPr><w:b/><w:color w:val="{ACCENT}"/><w:sz w:val="21"/></w:rPr>'
        f'<w:t xml:space="preserve">•  </w:t></w:r>'
        if bullet
        else ""
    )
    size = 30 if style == "Heading1" else 25 if style == "Heading2" else 22 if style == "Heading3" else 21
    color = BLUE if style == "Heading1" else NAVY if style == "Heading2" else ACCENT if style == "Heading3" else TEXT
    return f"<w:p>{ppr}{prefix}{_render_inline_runs(text, base_color=color, base_size=size)}</w:p>"


def _callout(text: str, fill: str = LIGHT_BLUE, accent: str = ACCENT) -> str:
    return (
        f'<w:p><w:pPr>'
        f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>'
        f'<w:pBdr><w:left w:val="single" w:sz="24" w:space="10" w:color="{accent}"/></w:pBdr>'
        f'<w:spacing w:before="100" w:after="120" w:line="260" w:lineRule="auto"/>'
        f'<w:ind w:left="140" w:right="140"/>'
        f'</w:pPr>{_render_inline_runs(text, base_color=NAVY, base_size=20)}</w:p>'
    )


def _code_block(lines: list[str]) -> str:
    xml_lines: list[str] = []
    for line in lines:
        safe = escape(line)
        xml_lines.append(
            f'<w:p><w:pPr>'
            f'<w:shd w:val="clear" w:color="auto" w:fill="{CODE_BG}"/>'
            f'<w:pBdr><w:left w:val="single" w:sz="12" w:space="8" w:color="{BORDER}"/></w:pBdr>'
            f'<w:spacing w:before="0" w:after="0" w:line="220" w:lineRule="auto"/>'
            f'<w:ind w:left="140" w:right="100"/>'
            f'</w:pPr>'
            f'<w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/>'
            f'<w:color w:val="{NAVY}"/><w:sz w:val="16"/></w:rPr>'
            f'<w:t xml:space="preserve">{safe if safe else " "}</w:t></w:r></w:p>'
        )
    xml_lines.append('<w:p><w:pPr><w:spacing w:after="80"/></w:pPr></w:p>')
    return "".join(xml_lines)


def _table_xml(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    ncols = max(len(r) for r in rows)
    total_w = 9600
    col_w = max(800, total_w // ncols)
    grid = "".join(f'<w:gridCol w:w="{col_w}"/>' for _ in range(ncols))

    body_rows: list[str] = []
    for r_idx, row in enumerate(rows):
        is_hdr = r_idx == 0
        fill = NAVY if is_hdr else (ZEBRA if r_idx % 2 == 0 else "FFFFFF")
        cells: list[str] = []
        for c_idx in range(ncols):
            raw_cell = row[c_idx].strip() if c_idx < len(row) else ""
            txt_color = "FFFFFF" if is_hdr else TEXT
            inner_runs = _render_inline_runs(raw_cell, base_color=txt_color, base_size=18 if not is_hdr else 19)
            if is_hdr:
                inner_runs = re.sub(r"<w:rPr>", "<w:rPr><w:b/>", inner_runs)
            cells.append(
                f'<w:tc><w:tcPr>'
                f'<w:tcW w:w="{col_w}" w:type="dxa"/>'
                f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>'
                f'<w:tcMar><w:top w:w="70" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/>'
                f'<w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tcMar>'
                f'<w:vAlign w:val="center"/>'
                f'</w:tcPr>'
                f'<w:p><w:pPr><w:spacing w:before="20" w:after="20" w:line="230" w:lineRule="auto"/></w:pPr>{inner_runs}</w:p>'
                f'</w:tc>'
            )
        hdr_tag = "<w:trPr><w:tblHeader/></w:trPr>" if is_hdr else ""
        body_rows.append(f"<w:tr>{hdr_tag}{''.join(cells)}</w:tr>")

    return (
        f'<w:tbl><w:tblPr>'
        f'<w:tblW w:w="{total_w}" w:type="dxa"/>'
        f'<w:tblBorders>'
        f'<w:top w:val="single" w:sz="6" w:color="{BORDER}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:color="{BORDER}"/>'
        f'<w:left w:val="none"/><w:right w:val="none"/>'
        f'<w:insideH w:val="single" w:sz="4" w:color="{BORDER}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:color="E2E8F0"/>'
        f'</w:tblBorders>'
        f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid>{"".join(body_rows)}</w:tbl>'
        f'<w:p><w:pPr><w:spacing w:after="100"/></w:pPr></w:p>'
    )


def _cover_page(phase_badge: str, title: str, subtitle: str, meta_rows: list[tuple[str, str]]) -> str:
    table_rows = [["Élément", "Valeur"]] + [[k, v] for k, v in meta_rows]
    return (
        f'<w:p><w:pPr><w:spacing w:before="600" w:after="80"/><w:jc w:val="center"/></w:pPr>'
        f'<w:r><w:rPr><w:b/><w:color w:val="{BLUE}"/><w:sz w:val="24"/></w:rPr>'
        f'<w:t>ÉCOLE SUPÉRIEURE POLYTECHNIQUE – UCAD</w:t></w:r></w:p>'
        f'<w:p><w:pPr><w:spacing w:after="800"/><w:jc w:val="center"/></w:pPr>'
        f'<w:r><w:rPr><w:color w:val="{MUTED}"/><w:sz w:val="21"/></w:rPr>'
        f'<w:t>Département Génie Informatique  •  DIC 2</w:t></w:r></w:p>'
        f'<w:p><w:pPr><w:shd w:val="clear" w:color="auto" w:fill="{NAVY}"/>'
        f'<w:spacing w:before="200" w:after="120"/><w:jc w:val="center"/>'
        f'<w:ind w:left="200" w:right="200"/></w:pPr>'
        f'<w:r><w:rPr><w:b/><w:color w:val="FFFFFF"/><w:sz w:val="20"/></w:rPr>'
        f'<w:t xml:space="preserve">   {escape(phase_badge.upper())}   </w:t></w:r></w:p>'
        f'<w:p><w:pPr><w:spacing w:before="260" w:after="120"/><w:jc w:val="center"/></w:pPr>'
        f'<w:r><w:rPr><w:b/><w:color w:val="{NAVY}"/><w:sz w:val="44"/></w:rPr>'
        f'<w:t>{escape(title)}</w:t></w:r></w:p>'
        f'<w:p><w:pPr><w:spacing w:after="700"/><w:jc w:val="center"/></w:pPr>'
        f'<w:r><w:rPr><w:i/><w:color w:val="{ACCENT}"/><w:sz w:val="24"/></w:rPr>'
        f'<w:t>{escape(subtitle)}</w:t></w:r></w:p>'
        f'{_table_xml(table_rows)}'
        f'<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
    )


def markdown_to_body_xml(md_text: str) -> str:
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()

        if not stripped:
            i += 1
            continue

        if stripped.startswith("```"):
            i += 1
            code_lines: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            out.append(_code_block(code_lines))
            i += 1
            continue

        if stripped == "---":
            out.append(
                f'<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="{BORDER}"/></w:pBdr>'
                f'<w:spacing w:before="80" w:after="80"/></w:pPr></w:p>'
            )
            i += 1
            continue

        if stripped.startswith("|") and "|" in stripped[1:]:
            tbl_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                tbl_lines.append(lines[i].strip())
                i += 1
            rows: list[list[str]] = []
            for tl in tbl_lines:
                # Ignore separator row | :--- | :---: |
                if re.match(r"^\|[\s:\-|]+\|$", tl):
                    continue
                cells = [c.strip() for c in tl.strip("|").split("|")]
                rows.append(cells)
            out.append(_table_xml(rows))
            continue

        if stripped.startswith("# "):
            out.append(_para(stripped[2:].strip(), style="Heading1"))
            i += 1
            continue
        if stripped.startswith("## "):
            out.append(_para(stripped[3:].strip(), style="Heading2"))
            i += 1
            continue
        if stripped.startswith("### "):
            out.append(_para(stripped[4:].strip(), style="Heading3"))
            i += 1
            continue

        if stripped.startswith("> "):
            quote_parts = [stripped[2:].strip()]
            i += 1
            while i < len(lines) and lines[i].strip().startswith("> "):
                quote_parts.append(lines[i].strip()[2:].strip())
                i += 1
            out.append(_callout(" ".join(quote_parts)))
            continue

        if re.match(r"^[-*]\s+", stripped):
            out.append(_para(re.sub(r"^[-*]\s+", "", stripped), left_indent=360, bullet=True))
            i += 1
            continue

        num_m = re.match(r"^(\d+\.)\s+(.*)$", stripped)
        if num_m:
            out.append(_para(f"**{num_m.group(1)}** {num_m.group(2)}", left_indent=360))
            i += 1
            continue

        out.append(_para(stripped))
        i += 1

    return "".join(out)


def build_docx(
    output_path: Path,
    phase_badge: str,
    title: str,
    subtitle: str,
    meta_rows: list[tuple[str, str]],
    md_sections: list[tuple[str, str]],
) -> None:
    """Assemble un fichier .docx valide à partir d'une page de garde et de sections Markdown."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    body_parts = [_cover_page(phase_badge, title, subtitle, meta_rows)]
    for idx, (sec_heading, md_content) in enumerate(md_sections):
        if idx > 0:
            body_parts.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
        if sec_heading:
            body_parts.append(_callout(f"**{sec_heading}**", fill=LIGHT_BLUE, accent=BLUE))
        body_parts.append(markdown_to_body_xml(md_content))

    sect_pr = (
        '<w:sectPr>'
        '<w:headerReference w:type="default" r:id="rId2"/>'
        '<w:footerReference w:type="default" r:id="rId3"/>'
        '<w:pgSz w:w="11906" w:h="16838"/>'  # A4
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567"/>'
        '<w:titlePg/>'
        '</w:sectPr>'
    )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<w:body>{"".join(body_parts)}{sect_pr}</w:body></w:document>'
    )

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
        zf.writestr("_rels/.rels", RELS_XML)
        zf.writestr("docProps/core.xml", _core_xml(title))
        zf.writestr("word/_rels/document.xml.rels", DOC_RELS_XML)
        zf.writestr("word/styles.xml", STYLES_XML)
        zf.writestr("word/header1.xml", _header_xml(phase_badge))
        zf.writestr("word/footer1.xml", _footer_xml())
        zf.writestr("word/document.xml", document_xml)


def generate_all_up_docx(root_dir: Path) -> list[Path]:
    docs_dir = root_dir / "docs"
    out_dir = docs_dir / "word"
    team = "Natou CISSÉ, Modou CISSÉ, Mame Aïta NDOYE, Mame Diarra Bousso NDIAYE, Fatou Ndiaye SOW, Mouhamadou Ben Abdoulaye DIOP"
    generated: list[Path] = []

    def _read(rel: str) -> str:
        return (docs_dir / rel).read_text(encoding="utf-8")

    # 1. Phase 2 : Élaboration (Jalon J2)
    p2 = out_dir / "Rapport_Phase_Elaboration_J2.docx"
    build_docx(
        output_path=p2,
        phase_badge="Processus Unifié • Phase 2 • Élaboration (J2)",
        title="Rapport d’Élaboration — Architecture et Prototypes",
        subtitle="AGL de modélisation UML piloté par l’IA (Modelia) • Itérations E1 & E2",
        meta_rows=[
            ("Phase présentée", "Phase 2 : Élaboration (Itérations E1 & E2, semaines 3 – 6)"),
            ("Jalon de fin", "J2 : Architecture du cycle de vie"),
            ("Modèle IA retenu", "Google Gemini 2.5 Flash (avec PasserelleIA interchangeable)"),
            ("Équipe", team),
        ],
        md_sections=[
            ("Synthèse et validation du jalon J2", _read("elaboration/Rapport_Phase_Elaboration_J2.md")),
            ("Itération E1 — Fiches détaillées UC2, UC3 et ADR-001", _read("elaboration/E1_fiches_UC2_UC3.md")),
            ("Itération E1 — Bilan réel des prototypes P1, P2, P3", _read("elaboration/E1_bilan_prototypes.md")),
            ("Itération E2 — Fiches détaillées UC5 et UC8 à UC12", _read("elaboration/E2_fiches_UC5_UC8_a_UC12.md")),
            ("Itération E2 — Traçabilité complète et modèle BCE", _read("elaboration/E2_traceabilite_et_analyse_BCE.md")),
            ("Itération E2 — Contrat d’API REST / JSON et RBAC", _read("elaboration/E2_api_rest.md")),
            ("Itération E2 — Étude du volet accompagnement du processus (R8)", _read("elaboration/E2_etude_volet_processus.md")),
            ("Annexe technique — Schéma PostgreSQL complet (E2)", "```sql\n" + _read("elaboration/E2_schema_db.sql") + "\n```"),
        ],
    )
    generated.append(p2)

    # 2. Phase 3 : Construction (Jalon J3)
    p3 = out_dir / "Rapport_Phase_Construction_J3.docx"
    build_docx(
        output_path=p3,
        phase_badge="Processus Unifié • Phase 3 • Construction (J3)",
        title="Rapport de Construction — Logiciel Modelia",
        subtitle="Itérations C1, C2 et C3 • Moteur 5 diagrammes, Backend RBAC et Interface débutant",
        meta_rows=[
            ("Phase présentée", "Phase 3 : Construction (Itérations C1, C2 & C3, semaines 7 – 12)"),
            ("Jalon de fin", "J3 : Capacité opérationnelle initiale"),
            ("Types UML supportés", "Classes, Cas d’utilisation, Séquence, Activités, États-transitions"),
            ("Tests automatisés", "38 / 38 tests réussis + vérifications syntaxe JS"),
            ("Équipe", team),
        ],
        md_sections=[
            ("Itération C1 — Moteur multi-diagrammes & Backend UC1–UC16", _read("construction/Rapport_Iteration_C1.md")),
            ("Itérations C2 & C3 — Application finale ergonomique Modelia", _read("construction/Rapport_Iteration_C2_C3.md")),
        ],
    )
    generated.append(p3)

    # 3. Phase 4 : Transition (Jalon J4)
    p4 = out_dir / "Rapport_Phase_Transition_J4.docx"
    build_docx(
        output_path=p4,
        phase_badge="Processus Unifié • Phase 4 • Transition (J4)",
        title="Dossier de Transition, Tests et Recette",
        subtitle="Plan de tests, scénario de démonstration et guide d’utilisation",
        meta_rows=[
            ("Phase présentée", "Phase 4 : Transition (Itération T1, semaines 13 – 14)"),
            ("Jalon de fin", "J4 : Livraison du produit"),
            ("Application livrée", "python3 app_server.py → http://127.0.0.1:8080"),
            ("Équipe", team),
        ],
        md_sections=[
            ("Plan de tests, recette et guide de lancement", _read("transition/Plan_de_Tests_et_Recette_T1.md")),
        ],
    )
    generated.append(p4)

    # 4. Cahier d'échantillons & exercices UML
    ex_md = docs_dir / "exercices" / "Echantillons_Exercices_UML.md"
    if ex_md.is_file():
        p_ex = out_dir / "Echantillons_Exercices_UML.docx"
        build_docx(
            output_path=p_ex,
            phase_badge="Support de test & Soutenance • Modelia",
            title="Cahier d’échantillons et d’exercices UML",
            subtitle="18 scénarios prêts à copier-coller (5 types de diagrammes + textes piégés)",
            meta_rows=[
                ("Objectif", "Tester la qualité de génération et de détection d’incohérences de Modelia"),
                ("Contenu", "3 exercices par type (Classes, Cas d’utilisation, Séquence, Activités, États) + 3 textes piégés"),
                ("Niveaux", "Facile, Intermédiaire, Avancé"),
                ("Équipe", team),
            ],
            md_sections=[
                ("Mode d’emploi rapide", "Copiez n’importe quel texte ci-dessous dans **Modelia** (`http://127.0.0.1:8080`), cliquez d’abord sur **Vérifier la cohérence du texte**, choisissez le type de vue indiqué, puis cliquez sur **Créer mon diagramme**.\n\n" + ex_md.read_text(encoding="utf-8")),
            ],
        )
        generated.append(p_ex)

    return generated


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    files = generate_all_up_docx(root)
    for f in files:
        print(f"Généré : {f} ({f.stat().st_size:,} octets)")
