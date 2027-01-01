"""Editable SVG emission and output editability validation."""

from __future__ import annotations

from collections.abc import Sequence
from html import escape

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
from .model import (
    ICON_SHAPE,
    MARKER_SHAPES,
    RELATION_TYPES,
    SEQUENCE,
    Edge,
    Node,
    Spec,
    Zone,
)
from .routing import (
    EDGE_LABEL_LINE_H,
    RoutedEdge,
    count_boxes,
    edge_label_box,
    edge_texts,
)
from .sequence import FRAME_TAB_H, FRAME_TAB_W, Frame, SequenceParts
from .shapes import (
    ACTOR_FIGURE_H,
    ACTOR_TEXT_GAP,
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
from .theme import Paint, Theme

# The ring around a highlighted icon, and the tile it leaves room for.
RING_W = 3.0
TILE_INSET = 5.0

_FORBIDDEN_MARKERS = ("<image", "base64,", "<use ", "<use>")


def _escape(text: str) -> str:
    return escape(text, quote=True).replace("&#x27;", "'")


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
    source_ids: tuple[str, ...],
    x: float,
    y: float,
    theme: Theme,
    anchor: str = "middle",
) -> str:
    if not source_ids:
        return ""
    return (
        f'<text x="{x:g}" y="{y:g}" font-size="{SOURCE_BADGE_FONT_SIZE:g}" font-weight="700" '
        f'text-anchor="{anchor}" fill="{theme.badge}">{source_badge_text(source_ids)}</text>'
    )


def icon_tile_svg(node: Node, x: float, y: float, theme: Theme) -> str:
    """Draw the coloured tile behind an icon; a highlight rings it in its own space."""
    if not node.highlight:
        return f'<rect x="{x:g}" y="{y:g}" width="{ICON:g}" height="{ICON:g}" rx="{ICON_RADIUS}" fill="{node.color}"/>'
    ring, inner = ICON - RING_W, ICON - 2 * TILE_INSET
    return (
        f'<rect x="{x + RING_W / 2:g}" y="{y + RING_W / 2:g}" width="{ring:g}" height="{ring:g}" rx="{ICON_RADIUS}" '
        f'fill="{theme.canvas}" stroke="{theme.accent}" stroke-width="{RING_W:g}"/>'
        f'<rect x="{x + TILE_INSET:g}" y="{y + TILE_INSET:g}" width="{inner:g}" height="{inner:g}" rx="{ICON_RADIUS - 4}" fill="{node.color}"/>'
    )


def _node_svg(
    node: Node,
    box: Box,
    icon: IconRef | None,
    diagnostics: list[Diagnostic],
    source_badges: bool,
    theme: Theme,
) -> str:
    source_ids = node.sources if source_badges else ()
    parts = [f'<g id="node-{_escape(node.id)}"{_source_attributes(source_ids)}']
    icon_position = icon_box(box)
    parts.append(icon_tile_svg(node, icon_position.x, icon_position.y, theme))
    if icon is not None:
        parts.append(
            f'<svg x="{icon_position.x + ICON_INSET:g}" y="{icon_position.y + ICON_INSET:g}" width="{ICON - ICON_INSET * 2:g}" '
            f'height="{ICON - ICON_INSET * 2:g}" viewBox="{icon.view_box}" color="{theme.icon}">{icon.body}</svg>'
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
            f'<text x="{center_x:g}" y="{center_y + 6:g}" font-size="22" font-weight="700" text-anchor="middle" fill="{theme.icon}">{initial}</text>'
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
        f'text-anchor="middle" fill="{theme.text}">{_escape(node.label)}</text>'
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
            f'text-anchor="middle" fill="{theme.muted}">{_escape(node.sublabel)}</text>'
        )
    parts.append(_source_badge(source_ids, box.x + box.w / 2, box.y + box.h - 8, theme))
    parts.append("</g>")
    return "".join(parts)


def _outline_svg(node: Node, box: Box, color: Paint) -> str:
    """Draw one shape's outline inside its box."""
    center_x, center_y = box.x + box.w / 2, box.y + box.h / 2
    paint = (
        f'fill="{color.fill}" stroke="{color.stroke}" stroke-width="{color.width:g}"'
    )
    if node.shape in ("start", "end"):
        radius = box.w / 2
        dot = f'<circle cx="{center_x:g}" cy="{center_y:g}" fill="{color.stroke}" r="'
        if node.shape == "start":
            return f'{dot}{radius:g}"/>'
        ring = f'<circle cx="{center_x:g}" cy="{center_y:g}" r="{radius - color.width / 2:g}" {paint}/>'
        return f'{ring}{dot}{radius - 5:g}"/>'
    if node.shape == "actor":
        return (
            f'<circle cx="{center_x:g}" cy="{box.y + 7:g}" r="6" {paint}/>'
            f'<path d="M{center_x:g},{box.y + 13:g} v11 m-11,-7 h22 m-11,7 l-9,11 m9,-11 l9,11" {paint} stroke-linecap="round"/>'
        )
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
    lines: Sequence[str],
    x: float,
    y: float,
    line_height: float,
    attributes: str,
    anchor: str = "middle",
) -> str:
    if not lines:
        return ""
    spans = "".join(
        f'<tspan x="{x:g}" y="{y + index * line_height:g}">{_escape(line)}</tspan>'
        for index, line in enumerate(lines)
    )
    return f'<text text-anchor="{anchor}" {attributes}>{spans}</text>'


def _shape_svg(
    node: Node, box: Box, source_badges: bool, theme: Theme, behind: str = ""
) -> str:
    """Draw a node with its text inside the outline, or below an actor's figure."""
    source_ids = node.sources if source_badges else ()
    parts = [
        f'<g id="node-{_escape(node.id)}"{_source_attributes(source_ids)}',
        behind,
        _outline_svg(node, box, theme.paint(node.color, node.highlight)),
    ]
    if node.shape not in MARKER_SHAPES:
        text = shape_text(node)
        x, top = box.x + box.w / 2, box.y + (box.h - text.height) / 2
        if node.shape == "actor":
            top = box.y + ACTOR_FIGURE_H + ACTOR_TEXT_GAP
        parts.append(
            _text_lines_svg(
                text.label,
                x,
                top + NODE_LABEL_FONT_SIZE,
                LABEL_LINE_H,
                f'font-size="{NODE_LABEL_FONT_SIZE:g}" font-weight="600" fill="{theme.text}"',
            )
        )
        top += len(text.label) * LABEL_LINE_H
        parts.append(
            _text_lines_svg(
                text.sublabel,
                x,
                top + NODE_SUBLABEL_FONT_SIZE,
                SUBLABEL_LINE_H,
                f'font-size="{NODE_SUBLABEL_FONT_SIZE:g}" fill="{theme.muted}"',
            )
        )
        top += len(text.sublabel) * SUBLABEL_LINE_H
        parts.append(
            _source_badge(source_ids, x, top + SOURCE_BADGE_FONT_SIZE + 2, theme)
        )
    parts.append("</g>")
    return "".join(parts)


def _table_svg(node: Node, box: Box, source_badges: bool, theme: Theme) -> str:
    """Draw an entity or class: a header above rows of aligned text."""
    source_ids = node.sources if source_badges else ()
    table = table_layout(node)
    center, rule_y = box.x + box.w / 2, box.y + table.header_height
    paint = theme.paint(node.color, node.highlight)
    outline = f'stroke="{paint.stroke}" stroke-width="{paint.width:g}"'
    parts = [
        f'<g id="node-{_escape(node.id)}"{_source_attributes(source_ids)}',
        f'<rect x="{box.x:g}" y="{box.y:g}" width="{box.w:g}" height="{box.h:g}" fill="{theme.surface}" {outline}/>',
        f'<rect x="{box.x:g}" y="{box.y:g}" width="{box.w:g}" height="{table.header_height:g}" fill="{paint.header}" {outline}/>',
    ]
    y = box.y + table.header_padding
    if table.stereotype:
        parts.append(
            f'<text x="{center:g}" y="{y + 11:g}" font-size="{NODE_SUBLABEL_FONT_SIZE:g}" text-anchor="middle" fill="{theme.muted}">{table.stereotype}</text>'
        )
        y += SUBLABEL_LINE_H
    slant = ' font-style="italic"' if node.shape == "abstract" else ""
    parts.append(
        f'<text x="{center:g}" y="{y + 12:g}" font-size="{NODE_LABEL_FONT_SIZE:g}" font-weight="600"{slant} text-anchor="middle" fill="{theme.text}">{_escape(node.label)}</text>'
    )
    y += LABEL_LINE_H
    if node.sublabel:
        parts.append(
            f'<text x="{center:g}" y="{y + 10:g}" font-size="{NODE_SUBLABEL_FONT_SIZE:g}" text-anchor="middle" fill="{theme.muted}">{_escape(node.sublabel)}</text>'
        )
        y += SUBLABEL_LINE_H
    parts.append(_source_badge(source_ids, center, y + 9, theme))

    y = rule_y
    for index, group in enumerate(table.groups):
        if index:
            rule_y = y + TABLE_RULE_H / 2
            parts.append(
                f'<path d="M{box.x:g},{rule_y:g} H{box.x2:g}" stroke="{paint.stroke}" stroke-width="1"/>'
            )
            y += TABLE_RULE_H
        for row in group:
            for column, (offset, text) in enumerate(
                zip(table.column_x, row, strict=True)
            ):
                if text:
                    parts.append(
                        f'<text x="{box.x + offset:g}" y="{y + 14:g}" {_column_style(node, column, theme)}>{_escape(text)}</text>'
                    )
            y += TABLE_ROW_H
    parts.append("</g>")
    return "".join(parts)


def _column_style(node: Node, column: int, theme: Theme) -> str:
    """Return the look of one entity column (keys, name, type) or class member."""
    if node.shape != "entity" or column == 1:
        return f'font-size="{TABLE_ROW_FONT_SIZE:g}" fill="{theme.text}"'
    if column == 0:
        return f'font-size="{TABLE_KEY_FONT_SIZE:g}" font-weight="700" fill="{theme.paint(node.color, node.highlight).stroke}"'
    return f'font-size="{TABLE_ROW_FONT_SIZE:g}" fill="{theme.muted}"'


def _lifeline_svg(node: Node, parts: SequenceParts, theme: Theme) -> str:
    """Draw a participant's lifeline and the bars that show when it is active."""
    line = parts.lifelines[node.id]
    color = theme.paint(node.color, node.highlight).stroke
    drawn = f'<path d="M{line.x:g},{line.y:g} V{line.y2:g}" stroke="{color}" stroke-width="1" stroke-dasharray="5 4"/>'
    for node_id, bar in parts.bars:
        if node_id == node.id:
            drawn += f'<rect x="{bar.x:g}" y="{bar.y:g}" width="{bar.w:g}" height="{bar.h:g}" fill="{theme.surface}" stroke="{color}" stroke-width="1.5"/>'
    return drawn


def _frame_svg(frame: Frame, number: int, theme: Theme) -> str:
    """Draw a block's border, its kind in the corner, and each section's condition."""
    box = frame.box
    corner = (
        f"M{box.x:g},{box.y:g} h{FRAME_TAB_W:g} v{FRAME_TAB_H - 6:g} l-6,6 H{box.x:g} z"
    )
    parts = [
        f'<g id="block-{number}">',
        f'<rect x="{box.x:g}" y="{box.y:g}" width="{box.w:g}" height="{box.h:g}" fill="none" stroke="{theme.muted}"/>',
        f'<path d="{corner}" fill="{theme.header}" stroke="{theme.muted}"/>',
        f'<text x="{box.x + FRAME_TAB_W / 2 - 2:g}" y="{box.y + 13:g}" font-size="{EDGE_LABEL_FONT_SIZE:g}" font-weight="700" text-anchor="middle" fill="{theme.text}">{frame.kind}</text>',
    ]
    for section in frame.sections:
        if section.divider is not None:
            parts.append(
                f'<path d="M{box.x:g},{section.divider:g} H{box.x2:g}" stroke="{theme.muted}" stroke-dasharray="6 4"/>'
            )
        if section.lines != ("",):
            parts.append(
                _text_lines_svg(
                    section.lines,
                    section.text.x,
                    section.text.y + EDGE_LABEL_FONT_SIZE,
                    EDGE_LABEL_LINE_H,
                    f'font-size="{EDGE_LABEL_FONT_SIZE:g}" fill="{theme.detail}"',
                    "start",
                )
            )
    parts.append("</g>")
    return "".join(parts)


def _zone_svg(zone: Zone, box: Box, theme: Theme) -> str:
    return (
        f'<g id="zone-{_escape(zone.id)}">'
        f'<rect x="{box.x:g}" y="{box.y:g}" width="{box.w:g}" height="{box.h:g}" rx="8" '
        f'fill="none" stroke="{theme.zone}" stroke-width="1.5" stroke-dasharray="6 4"/>'
        "</g>"
    )


def _zone_title_svg(zone: Zone, box: Box, theme: Theme) -> str:
    """Paint a zone's title above lines, with a halo that keeps it readable."""
    return (
        f'<text id="zone-title-{_escape(zone.id)}" x="{box.x + 12:g}" y="{box.y + 18:g}" '
        f'font-size="{ZONE_TITLE_FONT_SIZE:g}" font-weight="600" fill="{theme.zone}" '
        f'stroke="{theme.canvas}" stroke-width="4" stroke-linejoin="round" '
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


def _glyph_markers_svg(edges: list[Edge], theme: Theme) -> str:
    """Define each line ending in use, drawn from the line's end to the node."""
    used = {name for edge in edges for name in edge_glyphs(edge) or () if name}
    color = theme.line("default")
    parts = []
    for name in sorted(used):
        glyph = GLYPHS[name]
        fill = {"canvas": theme.canvas, "line": color}.get(glyph.fill, "none")
        parts.append(
            f'<marker id="end-{name}" viewBox="0 -9 {glyph.length:g} 18" refX="0" refY="0" markerWidth="{glyph.length:g}" markerHeight="18" '
            f'markerUnits="userSpaceOnUse" orient="auto-start-reverse" overflow="visible"><path d="{glyph.path}" fill="{fill}" stroke="{color}" stroke-width="1.5"/></marker>'
        )
    return "".join(parts)


def _edge_svg(
    routed: RoutedEdge, source_badges: bool, group_id: str, theme: Theme
) -> str:
    edge = routed.edge
    color = theme.line(edge.type)
    dash = _dash_attribute(edge.type)
    marker = _marker_attributes(edge)
    source_ids = edge.sources if source_badges else ()
    parts = [f'<g id="{_escape(group_id)}"{_source_attributes(source_ids)}']
    parts.append(
        f'<path d="{routed.path_d}" fill="none" stroke="{color}" stroke-width="1.8"{dash} {marker}/>'
    )
    if routed.label_lines:
        x, y = routed.label_pos
        label = edge_label_box(routed)
        parts.append(
            _text_lines_svg(
                routed.label_lines,
                label.x + label.w / 2 if routed.label_centred else x,
                y,
                EDGE_LABEL_LINE_H,
                f'font-size="{EDGE_LABEL_FONT_SIZE:g}" fill="{color}"',
                "middle" if routed.label_centred else "start",
            )
        )
    elif edge.label:
        x, y = routed.label_pos
        parts.append(
            f'<text x="{x:g}" y="{y:g}" font-size="{EDGE_LABEL_FONT_SIZE:g}" fill="{color}">{_escape(edge.label)}</text>'
        )
    for count, box in count_boxes(routed):
        parts.append(
            f'<text x="{box.x:g}" y="{box.y2:g}" font-size="{EDGE_LABEL_FONT_SIZE:g}" fill="{color}">{_escape(count)}</text>'
        )
    x, y = routed.label_pos
    if edge.label:
        y = edge_label_box(routed).y2 + SOURCE_BADGE_LINE_H
    parts.append(_source_badge(source_ids, x, y, theme, "start"))
    parts.append("</g>")
    return "".join(parts)


def _legend_svg(edge_types: set[str], x: float, y: float, theme: Theme) -> str:
    parts = ['<g id="legend">']
    for index, edge_type in enumerate(sorted(edge_types)):
        color = theme.line(edge_type)
        label_y = y + index * 18
        parts.append(
            f'<line x1="{x:g}" y1="{label_y:g}" x2="{x + 24:g}" y2="{label_y:g}" stroke="{color}" stroke-width="2"{_dash_attribute(edge_type)}/>'
        )
        parts.append(
            f'<text x="{x + 30:g}" y="{label_y + 4:g}" font-size="10" fill="{theme.detail}">{_escape(edge_type)}</text>'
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
    sequence: SequenceParts | None = None,
) -> str:
    """Emit standalone editable SVG markup from computed layout and icons."""
    theme = spec.theme
    zone_by_id = {zone.id: zone for zone in spec.zones}
    all_extents = [
        *node_boxes.values(),
        *zone_boxes.values(),
        *(box for routed in routed_edges for _, box in edge_texts(routed)),
    ]
    if sequence is not None:
        all_extents += sequence.lifelines.values()
        all_extents += (bar for _, bar in sequence.bars)
        all_extents += (frame.box for frame in sequence.frames)
    right_edges = [box.x2 for box in all_extents]
    right_edges.append(MARGIN + text_width(spec.title, TITLE_FONT_SIZE))
    right_edges += [x for routed in routed_edges for x, _ in routed.points]
    bottom_edges = [box.y2 for box in all_extents]
    bottom_edges += [y for routed in routed_edges for _, y in routed.points]
    width = round(max(right_edges) + MARGIN)
    height = round(max(bottom_edges) + MARGIN)

    edge_types = {edge.type for edge in spec.edges}
    show_legend = len(edge_types) > 1 and spec.type not in (
        *RELATION_TYPES,
        SEQUENCE,
    )
    legend_height = 12 + len(edge_types) * 18 if show_legend else 0
    height += legend_height

    svg_open = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" '
        f'viewBox="0 0 {width:g} {height:g}" font-family="Segoe UI, system-ui, sans-serif">'
    )
    parts = [
        svg_open,
        f'<rect width="{width:g}" height="{height:g}" fill="{theme.canvas}"/>',
        "<defs>",
    ]
    for edge_type, color in theme.lines.items():
        parts.append(
            f'<marker id="arrow-{edge_type}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" '
            f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>'
        )
    parts.append(_glyph_markers_svg(spec.edges, theme))
    parts.append("</defs>")

    if spec.title:
        parts.append(
            f'<text x="{MARGIN:g}" y="{MARGIN + 14:g}" font-size="{TITLE_FONT_SIZE:g}" font-weight="700" fill="{theme.text}">{_escape(spec.title)}</text>'
        )

    for zone_id in sorted(
        zone_boxes, key=lambda value: len(zone_ancestors(spec, value))
    ):
        parts.append(_zone_svg(zone_by_id[zone_id], zone_boxes[zone_id], theme))
    if sequence is not None:
        for number, frame in enumerate(sequence.frames, start=1):
            parts.append(_frame_svg(frame, number, theme))
        for node in spec.nodes:
            lifeline = _lifeline_svg(node, sequence, theme)
            box = node_boxes[node.id]
            parts.append(_shape_svg(node, box, source_badges, theme, lifeline))
    for number, routed in enumerate(routed_edges, start=1):
        edge = routed.edge
        # Two participants often exchange several messages, so those are numbered.
        group_id = f"message-{number}" if sequence else f"edge-{edge.src}-{edge.dst}"
        parts.append(_edge_svg(routed, source_badges, group_id, theme))
    for zone_id, zone_box in zone_boxes.items():
        parts.append(_zone_title_svg(zone_by_id[zone_id], zone_box, theme))
    for node in spec.nodes if sequence is None else ():
        if node.shape in TABLE_SHAPES:
            parts.append(_table_svg(node, node_boxes[node.id], source_badges, theme))
            continue
        if node.shape != ICON_SHAPE:
            parts.append(_shape_svg(node, node_boxes[node.id], source_badges, theme))
            continue
        parts.append(
            _node_svg(
                node,
                node_boxes[node.id],
                icons.get(node.id),
                diagnostics,
                source_badges,
                theme,
            )
        )
    if show_legend:
        parts.append(_legend_svg(edge_types, MARGIN, height - legend_height + 6, theme))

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
