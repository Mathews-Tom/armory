"""Deterministic, self-contained mxGraph projection of a rendered diagram."""

from __future__ import annotations

from collections.abc import Sequence
from html import escape
from itertools import pairwise
from math import dist, inf
from urllib.parse import quote
import xml.etree.ElementTree as ElementTree

from .connectors import DASHED_LINES, GLYPHS, drawn_counts, edge_glyphs, end_lengths
from .layout import (
    EDGE_LABEL_FONT_SIZE,
    ICON,
    ICON_INSET,
    ICON_RADIUS,
    NODE_SUBLABEL_FONT_SIZE,
    SOURCE_BADGE_FONT_SIZE,
    SOURCE_BADGE_LINE_H,
    ZONE_LABEL_H,
    Box,
    icon_box,
    source_badge_text,
    text_width,
    zone_ancestors,
)
from .model import ICON_SHAPE, MARKER_SHAPES, Edge, Node, Spec, Zone
from .pipeline import RenderResult, without_sources
from .routing import (
    EDGE_LABEL_LINE_H,
    Point,
    RoutedEdge,
    count_boxes,
    edge_label_box,
    edge_text_box,
)
from .sequence import FRAME_TAB_H, FRAME_TAB_W, Frame
from .shapes import (
    ACTOR_FIGURE_H,
    ACTOR_FIGURE_W,
    DATA_SLANT,
    STATE_RADIUS,
    SUBPROCESS_BAR,
    TABLE_PADDING,
    TABLE_ROW_FONT_SIZE,
    TABLE_ROW_H,
    TABLE_RULE_H,
    TABLE_SHAPES,
    shape_text,
    table_layout,
    terminal_radius,
)
from .svg import RING_W, TILE_INSET, icon_tile_svg
from .theme import LIGHT, Theme

_MXFILE_ID = "architecture-diagram"
_ROOT_ID = "0"
_DEFAULT_PARENT_ID = "1"


def _number(value: float) -> str:
    """Serialize one computed coordinate without representation drift."""
    return f"{value:g}"


def _html_text(text: str) -> str:
    """Escape authored text, because every cell's value is read as HTML."""
    return escape(text, quote=False)


def _cell_id(kind: str, authored_id: str) -> str:
    """Keep every cell addressable through its authored identity."""
    return f"{kind}-{authored_id}"


def _cell(
    cell_id: str,
    value: str,
    style: str,
    parent: str,
    *,
    vertex: bool = False,
    edge: bool = False,
    source: str | None = None,
    target: str | None = None,
) -> ElementTree.Element:
    attributes = {"id": cell_id, "value": value, "style": style, "parent": parent}
    if vertex:
        attributes["vertex"] = "1"
    if edge:
        attributes["edge"] = "1"
    if source is not None:
        attributes["source"] = source
    if target is not None:
        attributes["target"] = target
    return ElementTree.Element("mxCell", attributes)


def _geometry(
    cell: ElementTree.Element,
    box: Box,
    *,
    relative: bool = False,
) -> None:
    attributes = {
        "x": _number(box.x),
        "y": _number(box.y),
        "width": _number(box.w),
        "height": _number(box.h),
        "as": "geometry",
    }
    if relative:
        attributes["relative"] = "1"
    ElementTree.SubElement(cell, "mxGeometry", attributes)


def _relative_box(box: Box, parent: Box | None) -> Box:
    """Translate absolute engine geometry into an mxGraph parent coordinate space."""
    if parent is None:
        return box
    return Box(box.x - parent.x, box.y - parent.y, box.w, box.h)


def _inset(box: Box, by: float) -> Box:
    return Box(box.x + by, box.y + by, box.w - 2 * by, box.h - 2 * by)


def _inline_icon_uri(node: Node, view_box: str, body: str, theme: Theme) -> str:
    """Embed a resolved icon on its colored tile, without any remote reference."""
    inner = ICON - 2 * ICON_INSET
    tile = (
        icon_tile_svg(node, 0, 0, theme)
        if node.highlight
        else f'<rect width="{ICON}" height="{ICON}" rx="{ICON_RADIUS}" fill="{node.color}"/>'
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ICON} {ICON}">'
        f"{tile}"
        f'<svg x="{ICON_INSET}" y="{ICON_INSET}" width="{inner}" height="{inner}" '
        f'viewBox="{view_box}" color="{theme.icon}">{body}</svg></svg>'
    )
    return f"data:image/svg+xml,{quote(svg, safe='')}"


def _zone_style(zone: Zone, theme: Theme) -> str:
    fill, stroke = theme.zone_kinds[zone.kind]
    return (
        f"swimlane;startSize={ZONE_LABEL_H};align=left;spacingLeft=8;collapsible=0;"
        "rounded=1;absoluteArcSize=1;arcSize=16;html=1;"
        f"fillColor={fill};strokeColor={stroke};fontColor={stroke};"
    )


def _icon_style(node: Node, icon_uri: str | None, theme: Theme) -> str:
    if icon_uri is None:
        return (
            f"rounded=1;absoluteArcSize=1;arcSize={2 * ICON_RADIUS};html=1;"
            f"fillColor={node.color};strokeColor=none;"
            f"fontColor={theme.icon};fontSize=22;fontStyle=1;"
        )
    return f"shape=image;imageAspect=0;html=1;image={icon_uri};"


def _text_style(color: str, *, bold: bool = False) -> str:
    weight = "fontStyle=1;" if bold else ""
    return f"text;html=1;align=center;verticalAlign=middle;{weight}fontColor={color};"


def _shape_style(node: Node, box: Box, theme: Theme) -> str:
    """Return the native draw.io shape, so it stays editable as that shape."""
    # draw.io reads an absolute arcSize as the corner diameter.
    rounded = "rounded=1;absoluteArcSize=1;arcSize="
    outline = {
        "process": "rounded=0;",
        "state": f"{rounded}{2 * STATE_RADIUS};",
        "terminal": f"{rounded}{_number(2 * terminal_radius(box))};",
        "decision": "rhombus;",
        "choice": "rhombus;",
        "data": f"shape=parallelogram;perimeter=parallelogramPerimeter;size={DATA_SLANT};fixedSize=1;",
        "subprocess": f"shape=process;size={SUBPROCESS_BAR};fixedSize=1;backgroundOutline=1;",
        "start": "ellipse;aspect=fixed;",
        "end": "shape=endState;perimeter=ellipsePerimeter;aspect=fixed;",
    }[node.shape]
    paint = theme.paint(node.color, node.highlight)
    fill = paint.stroke if node.shape in ("start", "end") else paint.fill
    return (
        f"{outline}whiteSpace=wrap;html=1;fillColor={fill};"
        f"strokeColor={paint.stroke};{_width_style(node, theme)}fontColor={theme.text};"
    )


def _width_style(node: Node, theme: Theme) -> str:
    """Thicken a highlighted outline; others keep draw.io's own width."""
    if not node.highlight:
        return ""
    return f"strokeWidth={theme.paint(node.color, True).width:g};"


def _small_text(text: str, theme: Theme) -> str:
    return (
        f'<font color="{theme.muted}" style="font-size: {NODE_SUBLABEL_FONT_SIZE:g}px">'
        f"{_html_text(text)}</font>"
    )


def _badge_text(source_ids: tuple[str, ...], theme: Theme) -> str:
    return (
        f'<font color="{theme.badge}" style="font-size: {SOURCE_BADGE_FONT_SIZE:g}px">'
        f"<b>{source_badge_text(source_ids)}</b></font>"
    )


def _shape_value(node: Node, theme: Theme, *, source_badges: bool) -> str:
    if node.shape in MARKER_SHAPES:
        return ""
    # The computed line breaks keep text inside slanted and round outlines.
    text = shape_text(node)
    lines = [f"<b>{_html_text(line)}</b>" for line in text.label]
    lines += [_small_text(line, theme) for line in text.sublabel]
    if source_badges and node.sources:
        lines.append(_badge_text(node.sources, theme))
    return "<br>".join(lines)


def _append_table(
    root: ElementTree.Element,
    node: Node,
    box: Box,
    parent_id: str,
    parent: Box | None,
    badge: bool,
    theme: Theme,
) -> None:
    """Add an entity or class as draw.io's own list container with a cell per row."""
    table = table_layout(node)
    paint = theme.paint(node.color, node.highlight)
    node_id = _cell_id("node", node.id)
    name = f"<b>{_html_text(node.label)}</b>"
    lines = [f"<i>{name}</i>" if node.shape == "abstract" else name]
    if table.stereotype:
        lines.insert(0, _small_text(table.stereotype, theme))
    if node.sublabel:
        lines.append(_small_text(node.sublabel, theme))
    if badge and node.sources:
        lines.append(_badge_text(node.sources, theme))
    container = _cell(
        node_id,
        "<br>".join(lines),
        "swimlane;html=1;fontStyle=0;childLayout=stackLayout;horizontal=1;"
        "horizontalStack=0;resizeParent=1;resizeParentMax=0;collapsible=0;"
        f"marginBottom=0;startSize={table.header_height};fillColor={paint.header};"
        f"swimlaneFillColor={theme.surface};strokeColor={paint.stroke};"
        f"{_width_style(node, theme)}fontColor={theme.text};",
        parent_id,
        vertex=True,
    )
    _geometry(container, _relative_box(box, parent))
    root.append(container)

    y, row_index = float(table.header_height), 0
    for group_index, group in enumerate(table.groups):
        if group_index:
            rule = _cell(
                f"{_cell_id('rule', node.id)}-{group_index}",
                "",
                f"line;strokeWidth=1;fillColor=none;html=1;strokeColor={paint.stroke};",
                node_id,
                vertex=True,
            )
            _geometry(rule, Box(0, y, box.w, TABLE_RULE_H))
            root.append(rule)
            y += TABLE_RULE_H
        for row in group:
            row_cell = _cell(
                f"{_cell_id('row', node.id)}-{row_index}",
                _row_value(node, row, theme),
                f"text;html=1;align=left;verticalAlign=middle;spacingLeft={TABLE_PADDING - 2};"
                f"fontSize={TABLE_ROW_FONT_SIZE:g};fontColor={theme.text};strokeColor=none;"
                "fillColor=none;",
                node_id,
                vertex=True,
            )
            _geometry(row_cell, Box(0, y, box.w, TABLE_ROW_H))
            root.append(row_cell)
            y += TABLE_ROW_H
            row_index += 1


def _row_value(node: Node, row: tuple[str, ...], theme: Theme) -> str:
    if node.shape != "entity":
        return _html_text(row[0])
    keys, name, column_type = (_html_text(cell) for cell in row)
    parts = [f"<b>{keys}</b>"] if keys else []
    parts.append(name)
    if column_type:
        parts.append(f'<font color="{theme.muted}">{column_type}</font>')
    return "&nbsp;&nbsp;".join(parts)


def _cell_boxes(spec: Spec, result: RenderResult) -> dict[str, Box]:
    """Return the box of each node's cell; a participant's includes its lifeline."""
    if result.sequence is None:
        return result.node_boxes
    cells = {}
    for node in spec.nodes:
        head, line = result.node_boxes[node.id], result.sequence.lifelines[node.id]
        width = ACTOR_FIGURE_W if node.shape == "actor" else head.w
        cells[node.id] = Box(line.x - width / 2, head.y, width, line.y2 - head.y)
    return cells


def _append_participant(
    root: ElementTree.Element,
    node: Node,
    result: RenderResult,
    cell_box: Box,
    parent_id: str,
    parent: Box | None,
    badge: bool,
    theme: Theme,
) -> None:
    """Add a participant as draw.io's own lifeline, with its activation bars."""
    assert result.sequence is not None
    node_id = _cell_id("node", node.id)
    head = result.node_boxes[node.id]
    actor = node.shape == "actor"
    text = _shape_value(node, theme, source_badges=badge)
    paint = theme.paint(node.color, node.highlight)
    figure = "participant=umlActor;" if actor else ""
    lifeline = _cell(
        node_id,
        "" if actor else text,
        f"shape=umlLifeline;perimeter=lifelinePerimeter;{figure}"
        f"size={_number(ACTOR_FIGURE_H if actor else head.h)};whiteSpace=wrap;html=1;"
        "container=1;dropTarget=0;collapsible=0;recursiveResize=0;outlineConnect=0;"
        f"portConstraint=eastwest;fillColor={paint.fill};strokeColor={paint.stroke};"
        f"fontColor={theme.text};",
        parent_id,
        vertex=True,
    )
    _geometry(lifeline, _relative_box(cell_box, parent))
    root.append(lifeline)
    if actor:
        name_fill = "#FFFFFF" if theme == LIGHT else theme.canvas
        # The lifeline starts at the figure's feet, so the name covers its top.
        name = _cell(
            _cell_id("label", node.id),
            text,
            f"{_text_style(theme.text)}fillColor={name_fill};",
            node_id,
            vertex=True,
        )
        top = float(ACTOR_FIGURE_H)
        _geometry(name, Box((cell_box.w - head.w) / 2, top, head.w, head.h - top))
        root.append(name)
    bars = (bar for bar_node, bar in result.sequence.bars if bar_node == node.id)
    for index, bar in enumerate(bars):
        cell = _cell(
            f"{_cell_id('activation', node.id)}-{index}",
            "",
            "html=1;points=[];perimeter=orthogonalPerimeter;outlineConnect=0;"
            "targetShapes=umlLifeline;portConstraint=eastwest;"
            f"fillColor={theme.surface};strokeColor={paint.stroke};",
            node_id,
            vertex=True,
        )
        _geometry(cell, _relative_box(bar, cell_box))
        root.append(cell)


def _append_frame(
    root: ElementTree.Element, frame: Frame, number: int, theme: Theme
) -> None:
    """Add a block as draw.io's own frame, holding its conditions and dividers."""
    frame_id = _cell_id("block", str(number))
    cell = _cell(
        frame_id,
        f"<b>{frame.kind}</b>",
        "shape=umlFrame;whiteSpace=wrap;html=1;pointerEvents=0;"
        f"width={FRAME_TAB_W:g};height={FRAME_TAB_H:g};fillColor={theme.header};"
        f"strokeColor={theme.muted};fontColor={theme.text};fontSize={EDGE_LABEL_FONT_SIZE:g};",
        _DEFAULT_PARENT_ID,
        vertex=True,
    )
    _geometry(cell, frame.box)
    root.append(cell)
    for index, section in enumerate(frame.sections):
        if section.divider is not None:
            divider = _cell(
                f"{frame_id}-divider-{index}",
                "",
                f"line;strokeWidth=1;dashed=1;html=1;strokeColor={theme.muted};",
                frame_id,
                vertex=True,
            )
            _geometry(
                divider, Box(0, section.divider - frame.box.y - 4, frame.box.w, 8)
            )
            root.append(divider)
        condition = _cell(
            f"{frame_id}-condition-{index}",
            "<br>".join(_html_text(line) for line in section.lines),
            "text;html=1;align=left;verticalAlign=middle;spacing=0;"
            f"fontSize={EDGE_LABEL_FONT_SIZE:g};fontColor={theme.detail};",
            frame_id,
            vertex=True,
        )
        _geometry(condition, _relative_box(section.text, frame.box))
        root.append(condition)


def _append_node(
    root: ElementTree.Element,
    node: Node,
    result: RenderResult,
    cells: dict[str, Box],
    theme: Theme,
    *,
    source_badges: bool,
) -> None:
    node_box = result.node_boxes[node.id]
    parent_box = result.zone_boxes.get(node.zone) if node.zone is not None else None
    parent_id = (
        _cell_id("zone", node.zone) if node.zone is not None else _DEFAULT_PARENT_ID
    )
    if result.sequence is not None:
        _append_participant(
            root,
            node,
            result,
            cells[node.id],
            parent_id,
            parent_box,
            source_badges,
            theme,
        )
        return
    if node.shape in TABLE_SHAPES:
        _append_table(root, node, node_box, parent_id, parent_box, source_badges, theme)
        return
    node_id = _cell_id("node", node.id)
    drawn_as_shape = node.shape != ICON_SHAPE
    node_cell = _cell(
        node_id,
        _shape_value(node, theme, source_badges=source_badges)
        if drawn_as_shape
        else "",
        _shape_style(node, node_box, theme)
        if drawn_as_shape
        else "html=1;fillColor=none;strokeColor=none;",
        parent_id,
        vertex=True,
    )
    _geometry(node_cell, _relative_box(node_box, parent_box))
    root.append(node_cell)
    if drawn_as_shape:
        return

    visible_icon = _relative_box(icon_box(node_box), node_box)
    icon = result.icons[node.id]
    icon_uri = (
        None
        if icon is None
        else _inline_icon_uri(node, icon.view_box, icon.body, theme)
    )
    icon_cell = _cell(
        _cell_id("icon", node.id),
        "" if icon_uri else _html_text(node.label[:1].upper() or "?"),
        _icon_style(node, icon_uri, theme),
        node_id,
        vertex=True,
    )
    if node.highlight and icon_uri is None:
        # An image carries its own ring; this tile is a shape with text.
        ring = _cell(
            _cell_id("highlight", node.id),
            "",
            f"rounded=1;absoluteArcSize=1;arcSize={2 * ICON_RADIUS};html=1;"
            f"fillColor=none;strokeColor={theme.accent};strokeWidth={RING_W:g};",
            node_id,
            vertex=True,
        )
        _geometry(ring, _inset(visible_icon, RING_W / 2))
        root.append(ring)
        visible_icon = _inset(visible_icon, TILE_INSET)
    _geometry(icon_cell, visible_icon)
    root.append(icon_cell)

    label_cell = _cell(
        _cell_id("label", node.id),
        _html_text(node.label),
        _text_style(theme.text, bold=True),
        node_id,
        vertex=True,
    )
    _geometry(label_cell, Box(0, ICON + 6, node_box.w, 20))
    root.append(label_cell)

    if node.sublabel:
        sublabel_cell = _cell(
            _cell_id("sublabel", node.id),
            _html_text(node.sublabel),
            _text_style(theme.muted),
            node_id,
            vertex=True,
        )
        _geometry(sublabel_cell, Box(0, ICON + 26, node_box.w, 18))
        root.append(sublabel_cell)

    if source_badges and node.sources:
        badge_cell = _cell(
            _cell_id("source-badge-node", node.id),
            f"VERIFIED SRC {len(node.sources)}",
            _text_style(theme.badge, bold=True),
            node_id,
            vertex=True,
        )
        _geometry(badge_cell, Box(0, node_box.h - 18, node_box.w, 14))
        root.append(badge_cell)


def _extended(points: Sequence[Point], length: float) -> Point:
    """Move a route's last point on by the ending draw.io draws up to that point."""
    (from_x, from_y), (x, y) = points[-2:]
    segment = abs(x - from_x) + abs(y - from_y)
    reach = length / segment if segment else 0
    return x + (x - from_x) * reach, y + (y - from_y) * reach


def _line_ends(routed: RoutedEdge) -> tuple[Point, Point]:
    source_length, target_length = end_lengths(routed.edge)
    return (
        _extended(routed.points[::-1], source_length),
        _extended(routed.points, target_length),
    )


def _ending_style(edge: Edge) -> str:
    glyphs = edge_glyphs(edge)
    if glyphs is None:
        return "endArrow=block;endFill=1;"
    style = ""
    for place, name in zip(("start", "end"), glyphs, strict=True):
        if name is None:
            style += f"{place}Arrow=none;"
            continue
        glyph = GLYPHS[name]
        style += (
            f"{place}Arrow={glyph.drawio};{place}Fill={int(glyph.drawio_filled)};"
            f"{place}Size={glyph.drawio_size};"
        )
    return style


def _message_style(cells: dict[str, Box], routed: RoutedEdge) -> str:
    """Pin both ends of a message to its height on the two lifelines."""
    parts = []
    start, end = _line_ends(routed)
    for prefix, node_id, (x, y) in (
        ("exit", routed.edge.src, start),
        ("entry", routed.edge.dst, end),
    ):
        box = cells[node_id]
        parts.append(
            f"{prefix}X={(x - box.x) / box.w:.6g};{prefix}Y={(y - box.y) / box.h:.6g};"
            f"{prefix}Perimeter=0;"
        )
    return "".join(parts)


def _attachment_style(result: RenderResult, routed: RoutedEdge) -> str:
    """Pin both line ends to the computed points instead of the cell centers."""
    parts = []
    start, end = _line_ends(routed)
    for prefix, node_id, (x, y) in (
        ("exit", routed.edge.src, start),
        ("entry", routed.edge.dst, end),
    ):
        box = result.node_boxes[node_id]
        relative_x = min(max((x - box.x) / box.w, 0), 1)
        relative_y = min(max((y - box.y) / box.h, 0), 1)
        parts.append(
            f"{prefix}X={relative_x:.4g};{prefix}Y={relative_y:.4g};{prefix}Perimeter=0;"
        )
    return "".join(parts)


def _closest_point(path: Sequence[Point], target: Point) -> tuple[float, Point]:
    """Find the point of a path nearest to `target` and its share of the length."""
    total = sum(dist(start, end) for start, end in pairwise(path))
    travelled = 0.0
    best = (inf, 0.0, path[0])
    for (x0, y0), (x1, y1) in pairwise(path):
        point = (
            min(max(target[0], min(x0, x1)), max(x0, x1)),
            min(max(target[1], min(y0, y1)), max(y0, y1)),
        )
        along = travelled + dist((x0, y0), point)
        best = min(best, (dist(point, target), along, point))
        travelled += dist((x0, y0), (x1, y1))
    _, along, point = best
    return along / total if total else 0.0, point


def _append_edge_text(
    root: ElementTree.Element,
    cell_id: str,
    value: str,
    edge_id: str,
    path: Sequence[Point],
    box: Box,
    style: str,
) -> None:
    """Pin text to the nearest point of its line, exactly where the SVG has it."""
    center_x, center_y = box.x + box.w / 2, box.y + box.h / 2
    share, anchor = _closest_point(path, (center_x, center_y))
    cell = _cell(
        cell_id,
        value,
        "edgeLabel;html=1;align=center;verticalAlign=middle;resizable=0;"
        f"labelBackgroundColor=none;{style}",
        edge_id,
        vertex=True,
    )
    # draw.io measures along a line from -1 at its start to 1 at its end.
    geometry = ElementTree.SubElement(
        cell,
        "mxGeometry",
        {"x": _number(2 * share - 1), "relative": "1", "as": "geometry"},
    )
    ElementTree.SubElement(
        geometry,
        "mxPoint",
        {
            "x": _number(center_x - anchor[0]),
            "y": _number(center_y - anchor[1]),
            "as": "offset",
        },
    )
    root.append(cell)


def _append_edge(
    root: ElementTree.Element,
    edge_index: int,
    result: RenderResult,
    cells: dict[str, Box],
    theme: Theme,
    *,
    source_badges: bool,
) -> None:
    routed = result.routed_edges[edge_index]
    edge = routed.edge
    semantic_id = edge.id or f"{edge.src}-to-{edge.dst}"
    edge_id = f"{_cell_id('edge', semantic_id)}-{edge_index}"
    color = theme.line(edge.type)
    dash = "dashed=1;" if edge.type in DASHED_LINES else ""
    if result.sequence is not None:
        line, attachment = "none", _message_style(cells, routed)
    else:
        line, attachment = "orthogonalEdgeStyle", _attachment_style(result, routed)
    edge_cell = _cell(
        edge_id,
        "",
        f"edgeStyle={line};rounded=0;html=1;{_ending_style(edge)}strokeColor={color};{dash}{attachment}",
        _DEFAULT_PARENT_ID,
        edge=True,
        source=_cell_id("node", edge.src),
        target=_cell_id("node", edge.dst),
    )
    geometry = ElementTree.SubElement(
        edge_cell, "mxGeometry", {"relative": "1", "as": "geometry"}
    )
    intermediate = routed.points[1:-1]
    if intermediate:
        points = ElementTree.SubElement(geometry, "Array", {"as": "points"})
        for x, y in intermediate:
            ElementTree.SubElement(
                points, "mxPoint", {"x": _number(x), "y": _number(y)}
            )
    root.append(edge_cell)

    start, end = _line_ends(routed)
    path = [start, *intermediate, end]
    text_style = f"fontSize={EDGE_LABEL_FONT_SIZE:g};fontColor={color};"
    if edge.label:
        _append_edge_text(
            root,
            f"{_cell_id('edge-label', semantic_id)}-{edge_index}",
            "<br>".join(map(_html_text, routed.label_lines or (edge.label,))),
            edge_id,
            path,
            edge_label_box(routed),
            text_style,
        )
    counts = zip(("from", "to"), drawn_counts(edge), strict=True)
    places = [place for place, count in counts if count]
    for place, (count, box) in zip(places, count_boxes(routed), strict=True):
        _append_edge_text(
            root,
            f"{_cell_id(f'{place}-count', semantic_id)}-{edge_index}",
            _html_text(count),
            edge_id,
            path,
            box,
            text_style,
        )
    if source_badges and edge.sources:
        text = edge_text_box(routed)
        assert text is not None
        badge = source_badge_text(edge.sources)
        wrapped = EDGE_LABEL_LINE_H * max(len(routed.label_lines) - 1, 0)
        top = text.y + wrapped + (SOURCE_BADGE_LINE_H if edge.label else 0)
        badge_w = text_width(badge, SOURCE_BADGE_FONT_SIZE)
        _append_edge_text(
            root,
            f"{_cell_id('source-badge-edge', semantic_id)}-{edge_index}",
            badge,
            edge_id,
            path,
            Box(text.x, top, badge_w, SOURCE_BADGE_FONT_SIZE),
            f"fontSize={SOURCE_BADGE_FONT_SIZE:g};fontColor={theme.badge};fontStyle=1;",
        )


def emit_drawio(
    spec: Spec, result: RenderResult, *, source_badges: bool = False
) -> str:
    """Project authored and computed IR into stable, self-contained mxGraph XML."""
    if not source_badges:
        spec = without_sources(spec)
    mxfile = ElementTree.Element(
        "mxfile", {"host": "app.diagrams.net", "type": "device"}
    )
    diagram = ElementTree.SubElement(
        mxfile, "diagram", {"id": _MXFILE_ID, "name": "Architecture Diagram"}
    )
    model = ElementTree.SubElement(
        diagram,
        "mxGraphModel",
        {
            "grid": "1",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": "850",
            "pageHeight": "1100",
            "math": "0",
            "shadow": "0",
        },
    )
    if spec.theme != LIGHT:
        model.set("background", spec.theme.canvas)
    root = ElementTree.SubElement(model, "root")
    root.append(ElementTree.Element("mxCell", {"id": _ROOT_ID}))
    root.append(
        ElementTree.Element("mxCell", {"id": _DEFAULT_PARENT_ID, "parent": _ROOT_ID})
    )

    zone_by_id = {zone.id: zone for zone in spec.zones}
    for zone_id in sorted(
        result.zone_boxes,
        key=lambda value: (len(zone_ancestors(spec, value)), value),
    ):
        zone = zone_by_id[zone_id]
        parent_box = (
            result.zone_boxes.get(zone.parent) if zone.parent is not None else None
        )
        parent_id = (
            _cell_id("zone", zone.parent)
            if zone.parent is not None
            else _DEFAULT_PARENT_ID
        )
        zone_cell = _cell(
            _cell_id("zone", zone.id),
            _html_text(zone.label),
            _zone_style(zone, spec.theme),
            parent_id,
            vertex=True,
        )
        _geometry(zone_cell, _relative_box(result.zone_boxes[zone.id], parent_box))
        root.append(zone_cell)

    for number, frame in enumerate(
        result.sequence.frames if result.sequence else (), 1
    ):
        _append_frame(root, frame, number, spec.theme)
    cells = _cell_boxes(spec, result)
    for node in spec.nodes:
        _append_node(root, node, result, cells, spec.theme, source_badges=source_badges)
    for edge_index in range(len(result.routed_edges)):
        _append_edge(
            root, edge_index, result, cells, spec.theme, source_badges=source_badges
        )

    ElementTree.indent(mxfile, space="  ")
    xml = ElementTree.tostring(mxfile, encoding="unicode", short_empty_elements=True)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{xml}\n'
