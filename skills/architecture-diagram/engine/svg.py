"""Editable SVG emission and output editability validation."""

from __future__ import annotations

from .connectors import DASHED_LINES, GLYPHS, edge_glyphs
from .diagnostics import Diagnostic, SEVERITY_ERROR
from .icons import IconRef
from .layout import (
    EDGE_LABEL_FONT_SIZE,
    ICON,
    ICON_INSET,
    ICON_RADIUS,
    MARGIN,
    MIN_NODE_TEXT_FONT_SIZE,
    NODE_LABEL_FONT_SIZE,
    NODE_SUBLABEL_FONT_SIZE,
    NODE_TEXT_PADDING,
    SOURCE_BADGE_FONT_SIZE,
    SOURCE_BADGE_LINE_H,
    TITLE_FONT_SIZE,
    ZONE_TITLE_FONT_SIZE,
    Box,
    icon_box,
    source_badge_text,
    text_width,
    zone_ancestors,
)
from .model import ICON_SHAPE, MARKER_SHAPES, RELATION_TYPES, Edge, Node, Spec, Zone
from .routing import RoutedEdge, count_boxes, edge_texts
from .shapes import (
    DATA_SLANT,
    STATE_RADIUS,
    LABEL_LINE_H,
    SUBLABEL_LINE_H,
    SUBPROCESS_BAR,
    TABLE_KEY_FONT_SIZE,
    TABLE_ROW_FONT_SIZE,
    TABLE_ROW_H,
    TABLE_RULE_H,
    TABLE_SHAPES,
    shape_text,
    table_layout,
    terminal_radius,
)

EDGE_COLORS = {
    "realtime": "#2563EB",
    "batch": "#DC2626",
    "event": "#16A34A",
    "control": "#D97706",
    "default": "#5A6C86",
}

CANVAS_COLOR = "#FAFAF8"
TABLE_HEADER_COLOR = "#EEF1F5"

_FORBIDDEN_MARKERS = ("<image", "base64,", "<use ", "<use>")


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fitted_node_font_size(text: str, preferred_size: float, box: Box) -> float | None:
    """Return a readable fitted size, or None when the label cannot fit safely."""
    available = box.w - NODE_TEXT_PADDING
    projected_minimum_width = text_width(text, MIN_NODE_TEXT_FONT_SIZE)
    if projected_minimum_width > box.w + NODE_TEXT_PADDING:
        return None
    unit_width = text_width(text, 1.0)
    if unit_width == 0:
        return preferred_size
    fitted_size = min(preferred_size, available / unit_width)
    return fitted_size if fitted_size >= MIN_NODE_TEXT_FONT_SIZE else None


def _label_overflow(
    node_id: str, field_name: str, text: str, preferred_size: float, box: Box
) -> Diagnostic:
    return Diagnostic(
        code="layout/label-overflow",
        severity=SEVERITY_ERROR,
        message=f"{field_name} cannot fit inside its node box: {text!r} on {node_id!r}",
        subject={"node": node_id, "field": field_name},
        evidence={
            "text": text,
            "estimated_width": round(text_width(text, preferred_size), 2),
            "available_width": box.w - NODE_TEXT_PADDING,
            "projected_minimum_width": round(
                text_width(text, MIN_NODE_TEXT_FONT_SIZE), 2
            ),
            "minimum_font_size": MIN_NODE_TEXT_FONT_SIZE,
            "maximum_projected_width": box.w + NODE_TEXT_PADDING,
        },
        supported_fixes=("shorten the text", "move the detail into `sublabel`"),
    )


def _icon_not_found(node: Node) -> Diagnostic:
    fixes = ["use the exact slug from that provider's reference service map"]
    if node.provider != "generic":
        fixes.insert(
            0, f"warm the icon cache: fetch_icons.py --provider {node.provider}"
        )
    fixes.append(
        "drop the node's `service` field to render the labeled placeholder deliberately"
    )
    return Diagnostic(
        code="icon/not-found",
        severity=SEVERITY_ERROR,
        message=(
            f"no icon for node {node.id!r} "
            f"(service={node.service!r}, provider={node.provider!r})"
        ),
        subject={"node": node.id},
        evidence={"service": node.service, "provider": node.provider},
        supported_fixes=tuple(fixes),
    )


def _source_attributes(source_ids: tuple[str, ...]) -> str:
    if not source_ids:
        return ">"
    joined = ",".join(sorted(source_ids))
    return f' data-source-ids="{_escape(joined)}"><title>{_escape(joined)}</title>'


def _source_badge(
    source_ids: tuple[str, ...], x: float, y: float, anchor: str = "middle"
) -> str:
    if not source_ids:
        return ""
    return (
        f'<text x="{x:g}" y="{y:g}" font-size="{SOURCE_BADGE_FONT_SIZE:g}" font-weight="700" '
        f'text-anchor="{anchor}" fill="#047857">{source_badge_text(source_ids)}</text>'
    )


def _node_svg(
    node: Node,
    box: Box,
    icon: IconRef | None,
    diagnostics: list[Diagnostic],
    source_badges: bool,
) -> str:
    source_ids = node.sources if source_badges else ()
    parts = [f'<g id="node-{_escape(node.id)}"{_source_attributes(source_ids)}']
    icon_position = icon_box(box)
    parts.append(
        f'<rect x="{icon_position.x:g}" y="{icon_position.y:g}" width="{ICON:g}" height="{ICON:g}" rx="{ICON_RADIUS}" fill="{node.color}"/>'
    )
    if icon is not None:
        parts.append(
            f'<svg x="{icon_position.x + ICON_INSET:g}" y="{icon_position.y + ICON_INSET:g}" width="{ICON - ICON_INSET * 2:g}" '
            f'height="{ICON - ICON_INSET * 2:g}" viewBox="{icon.view_box}" color="#FFFFFF">{icon.body}</svg>'
        )
    else:
        if node.service:
            diagnostics.append(_icon_not_found(node))
        center_x, center_y = (
            icon_position.x + ICON / 2,
            icon_position.y + ICON / 2,
        )
        initial = _escape(node.label[:1].upper() or "?")
        parts.append(
            f'<text x="{center_x:g}" y="{center_y + 6:g}" font-size="22" font-weight="700" text-anchor="middle" fill="#FFFFFF">{initial}</text>'
        )
    label_y = box.y + ICON + 18
    label_font_size = _fitted_node_font_size(node.label, NODE_LABEL_FONT_SIZE, box)
    if label_font_size is None:
        diagnostics.append(
            _label_overflow(node.id, "label", node.label, NODE_LABEL_FONT_SIZE, box)
        )
        label_font_size = MIN_NODE_TEXT_FONT_SIZE
    parts.append(
        f'<text x="{box.x + box.w / 2:g}" y="{label_y:g}" font-size="{label_font_size:g}" font-weight="600" '
        f'text-anchor="middle" fill="#1F2937">{_escape(node.label)}</text>'
    )
    if node.sublabel:
        sublabel_font_size = _fitted_node_font_size(
            node.sublabel, NODE_SUBLABEL_FONT_SIZE, box
        )
        if sublabel_font_size is None:
            diagnostics.append(
                _label_overflow(
                    node.id,
                    "sublabel",
                    node.sublabel,
                    NODE_SUBLABEL_FONT_SIZE,
                    box,
                )
            )
            sublabel_font_size = MIN_NODE_TEXT_FONT_SIZE
        parts.append(
            f'<text x="{box.x + box.w / 2:g}" y="{label_y + 15:g}" font-size="{sublabel_font_size:g}" '
            f'text-anchor="middle" fill="#6B7280">{_escape(node.sublabel)}</text>'
        )
    parts.append(_source_badge(source_ids, box.x + box.w / 2, box.y + box.h - 8))
    parts.append("</g>")
    return "".join(parts)


def _outline_svg(node: Node, box: Box) -> str:
    """Draw one shape's outline inside its box."""
    center_x, center_y = box.x + box.w / 2, box.y + box.h / 2
    paint = f'fill="#FFFFFF" stroke="{node.color}" stroke-width="1.5"'
    if node.shape in ("start", "end"):
        radius = box.w / 2
        dot = f'<circle cx="{center_x:g}" cy="{center_y:g}" fill="{node.color}" r="'
        if node.shape == "start":
            return f'{dot}{radius:g}"/>'
        ring = f'<circle cx="{center_x:g}" cy="{center_y:g}" r="{radius - 0.75:g}" {paint}/>'
        return f'{ring}{dot}{radius - 5:g}"/>'
    if node.shape in ("decision", "choice"):
        corners = f"M{center_x:g},{box.y:g} L{box.x2:g},{center_y:g} L{center_x:g},{box.y2:g} L{box.x:g},{center_y:g} z"
        return f'<path d="{corners}" {paint}/>'
    if node.shape == "data":
        corners = f"M{box.x + DATA_SLANT:g},{box.y:g} L{box.x2:g},{box.y:g} L{box.x2 - DATA_SLANT:g},{box.y2:g} L{box.x:g},{box.y2:g} z"
        return f'<path d="{corners}" {paint}/>'
    radius = {"terminal": terminal_radius(box), "state": STATE_RADIUS}.get(
        node.shape, 3
    )
    outline = f'<rect x="{box.x:g}" y="{box.y:g}" width="{box.w:g}" height="{box.h:g}" rx="{radius:g}" {paint}/>'
    if node.shape == "subprocess":
        for x in (box.x + SUBPROCESS_BAR, box.x2 - SUBPROCESS_BAR):
            outline += f'<path d="M{x:g},{box.y:g} V{box.y2:g}" {paint}/>'
    return outline


def _text_lines_svg(
    lines: list[str], x: float, y: float, line_height: float, attributes: str
) -> str:
    if not lines:
        return ""
    spans = "".join(
        f'<tspan x="{x:g}" y="{y + index * line_height:g}">{_escape(line)}</tspan>'
        for index, line in enumerate(lines)
    )
    return f'<text text-anchor="middle" {attributes}>{spans}</text>'


def _shape_svg(node: Node, box: Box, source_badges: bool) -> str:
    """Draw a flowchart or state node with its text centred inside the outline."""
    source_ids = node.sources if source_badges else ()
    parts = [
        f'<g id="node-{_escape(node.id)}"{_source_attributes(source_ids)}',
        _outline_svg(node, box),
    ]
    if node.shape not in MARKER_SHAPES:
        text = shape_text(node)
        x, top = box.x + box.w / 2, box.y + (box.h - text.height) / 2
        parts.append(
            _text_lines_svg(
                text.label,
                x,
                top + NODE_LABEL_FONT_SIZE,
                LABEL_LINE_H,
                f'font-size="{NODE_LABEL_FONT_SIZE:g}" font-weight="600" fill="#1F2937"',
            )
        )
        top += len(text.label) * LABEL_LINE_H
        parts.append(
            _text_lines_svg(
                text.sublabel,
                x,
                top + NODE_SUBLABEL_FONT_SIZE,
                SUBLABEL_LINE_H,
                f'font-size="{NODE_SUBLABEL_FONT_SIZE:g}" fill="#6B7280"',
            )
        )
        top += len(text.sublabel) * SUBLABEL_LINE_H
        parts.append(_source_badge(source_ids, x, top + SOURCE_BADGE_FONT_SIZE + 2))
    parts.append("</g>")
    return "".join(parts)


def _table_svg(node: Node, box: Box, source_badges: bool) -> str:
    """Draw an entity or class: a header above rows of aligned text."""
    source_ids = node.sources if source_badges else ()
    table = table_layout(node)
    center, rule_y = box.x + box.w / 2, box.y + table.header_height
    paint = f'stroke="{node.color}" stroke-width="1.5"'
    parts = [
        f'<g id="node-{_escape(node.id)}"{_source_attributes(source_ids)}',
        f'<rect x="{box.x:g}" y="{box.y:g}" width="{box.w:g}" height="{box.h:g}" fill="#FFFFFF" {paint}/>',
        f'<rect x="{box.x:g}" y="{box.y:g}" width="{box.w:g}" height="{table.header_height:g}" fill="{TABLE_HEADER_COLOR}" {paint}/>',
    ]
    y = box.y + table.header_padding
    if table.stereotype:
        parts.append(
            f'<text x="{center:g}" y="{y + 11:g}" font-size="{NODE_SUBLABEL_FONT_SIZE:g}" text-anchor="middle" fill="#6B7280">{table.stereotype}</text>'
        )
        y += SUBLABEL_LINE_H
    slant = ' font-style="italic"' if node.shape == "abstract" else ""
    parts.append(
        f'<text x="{center:g}" y="{y + 12:g}" font-size="{NODE_LABEL_FONT_SIZE:g}" font-weight="600"{slant} text-anchor="middle" fill="#1F2937">{_escape(node.label)}</text>'
    )
    y += LABEL_LINE_H
    if node.sublabel:
        parts.append(
            f'<text x="{center:g}" y="{y + 10:g}" font-size="{NODE_SUBLABEL_FONT_SIZE:g}" text-anchor="middle" fill="#6B7280">{_escape(node.sublabel)}</text>'
        )
        y += SUBLABEL_LINE_H
    parts.append(_source_badge(source_ids, center, y + 9))

    y = rule_y
    for index, group in enumerate(table.groups):
        if index:
            rule_y = y + TABLE_RULE_H / 2
            parts.append(
                f'<path d="M{box.x:g},{rule_y:g} H{box.x2:g}" stroke="{node.color}" stroke-width="1"/>'
            )
            y += TABLE_RULE_H
        for row in group:
            for column, (offset, text) in enumerate(
                zip(table.column_x, row, strict=True)
            ):
                if text:
                    parts.append(
                        f'<text x="{box.x + offset:g}" y="{y + 14:g}" {_column_style(node, column)}>{_escape(text)}</text>'
                    )
            y += TABLE_ROW_H
    parts.append("</g>")
    return "".join(parts)


def _column_style(node: Node, column: int) -> str:
    """Return the look of one entity column (keys, name, type) or class member."""
    if node.shape != "entity" or column == 1:
        return f'font-size="{TABLE_ROW_FONT_SIZE:g}" fill="#1F2937"'
    if column == 0:
        return (
            f'font-size="{TABLE_KEY_FONT_SIZE:g}" font-weight="700" fill="{node.color}"'
        )
    return f'font-size="{TABLE_ROW_FONT_SIZE:g}" fill="#6B7280"'


def _zone_svg(zone: Zone, box: Box) -> str:
    return (
        f'<g id="zone-{_escape(zone.id)}">'
        f'<rect x="{box.x:g}" y="{box.y:g}" width="{box.w:g}" height="{box.h:g}" rx="8" '
        f'fill="none" stroke="#8C4FFF" stroke-width="1.5" stroke-dasharray="6 4"/>'
        "</g>"
    )


def _zone_title_svg(zone: Zone, box: Box) -> str:
    """Paint a zone's title above lines, with a halo that keeps it readable."""
    return (
        f'<text id="zone-title-{_escape(zone.id)}" x="{box.x + 12:g}" y="{box.y + 18:g}" '
        f'font-size="{ZONE_TITLE_FONT_SIZE:g}" font-weight="600" fill="#8C4FFF" '
        f'stroke="{CANVAS_COLOR}" stroke-width="4" stroke-linejoin="round" '
        f'paint-order="stroke">{_escape(zone.label)}</text>'
    )


def _dash_attribute(edge_type: str) -> str:
    return ' stroke-dasharray="6 4"' if edge_type in DASHED_LINES else ""


def _marker_attributes(edge: Edge) -> str:
    glyphs = edge_glyphs(edge)
    if glyphs is None:
        return f'marker-end="url(#arrow-{edge.type})"'
    return " ".join(
        f'marker-{place}="url(#end-{name})"'
        for place, name in zip(("start", "end"), glyphs, strict=True)
        if name
    )


def _glyph_markers_svg(edges: list[Edge]) -> str:
    """Define each line ending in use, drawn from the line's end to the node."""
    used = {name for edge in edges for name in edge_glyphs(edge) or () if name}
    color = EDGE_COLORS["default"]
    parts = []
    for name in sorted(used):
        glyph = GLYPHS[name]
        fill = {"canvas": CANVAS_COLOR, "line": color}.get(glyph.fill, "none")
        parts.append(
            f'<marker id="end-{name}" viewBox="0 -9 {glyph.length:g} 18" refX="0" refY="0" markerWidth="{glyph.length:g}" markerHeight="18" '
            f'markerUnits="userSpaceOnUse" orient="auto-start-reverse" overflow="visible"><path d="{glyph.path}" fill="{fill}" stroke="{color}" stroke-width="1.5"/></marker>'
        )
    return "".join(parts)


def _edge_svg(routed: RoutedEdge, source_badges: bool) -> str:
    edge = routed.edge
    color = EDGE_COLORS.get(edge.type, EDGE_COLORS["default"])
    dash = _dash_attribute(edge.type)
    marker = _marker_attributes(edge)
    source_ids = edge.sources if source_badges else ()
    parts = [
        f'<g id="edge-{_escape(edge.src)}-{_escape(edge.dst)}"{_source_attributes(source_ids)}'
    ]
    parts.append(
        f'<path d="{routed.path_d}" fill="none" stroke="{color}" stroke-width="1.8"{dash} {marker}/>'
    )
    if edge.label:
        x, y = routed.label_pos
        parts.append(
            f'<text x="{x:g}" y="{y:g}" font-size="{EDGE_LABEL_FONT_SIZE:g}" fill="{color}">{_escape(edge.label)}</text>'
        )
    for count, box in count_boxes(routed):
        parts.append(
            f'<text x="{box.x:g}" y="{box.y2:g}" font-size="{EDGE_LABEL_FONT_SIZE:g}" fill="{color}">{_escape(count)}</text>'
        )
    x, y = routed.label_pos
    badge_y = y + SOURCE_BADGE_LINE_H if edge.label else y
    parts.append(_source_badge(source_ids, x, badge_y, "start"))
    parts.append("</g>")
    return "".join(parts)


def _legend_svg(edge_types: set[str], x: float, y: float) -> str:
    parts = ['<g id="legend">']
    for index, edge_type in enumerate(sorted(edge_types)):
        color = EDGE_COLORS.get(edge_type, EDGE_COLORS["default"])
        label_y = y + index * 18
        parts.append(
            f'<line x1="{x:g}" y1="{label_y:g}" x2="{x + 24:g}" y2="{label_y:g}" stroke="{color}" stroke-width="2"{_dash_attribute(edge_type)}/>'
        )
        parts.append(
            f'<text x="{x + 30:g}" y="{label_y + 4:g}" font-size="10" fill="#374151">{_escape(edge_type)}</text>'
        )
    parts.append("</g>")
    return "".join(parts)


def emit_svg(
    spec: Spec,
    node_boxes: dict[str, Box],
    zone_boxes: dict[str, Box],
    routed_edges: list[RoutedEdge],
    icons: dict[str, IconRef | None],
    diagnostics: list[Diagnostic],
    source_badges: bool = False,
) -> str:
    """Emit standalone editable SVG markup from computed layout and icons."""
    zone_by_id = {zone.id: zone for zone in spec.zones}
    all_extents = [
        *node_boxes.values(),
        *zone_boxes.values(),
        *(box for routed in routed_edges for _, box in edge_texts(routed)),
    ]
    right_edges = [box.x2 for box in all_extents]
    right_edges.append(MARGIN + text_width(spec.title, TITLE_FONT_SIZE))
    right_edges += [x for routed in routed_edges for x, _ in routed.points]
    bottom_edges = [box.y2 for box in all_extents]
    bottom_edges += [y for routed in routed_edges for _, y in routed.points]
    width = round(max(right_edges) + MARGIN)
    height = round(max(bottom_edges) + MARGIN)

    edge_types = {edge.type for edge in spec.edges}
    show_legend = len(edge_types) > 1 and spec.type not in RELATION_TYPES
    legend_height = 12 + len(edge_types) * 18 if show_legend else 0
    height += legend_height

    svg_open = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" '
        f'viewBox="0 0 {width:g} {height:g}" font-family="Segoe UI, system-ui, sans-serif">'
    )
    parts = [
        svg_open,
        f'<rect width="{width:g}" height="{height:g}" fill="{CANVAS_COLOR}"/>',
        "<defs>",
    ]
    for edge_type, color in EDGE_COLORS.items():
        parts.append(
            f'<marker id="arrow-{edge_type}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" '
            f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>'
        )
    parts.append(_glyph_markers_svg(spec.edges))
    parts.append("</defs>")

    if spec.title:
        parts.append(
            f'<text x="{MARGIN:g}" y="{MARGIN + 14:g}" font-size="{TITLE_FONT_SIZE:g}" font-weight="700" fill="#1F2937">{_escape(spec.title)}</text>'
        )

    for zone_id in sorted(
        zone_boxes, key=lambda value: len(zone_ancestors(spec, value))
    ):
        parts.append(_zone_svg(zone_by_id[zone_id], zone_boxes[zone_id]))
    for routed in routed_edges:
        parts.append(_edge_svg(routed, source_badges))
    for zone_id, zone_box in zone_boxes.items():
        parts.append(_zone_title_svg(zone_by_id[zone_id], zone_box))
    for node in spec.nodes:
        if node.shape in TABLE_SHAPES:
            parts.append(_table_svg(node, node_boxes[node.id], source_badges))
            continue
        if node.shape != ICON_SHAPE:
            parts.append(_shape_svg(node, node_boxes[node.id], source_badges))
            continue
        parts.append(
            _node_svg(
                node,
                node_boxes[node.id],
                icons.get(node.id),
                diagnostics,
                source_badges,
            )
        )
    if show_legend:
        parts.append(_legend_svg(edge_types, MARGIN, height - legend_height + 6))

    parts.append("</svg>")
    return "".join(parts)


def check_editability(svg_text: str) -> list[Diagnostic]:
    """Reject raster, clone, and remote-reference output markup."""
    findings: list[Diagnostic] = []
    for marker in _FORBIDDEN_MARKERS:
        if marker in svg_text:
            findings.append(
                Diagnostic(
                    code="editability/forbidden-markup",
                    severity=SEVERITY_ERROR,
                    message=f"editability violation: found {marker!r}",
                    evidence={"marker": marker},
                    supported_fixes=(
                        "file this as a renderer bug: the spec cannot introduce this markup",
                    ),
                )
            )
    for marker in ('href="http', 'xlink:href="http'):
        if marker in svg_text:
            findings.append(
                Diagnostic(
                    code="editability/external-reference",
                    severity=SEVERITY_ERROR,
                    message=f"editability violation: external reference ({marker!r})",
                    evidence={"marker": marker},
                    supported_fixes=(
                        "file this as a renderer bug: the output must stay self-contained",
                    ),
                )
            )
    return findings
