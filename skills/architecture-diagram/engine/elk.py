"""Compute node, zone, and route geometry with the pinned ELK layout engine."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from typing import Any

from .connectors import ENDING_HALF_WIDTH, drawn_counts, end_lengths
from .fetch_layout import INSTALL_COMMAND, bundle_path, is_verified
from .geometry_checks import MIN_ROUTE_SEGMENT, check_route_rhythm, count_crossings
from .layout import (
    EDGE_LABEL_FONT_SIZE,
    ICON,
    MARGIN,
    TITLE_H,
    ZONE_LABEL_H,
    ZONE_PAD,
    Box,
    require_populated_zones,
    source_badge_text,
    text_width,
)
from .model import (
    ARCHITECTURE,
    ICON_SHAPE,
    PARENT_LINES,
    RELATION_TYPES,
    Edge,
    Node,
    Spec,
)
from .routing import (
    COUNT_FOREIGN_GAP,
    COUNT_ROUTE_GAP,
    LABEL_ROUTE_CLEARANCE,
    LABEL_ROUTE_GAP,
    MIN_PORT_GAP,
    Point,
    PortSide,
    RoutedEdge,
    edge_text_size,
    place_labels,
    straighten_route,
)
from .shapes import (
    PORT_GUTTER,
    PORT_MAX_SPACING,
    node_size,
    side_inset,
    side_range,
)
from .spec import _spec_error

ELK_TIMEOUT_SECONDS = 60
LAYER_GAP = 56
NODE_GAP = 36
LINE_GAP = 20
PARALLEL_LINE_GAP = 14
RELATION_LINE_GAP = 20

# ELK's JSON is untyped at this boundary; `_read_layout` turns it into boxes.
ElkGraph = dict[str, Any]

# One end of one edge: its index in the spec, then whether it leaves the node.
LineEnd = tuple[int, bool]

_RUNNER = Path(__file__).with_name("elk_runner.js")


@dataclass
class Layout:
    """Final geometry shared by the SVG and draw.io emitters."""

    node_boxes: dict[str, Box]
    zone_boxes: dict[str, Box]
    routed_edges: list[RoutedEdge]


def _padding(top: float, side: float) -> str:
    return f"[top={top},left={side},bottom={side},right={side}]"


@dataclass(frozen=True)
class _Spacing:
    """Room that depends on what is drawn where lines meet nodes."""

    line_ends: float
    approach: float


def _spacing(spec: Spec) -> _Spacing:
    """Keep endings and counts apart, and a visible stretch of line before them."""
    if spec.type not in RELATION_TYPES or not spec.edges:
        return _Spacing(PORT_MAX_SPACING, LINE_GAP)
    ending = max(max(end_lengths(edge)) for edge in spec.edges)
    count = max(
        text_width(text, EDGE_LABEL_FONT_SIZE)
        for edge in spec.edges
        for text in drawn_counts(edge)
    )
    line_ends: float = RELATION_LINE_GAP
    approach = max(LINE_GAP, ending + MIN_ROUTE_SEGMENT)
    if count:
        line_ends = max(line_ends, COUNT_ROUTE_GAP + count + COUNT_FOREIGN_GAP)
        approach = max(approach, COUNT_ROUTE_GAP + count + LABEL_ROUTE_CLEARANCE)
    return _Spacing(ceil(line_ends), ceil(approach))


def _leads_to(reachable_from: dict[str, set[str]], start: str, goal: str) -> bool:
    seen: set[str] = set()
    pending = [start]
    while pending:
        current = pending.pop()
        if current == goal:
            return True
        if current not in seen:
            seen.add(current)
            pending += reachable_from.get(current, ())
    return False


def _nodes_at_ends(spec: Spec) -> dict[LineEnd, str]:
    """Name the node at each end of every line, in the order it is laid out.

    In a class diagram parents come first: a line to a parent runs backwards,
    and so does any other line that would otherwise pull a child ahead of it.
    """
    nodes_at = {
        (index, leaving): edge.src if leaving else edge.dst
        for index, edge in enumerate(spec.edges)
        for leaving in (True, False)
    }
    if spec.type != "class":
        return nodes_at
    following: dict[str, set[str]] = {}
    to_parent = [edge.type in PARENT_LINES for edge in spec.edges]
    for index in sorted(range(len(spec.edges)), key=lambda i: not to_parent[i]):
        first, last = nodes_at[index, True], nodes_at[index, False]
        if to_parent[index] or _leads_to(following, last, first):
            first, last = last, first
            nodes_at[index, True], nodes_at[index, False] = first, last
        following.setdefault(first, set()).add(last)
    return nodes_at


def _port_gap(spec: Spec, zone_id: str | None) -> float:
    """Return a line spacing that fits the busiest icon side in one container."""
    if spec.type != ARCHITECTURE:
        return _spacing(spec).line_ends
    outgoing = Counter(edge.src for edge in spec.edges)
    incoming = Counter(edge.dst for edge in spec.edges)
    busiest = max(
        (
            max(outgoing[node.id], incoming[node.id])
            for node in spec.nodes
            if node.zone == zone_id
        ),
        default=0,
    )
    return min(PORT_MAX_SPACING, (ICON - 2 * PORT_GUTTER) / max(busiest - 1, 1))


def _container_options(spec: Spec, zone_id: str | None) -> dict[str, str]:
    """Return the options ELK reads per container instead of passing to zones."""
    approach = f"{_spacing(spec).approach:g}"
    return {
        "elk.spacing.portPort": f"{_port_gap(spec, zone_id):g}",
        "elk.layered.spacing.nodeNodeBetweenLayers": str(LAYER_GAP),
        "elk.layered.spacing.edgeNodeBetweenLayers": approach,
        "elk.layered.spacing.edgeEdgeBetweenLayers": str(PARALLEL_LINE_GAP),
        "elk.spacing.nodeNode": str(NODE_GAP),
        "elk.spacing.edgeNode": str(LINE_GAP),
        "elk.spacing.edgeEdge": str(PARALLEL_LINE_GAP),
        "elk.spacing.edgeLabel": str(LABEL_ROUTE_GAP),
        "elk.spacing.nodeSelfLoop": approach,
        "elk.layered.cycleBreaking.strategy": "DFS_NODE_ORDER",
    }


def _root_options(spec: Spec) -> dict[str, str]:
    return {
        **_container_options(spec, None),
        "elk.algorithm": "layered",
        "elk.direction": "DOWN" if spec.direction == "TB" else "RIGHT",
        "elk.edgeRouting": "ORTHOGONAL",
        "elk.hierarchyHandling": "INCLUDE_CHILDREN",
        "elk.json.shapeCoords": "ROOT",
        "elk.json.edgeCoords": "ROOT",
        "elk.randomSeed": "1",
        "elk.layered.thoroughness": "50",
        "elk.padding": _padding(MARGIN + TITLE_H, MARGIN),
        "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
        "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
        "elk.layered.nodePlacement.favorStraightEdges": "true",
    }


def _sides_ahead(spec: Spec) -> dict[LineEnd, str]:
    """Attach every line end so that it follows the diagram's direction."""
    ahead, behind = ("SOUTH", "NORTH") if spec.direction == "TB" else ("EAST", "WEST")
    return {
        (index, leaving): ahead if leaving else behind
        for index in range(len(spec.edges))
        for leaving in (True, False)
    }


def _sides_from_corners(
    spec: Spec, sides: dict[LineEnd, str], layout: Layout
) -> dict[LineEnd, str]:
    """Give two or three branches a corner each, in the order `layout` has them.

    Of two, the first one that moves the flow forward goes straight ahead.
    """
    axis = 0 if spec.direction == "TB" else 1
    before, after = ("WEST", "EAST") if axis == 0 else ("NORTH", "SOUTH")
    sides = dict(sides)

    def position(node_id: str) -> float:
        box = layout.node_boxes[node_id]
        return box.y if axis == 0 else box.x

    for node in spec.nodes:
        leaving = [i for i, edge in enumerate(spec.edges) if edge.src == node.id]
        if node.shape not in ("decision", "choice") or len(leaving) not in (2, 3):
            continue
        ordered = sorted(
            leaving, key=lambda index: layout.routed_edges[index].points[0][axis]
        )
        leading_on = [
            index
            for index in leaving
            if position(spec.edges[index].dst) > position(node.id)
        ]
        straight = ordered[1] if len(ordered) == 3 else (leading_on or leaving)[0]
        for index in leaving:
            if index != straight:
                turns_before = ordered.index(index) < ordered.index(straight)
                sides[index, True] = before if turns_before else after
    return sides


def _node_sizes(
    spec: Spec, sides: dict[LineEnd, str], nodes_at: dict[LineEnd, str]
) -> dict[str, tuple[int, int]]:
    line_ends: dict[str, Counter[str]] = {node.id: Counter() for node in spec.nodes}
    for line_end, side in sides.items():
        line_ends[nodes_at[line_end]][side] += 1
    spacing = _spacing(spec).line_ends
    return {
        node.id: node_size(node, line_ends[node.id], spacing) for node in spec.nodes
    }


def _node_graph(
    spec: Spec,
    node: Node,
    size: tuple[int, int],
    sides: dict[LineEnd, str],
    nodes_at: dict[LineEnd, str],
) -> ElkGraph:
    """Describe a node so that lines attach to its outline, never to its text.

    A left-to-right icon is the node and its text hangs below as a label. Top
    to bottom, lines leave below the text, so the text is part of the node.
    """
    width, height = size
    text_hangs = node.shape == ICON_SHAPE and spec.direction != "TB"
    graph: ElkGraph = {
        "id": f"node:{node.id}",
        "width": width,
        "height": ICON if text_hangs else height,
        "ports": [
            {
                "id": f"port:{index}:{'out' if leaving else 'in'}",
                "width": 0,
                "height": 0,
                "layoutOptions": {"elk.port.side": sides[index, leaving]},
            }
            for leaving in (True, False)
            for index in range(len(spec.edges))
            if nodes_at[index, leaving] == node.id
        ],
        "layoutOptions": {
            "elk.portConstraints": "FIXED_SIDE",
            "elk.portAlignment.default": "CENTER",
        },
    }
    if text_hangs:
        graph["labels"] = [
            {"text": node.label, "width": width, "height": height - ICON}
        ]
        graph["layoutOptions"] |= {
            "elk.nodeLabels.placement": "OUTSIDE V_BOTTOM H_CENTER",
            "elk.spacing.labelNode": "0",
        }
    return graph


def _edge_graph(index: int, edge: Edge) -> ElkGraph:
    graph: ElkGraph = {
        "id": f"edge:{index}",
        "sources": [f"port:{index}:out"],
        "targets": [f"port:{index}:in"],
    }
    size = edge_text_size(edge)
    if size is not None:
        width, height = size
        # ELK leaves a label without text at the canvas corner.
        text = edge.label or source_badge_text(edge.sources)
        graph["labels"] = [{"text": text, "width": width, "height": height}]
    return graph


def build_graph(
    spec: Spec,
    sizes: dict[str, tuple[int, int]],
    sides: dict[LineEnd, str],
    nodes_at: dict[LineEnd, str],
) -> ElkGraph:
    """Translate an authored spec into one nested ELK graph."""
    padding = max(ZONE_PAD, _spacing(spec).approach)
    zones: dict[str, ElkGraph] = {
        zone.id: {
            "id": f"zone:{zone.id}",
            "children": [],
            "layoutOptions": {
                **_container_options(spec, zone.id),
                "elk.padding": _padding(padding + ZONE_LABEL_H, padding),
            },
        }
        for zone in spec.zones
    }
    parents = {zone.id: zone.parent for zone in spec.zones}
    root: ElkGraph = {
        "id": "root",
        "children": [],
        "edges": [_edge_graph(index, edge) for index, edge in enumerate(spec.edges)],
        "layoutOptions": _root_options(spec),
    }
    # ELK breaks loops by the order of children, so list each container's
    # children by where a flow starts first, then by authored order.
    has_incoming = {
        nodes_at[index, False]
        for index, edge in enumerate(spec.edges)
        if edge.src != edge.dst
    }
    placed: set[str] = set()
    for node in sorted(spec.nodes, key=lambda node: node.id in has_incoming):
        child, zone_id = (
            _node_graph(spec, node, sizes[node.id], sides, nodes_at),
            node.zone,
        )
        while zone_id is not None:
            zones[zone_id]["children"].append(child)
            if zone_id in placed:
                break
            placed.add(zone_id)
            child, zone_id = zones[zone_id], parents[zone_id]
        else:
            root["children"].append(child)
    return root


def _run_elk(graph: ElkGraph) -> ElkGraph:
    node = shutil.which("node")
    if node is None:
        raise _spec_error(
            "engine/node-missing",
            "layout needs Node.js, and no `node` command is on PATH",
            supported_fixes=("install Node.js and rerun the command",),
        )
    bundle = bundle_path()
    if not is_verified(bundle):
        raise _spec_error(
            "engine/not-installed",
            f"the pinned layout engine is missing or altered at {bundle}",
            evidence={"path": str(bundle)},
            supported_fixes=(f"run `{INSTALL_COMMAND}` once, then rerun the command",),
        )
    failure: str | None = None
    try:
        completed = subprocess.run(
            [node, str(_RUNNER), str(bundle)],
            input=json.dumps(graph),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=ELK_TIMEOUT_SECONDS,
            check=False,
        )
        if completed.returncode != 0:
            failure = completed.stderr.strip()[-500:]
    except subprocess.TimeoutExpired:
        failure = f"no result after {ELK_TIMEOUT_SECONDS}s"
    except OSError as exc:
        raise _spec_error(
            "engine/node-missing",
            f"layout needs Node.js, but {node} did not start: {exc}",
            evidence={"path": node},
            supported_fixes=("reinstall Node.js and rerun the command",),
        ) from exc
    if failure is not None:
        raise _spec_error(
            "engine/layout-failed",
            f"the layout engine could not place this diagram: {failure}",
            supported_fixes=("split the diagram into smaller diagrams",),
        )
    result: ElkGraph = json.loads(completed.stdout)
    return result


def _descendants(graph: ElkGraph) -> Iterator[ElkGraph]:
    for child in graph.get("children", []):
        yield child
        yield from _descendants(child)


def _point(raw: dict[str, float]) -> Point:
    return round(raw["x"]), round(raw["y"])


def _outline_point(node: Node, box: Box, side: str, axis: float, gap: float) -> Point:
    """Return the point `gap` outside a node's outline on one side."""
    inset = side_inset(node, box, side, axis) - gap
    if side == "NORTH":
        return axis, box.y + inset
    if side == "SOUTH":
        return axis, box.y2 - inset
    if side == "WEST":
        return box.x + inset, axis
    return box.x2 - inset, axis


def compute_layout(spec: Spec) -> Layout:
    """Place every node, zone, route, and edge label for one spec."""
    require_populated_zones(spec)
    sides = _sides_ahead(spec)
    layout = _place(spec, sides)
    corner_sides = _sides_from_corners(spec, sides, layout)
    if corner_sides == sides:
        return layout
    from_corners = _place(spec, corner_sides)
    return min(from_corners, layout, key=_route_flaws)


def _route_flaws(layout: Layout) -> tuple[int, int]:
    """Rank a layout by its crossings, then by its steps too short to read."""
    routed = layout.routed_edges
    return count_crossings(routed), len(check_route_rhythm(routed))


def _place(spec: Spec, sides: dict[LineEnd, str]) -> Layout:
    """Run the layout engine once and turn its answer into final geometry."""
    nodes_at = _nodes_at_ends(spec)
    sizes = _node_sizes(spec, sides, nodes_at)
    graph = _run_elk(build_graph(spec, sizes, sides, nodes_at))

    nodes = {node.id: node for node in spec.nodes}
    node_boxes: dict[str, Box] = {}
    zone_boxes: dict[str, Box] = {}
    raw_edges: dict[int, ElkGraph] = {}
    for item in [graph, *_descendants(graph)]:
        for edge in item.get("edges", []):
            raw_edges[int(edge["id"].removeprefix("edge:"))] = edge
        kind, _, authored_id = item["id"].partition(":")
        if kind == "root":
            continue
        x, y = _point(item)
        if kind == "node":
            node_boxes[authored_id] = Box(x, y, *sizes[authored_id])
        else:
            width, height = round(item["width"]), round(item["height"])
            zone_boxes[authored_id] = Box(x, y, width, height)

    ends_at: dict[tuple[str, str], list[LineEnd]] = {}
    for line_end, side in sides.items():
        ends_at.setdefault((nodes_at[line_end], side), []).append(line_end)
    backwards = [
        nodes_at[index, True] != edge.src for index, edge in enumerate(spec.edges)
    ]

    axes: dict[LineEnd, float] = {}
    endings_apart = 2 * ENDING_HALF_WIDTH + 2
    min_gap = endings_apart if spec.type in RELATION_TYPES else MIN_PORT_GAP

    def attach(index: int, points: Sequence[Point]) -> list[Point]:
        """Carry both ends of a route to the outlines of its nodes."""
        ends = []
        for leaving, point in ((True, points[0]), (False, points[-1])):
            side = sides[index, leaving]
            axis = point[0] if side in ("NORTH", "SOUTH") else point[1]
            axes[index, leaving] = axis
            node_id = nodes_at[index, leaving]
            at_target = leaving == backwards[index]
            gap = end_lengths(spec.edges[index])[at_target]
            ends.append(
                _outline_point(nodes[node_id], node_boxes[node_id], side, axis, gap)
            )
        return [ends[0], *points[1:-1], ends[1]]

    def port_side(index: int, leaving: bool) -> PortSide:
        node_id, side = nodes_at[index, leaving], sides[index, leaving]
        low, high = side_range(nodes[node_id], node_boxes[node_id], side)
        taken = tuple(
            axes[end] for end in ends_at[node_id, side] if end != (index, leaving)
        )
        return PortSide(low, high, taken, min_gap)

    routes: list[list[Point]] = []
    for index in range(len(spec.edges)):
        section = raw_edges[index]["sections"][0]
        points = [
            _point(section["startPoint"]),
            *(_point(bend) for bend in section.get("bendPoints", [])),
            _point(section["endPoint"]),
        ]
        routes.append(attach(index, points))

    # A step can depend on a neighbour that is straightened later: go twice.
    for _ in range(2):
        for index in range(len(routes)):
            straight = straighten_route(
                routes[index],
                port_side(index, True),
                port_side(index, False),
                [*routes[:index], *routes[index + 1 :]],
            )
            # A moved line meets a slanted or round outline at another depth.
            routes[index] = attach(index, straight)

    routed_edges = []
    for index, edge in enumerate(spec.edges):
        route = tuple(routes[index])
        if backwards[index]:
            route = route[::-1]
        label_pos = route[0]
        if edge_text_size(edge) is not None:
            x, y = _point(raw_edges[index]["labels"][0])
            label_pos = (x, y + EDGE_LABEL_FONT_SIZE)
        routed_edges.append(RoutedEdge(edge=edge, points=route, label_pos=label_pos))
    place_labels(spec, node_boxes, zone_boxes, routed_edges)
    return Layout(node_boxes, zone_boxes, routed_edges)
