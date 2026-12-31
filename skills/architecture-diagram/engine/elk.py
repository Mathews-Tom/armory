"""Compute node, zone, and route geometry with the pinned ELK layout engine."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .fetch_layout import INSTALL_COMMAND, bundle_path, is_verified
from .layout import (
    EDGE_LABEL_FONT_SIZE,
    ICON,
    MARGIN,
    NODE_W,
    TITLE_H,
    ZONE_LABEL_H,
    ZONE_PAD,
    Box,
    icon_box,
    node_height,
    require_populated_zones,
)
from .model import Edge, Node, Spec
from .routing import (
    ARROW_HEAD_LENGTH,
    LABEL_ROUTE_GAP,
    PORT_GUTTER,
    PORT_MAX_SPACING,
    Point,
    PortSide,
    RoutedEdge,
    edge_text_size,
    place_labels,
    straighten_route,
)
from .spec import _spec_error

ELK_TIMEOUT_SECONDS = 60
LAYER_GAP = 56
NODE_GAP = 36
LINE_GAP = 20
PARALLEL_LINE_GAP = 14

# ELK's JSON is untyped at this boundary; `_read_layout` turns it into boxes.
ElkGraph = dict[str, Any]

_RUNNER = Path(__file__).with_name("elk_runner.js")


@dataclass
class Layout:
    """Final geometry shared by the SVG and draw.io emitters."""

    node_boxes: dict[str, Box]
    zone_boxes: dict[str, Box]
    routed_edges: list[RoutedEdge]


def _padding(top: float, side: float) -> str:
    return f"[top={top},left={side},bottom={side},right={side}]"


def _port_gap(spec: Spec, zone_id: str | None) -> float:
    """Return a line spacing that fits the busiest icon side in one container."""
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


def _spacing_options(spec: Spec, zone_id: str | None) -> dict[str, str]:
    """Return the gaps inside one container; ELK does not pass them to zones."""
    return {
        "elk.spacing.portPort": f"{_port_gap(spec, zone_id):g}",
        "elk.layered.spacing.nodeNodeBetweenLayers": str(LAYER_GAP),
        "elk.layered.spacing.edgeNodeBetweenLayers": str(LINE_GAP),
        "elk.layered.spacing.edgeEdgeBetweenLayers": str(PARALLEL_LINE_GAP),
        "elk.spacing.nodeNode": str(NODE_GAP),
        "elk.spacing.edgeNode": str(LINE_GAP),
        "elk.spacing.edgeEdge": str(PARALLEL_LINE_GAP),
        "elk.spacing.edgeLabel": str(LABEL_ROUTE_GAP),
        "elk.spacing.nodeSelfLoop": str(LINE_GAP),
    }


def _root_options(spec: Spec) -> dict[str, str]:
    return {
        **_spacing_options(spec, None),
        "elk.algorithm": "layered",
        "elk.direction": "DOWN" if spec.direction == "TB" else "RIGHT",
        "elk.edgeRouting": "ORTHOGONAL",
        "elk.hierarchyHandling": "INCLUDE_CHILDREN",
        "elk.json.shapeCoords": "ROOT",
        "elk.json.edgeCoords": "ROOT",
        "elk.randomSeed": "1",
        "elk.layered.thoroughness": "50",
        "elk.padding": _padding(MARGIN + TITLE_H, MARGIN),
        "elk.layered.cycleBreaking.strategy": "DFS_NODE_ORDER",
        "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
        "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
        "elk.layered.nodePlacement.favorStraightEdges": "true",
    }


def _node_graph(spec: Spec, node: Node) -> ElkGraph:
    """Describe a node so that lines attach to its icon, never to its text.

    Left to right, the node is the icon and its text hangs below as a label.
    Top to bottom, lines leave below the text, so the text is part of the node.
    """
    top_to_bottom = spec.direction == "TB"
    out_side, in_side = ("SOUTH", "NORTH") if top_to_bottom else ("EAST", "WEST")
    outgoing = [i for i, edge in enumerate(spec.edges) if edge.src == node.id]
    incoming = [i for i, edge in enumerate(spec.edges) if edge.dst == node.id]
    height = node_height(node)
    graph: ElkGraph = {
        "id": f"node:{node.id}",
        "width": NODE_W,
        "height": height if top_to_bottom else ICON,
        "ports": [
            {
                "id": f"port:{index}:{end}",
                "width": 0,
                "height": 0,
                "layoutOptions": {"elk.port.side": side},
            }
            for indices, end, side in (
                (outgoing, "out", out_side),
                (incoming, "in", in_side),
            )
            for index in indices
        ],
        "layoutOptions": {
            "elk.portConstraints": "FIXED_SIDE",
            "elk.portAlignment.default": "CENTER",
        },
    }
    if not top_to_bottom:
        graph["labels"] = [
            {"text": node.label, "width": NODE_W, "height": height - ICON}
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
        graph["labels"] = [{"text": edge.label, "width": width, "height": height}]
    return graph


def build_graph(spec: Spec) -> ElkGraph:
    """Translate an authored spec into one nested ELK graph."""
    zones: dict[str, ElkGraph] = {
        zone.id: {
            "id": f"zone:{zone.id}",
            "children": [],
            "layoutOptions": {
                **_spacing_options(spec, zone.id),
                "elk.padding": _padding(ZONE_PAD + ZONE_LABEL_H, ZONE_PAD),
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
    has_incoming = {edge.dst for edge in spec.edges if edge.src != edge.dst}
    placed: set[str] = set()
    for node in sorted(spec.nodes, key=lambda node: node.id in has_incoming):
        child, zone_id = _node_graph(spec, node), node.zone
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


def _attach_to_icons(
    points: list[Point], source: Box, target: Box, direction: str
) -> list[Point]:
    """Carry a route from the node box's edge to the visible icon."""
    end_x, end_y = points[-1]
    if direction == "TB":
        return [*points[:-1], (end_x, end_y - ARROW_HEAD_LENGTH)]
    start = (source.x2, points[0][1])
    return [start, *points, (target.x - ARROW_HEAD_LENGTH, end_y)]


def compute_layout(spec: Spec) -> Layout:
    """Place every node, zone, route, and edge label for one spec."""
    require_populated_zones(spec)
    graph = _run_elk(build_graph(spec))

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
            height = node_height(nodes[authored_id])
            node_boxes[authored_id] = Box(x, y, NODE_W, height)
        else:
            width, height = round(item["width"]), round(item["height"])
            zone_boxes[authored_id] = Box(x, y, width, height)

    routes: list[list[Point]] = []
    for index, edge in enumerate(spec.edges):
        raw = raw_edges[index]
        section = raw["sections"][0]
        points = [
            _point(section["startPoint"]),
            *(_point(bend) for bend in section.get("bendPoints", [])),
            _point(section["endPoint"]),
        ]
        routes.append(
            _attach_to_icons(
                points,
                icon_box(node_boxes[edge.src]),
                icon_box(node_boxes[edge.dst]),
                spec.direction,
            )
        )

    axis = 0 if spec.direction == "TB" else 1
    starts = [route[0][axis] for route in routes]
    ends = [route[-1][axis] for route in routes]

    def port_side(node_id: str, index: int, outgoing: bool) -> PortSide:
        icon = icon_box(node_boxes[node_id])
        low = icon.x if axis == 0 else icon.y
        axes = starts if outgoing else ends
        return PortSide(
            low + PORT_GUTTER,
            low + ICON - PORT_GUTTER,
            tuple(
                axes[other]
                for other, edge in enumerate(spec.edges)
                if other != index and (edge.src if outgoing else edge.dst) == node_id
            ),
        )

    routed_edges = []
    for index, edge in enumerate(spec.edges):
        route = straighten_route(
            routes[index],
            port_side(edge.src, index, outgoing=True),
            port_side(edge.dst, index, outgoing=False),
            [*routes[:index], *routes[index + 1 :]],
        )
        routes[index] = list(route)
        starts[index], ends[index] = route[0][axis], route[-1][axis]
        label_pos = route[0]
        if edge_text_size(edge) is not None:
            x, y = _point(raw_edges[index]["labels"][0])
            label_pos = (x, y + EDGE_LABEL_FONT_SIZE)
        routed_edges.append(RoutedEdge(edge=edge, points=route, label_pos=label_pos))
    place_labels(spec, node_boxes, zone_boxes, routed_edges)
    return Layout(node_boxes, zone_boxes, routed_edges)
