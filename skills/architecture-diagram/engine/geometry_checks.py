"""Deterministic geometry diagnostics for routed architecture diagrams."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import combinations, pairwise

from .diagnostics import Diagnostic, SEVERITY_ERROR, SEVERITY_WARNING
from .layout import (
    Box,
    box_evidence,
    node_ink_boxes,
    zone_ancestors,
    zone_title_box,
)
from .model import Edge, Spec
from .routing import (
    LABEL_ROUTE_CLEARANCE,
    MIN_INTERIOR_ROUTE_SEGMENT,
    RoutedEdge,
    edge_texts,
    ending_boxes,
    segment_box,
    zone_border_boxes,
)

MIN_ROUTE_SEGMENT = 8.0
NODE_ROUTE_CLEARANCE = 2.0
PROPER_CROSSING_EPSILON = 1e-4
LAYOUT_BUG_FIX = "check that ids are unique, then report this as a layout bug"
MIN_AMBIGUOUS_CORRIDOR = 8.0


def _segment_length(start: tuple[float, float], end: tuple[float, float]) -> float:
    return abs(end[0] - start[0]) + abs(end[1] - start[1])


def check_route_rhythm(routed_edges: list[RoutedEdge]) -> list[Diagnostic]:
    """Report paths whose short orthogonal runs cannot read as separate lines."""
    findings: list[Diagnostic] = []
    for routed in routed_edges:
        edge = routed.edge
        segments = list(zip(routed.points, routed.points[1:]))
        for index, (start, end) in enumerate(segments):
            length = _segment_length(start, end)
            evidence = {
                "segment_index": index,
                "start": list(start),
                "end": list(end),
                "length": length,
            }
            subject: dict[str, object] = {
                "from": edge.src,
                "to": edge.dst,
                "label": edge.label,
            }
            if length < MIN_ROUTE_SEGMENT:
                findings.append(
                    Diagnostic(
                        code="composition/micro-segment",
                        severity=SEVERITY_WARNING,
                        message=(
                            f"edge {edge.src!r}->{edge.dst!r} segment {index} is "
                            f"{length:g}px; routes need at least {MIN_ROUTE_SEGMENT:g}px"
                        ),
                        subject=subject,
                        evidence={**evidence, "minimum": MIN_ROUTE_SEGMENT},
                        supported_fixes=(
                            "remove the redundant connection",
                            "split the nodes into separate ranks with an intermediate node",
                        ),
                    )
                )
            if 0 < index < len(segments) - 1 and length < MIN_INTERIOR_ROUTE_SEGMENT:
                findings.append(
                    Diagnostic(
                        code="composition/short-interior-segment",
                        severity=SEVERITY_WARNING,
                        message=(
                            f"edge {edge.src!r}->{edge.dst!r} interior segment {index} "
                            f"is {length:g}px; turns need at least "
                            f"{MIN_INTERIOR_ROUTE_SEGMENT:g}px"
                        ),
                        subject=subject,
                        evidence={**evidence, "minimum": MIN_INTERIOR_ROUTE_SEGMENT},
                        supported_fixes=(
                            "remove the redundant connection",
                            "split the nodes into separate ranks with an intermediate node",
                        ),
                    )
                )
    return findings


def _expanded_box(box: Box, clearance: float) -> Box:
    return Box(
        box.x - clearance,
        box.y - clearance,
        box.w + 2 * clearance,
        box.h + 2 * clearance,
    )


def _segment_intersects_box(
    start: tuple[float, float], end: tuple[float, float], box: Box
) -> bool:
    x0, y0 = start
    x1, y1 = end
    if x0 == x1:
        return box.x <= x0 <= box.x2 and max(min(y0, y1), box.y) <= min(
            max(y0, y1), box.y2
        )
    if y0 == y1:
        return box.y <= y0 <= box.y2 and max(min(x0, x1), box.x) <= min(
            max(x0, x1), box.x2
        )
    raise ValueError("route segments must be orthogonal")


def check_edge_through_node(
    node_boxes: dict[str, Box], routed_edges: list[RoutedEdge]
) -> list[Diagnostic]:
    """Detect an unrelated node that touches a route or its 2px clearance."""
    findings: list[Diagnostic] = []
    for routed in routed_edges:
        edge = routed.edge
        for node_id, node_box in node_boxes.items():
            if node_id in (edge.src, edge.dst):
                continue
            expanded = _expanded_box(node_box, NODE_ROUTE_CLEARANCE)
            for segment_index, (start, end) in enumerate(
                zip(routed.points, routed.points[1:])
            ):
                if not _segment_intersects_box(start, end, expanded):
                    continue
                findings.append(
                    Diagnostic(
                        code="composition/edge-through-node",
                        severity=SEVERITY_WARNING,
                        message=(
                            f"edge {edge.src!r}->{edge.dst!r} crosses the "
                            f"clearance around unrelated node {node_id!r}"
                        ),
                        subject={"from": edge.src, "to": edge.dst, "node": node_id},
                        evidence={
                            "segment_index": segment_index,
                            "start": list(start),
                            "end": list(end),
                            "clearance": NODE_ROUTE_CLEARANCE,
                            "node_box": box_evidence(node_box),
                        },
                        supported_fixes=(
                            "split the flow into separate ranks with an intermediate node",
                            "remove the unrelated connection",
                        ),
                    )
                )
    return findings


def _cross_product(
    start: tuple[float, float],
    end: tuple[float, float],
    point: tuple[float, float],
) -> float:
    return (end[0] - start[0]) * (point[1] - start[1]) - (end[1] - start[1]) * (
        point[0] - start[0]
    )


def _properly_crosses(
    first_start: tuple[float, float],
    first_end: tuple[float, float],
    second_start: tuple[float, float],
    second_end: tuple[float, float],
) -> bool:
    first_a = _cross_product(first_start, first_end, second_start)
    first_b = _cross_product(first_start, first_end, second_end)
    second_a = _cross_product(second_start, second_end, first_start)
    second_b = _cross_product(second_start, second_end, first_end)
    return (
        (first_a > PROPER_CROSSING_EPSILON and first_b < -PROPER_CROSSING_EPSILON)
        or (first_a < -PROPER_CROSSING_EPSILON and first_b > PROPER_CROSSING_EPSILON)
    ) and (
        (second_a > PROPER_CROSSING_EPSILON and second_b < -PROPER_CROSSING_EPSILON)
        or (second_a < -PROPER_CROSSING_EPSILON and second_b > PROPER_CROSSING_EPSILON)
    )


def count_crossings(routed_edges: list[RoutedEdge]) -> int:
    """Count X crossings between any two routes, including related ones."""
    return sum(
        _properly_crosses(*first, *second)
        for one, other in combinations(routed_edges, 2)
        for first in pairwise(one.points)
        for second in pairwise(other.points)
    )


def _related_edges(first: Edge, second: Edge) -> bool:
    return bool({first.src, first.dst} & {second.src, second.dst})


def check_proper_crossings(routed_edges: list[RoutedEdge]) -> list[Diagnostic]:
    """Find interior X crossings between relationships with no shared node."""
    findings: list[Diagnostic] = []
    for first_index, first in enumerate(routed_edges):
        for second in routed_edges[first_index + 1 :]:
            if _related_edges(first.edge, second.edge):
                continue
            for first_segment, (first_start, first_end) in enumerate(
                zip(first.points, first.points[1:])
            ):
                for second_segment, (second_start, second_end) in enumerate(
                    zip(second.points, second.points[1:])
                ):
                    if not _properly_crosses(
                        first_start, first_end, second_start, second_end
                    ):
                        continue
                    findings.append(
                        Diagnostic(
                            code="composition/proper-crossing",
                            severity=SEVERITY_WARNING,
                            message=(
                                f"unrelated edges {first.edge.src!r}->{first.edge.dst!r} "
                                f"and {second.edge.src!r}->{second.edge.dst!r} cross"
                            ),
                            subject={
                                "edges": [
                                    {"from": first.edge.src, "to": first.edge.dst},
                                    {"from": second.edge.src, "to": second.edge.dst},
                                ]
                            },
                            evidence={
                                "first_segment": first_segment,
                                "second_segment": second_segment,
                                "epsilon": PROPER_CROSSING_EPSILON,
                            },
                            supported_fixes=(
                                "reorder the affected nodes within their ranks",
                                "split one relationship through an intermediate node",
                            ),
                        )
                    )
    return findings


def _collinear_overlap(
    first_start: tuple[float, float],
    first_end: tuple[float, float],
    second_start: tuple[float, float],
    second_end: tuple[float, float],
) -> float:
    if first_start[1] == first_end[1] == second_start[1] == second_end[1]:
        return max(
            0.0,
            min(max(first_start[0], first_end[0]), max(second_start[0], second_end[0]))
            - max(
                min(first_start[0], first_end[0]), min(second_start[0], second_end[0])
            ),
        )
    if first_start[0] == first_end[0] == second_start[0] == second_end[0]:
        return max(
            0.0,
            min(max(first_start[1], first_end[1]), max(second_start[1], second_end[1]))
            - max(
                min(first_start[1], first_end[1]), min(second_start[1], second_end[1])
            ),
        )
    return 0.0


def check_ambiguous_corridors(routed_edges: list[RoutedEdge]) -> list[Diagnostic]:
    """Find long collinear overlaps between relationships with no shared node."""
    findings: list[Diagnostic] = []
    for first_index, first in enumerate(routed_edges):
        for second in routed_edges[first_index + 1 :]:
            if _related_edges(first.edge, second.edge):
                continue
            for first_segment, (first_start, first_end) in enumerate(
                zip(first.points, first.points[1:])
            ):
                for second_segment, (second_start, second_end) in enumerate(
                    zip(second.points, second.points[1:])
                ):
                    overlap = _collinear_overlap(
                        first_start, first_end, second_start, second_end
                    )
                    if overlap < MIN_AMBIGUOUS_CORRIDOR:
                        continue
                    findings.append(
                        Diagnostic(
                            code="composition/ambiguous-corridor",
                            severity=SEVERITY_WARNING,
                            message=(
                                f"unrelated edges {first.edge.src!r}->{first.edge.dst!r} "
                                f"and {second.edge.src!r}->{second.edge.dst!r} share "
                                f"{overlap:g}px of route"
                            ),
                            subject={
                                "edges": [
                                    {"from": first.edge.src, "to": first.edge.dst},
                                    {"from": second.edge.src, "to": second.edge.dst},
                                ]
                            },
                            evidence={
                                "first_segment": first_segment,
                                "second_segment": second_segment,
                                "overlap": overlap,
                                "minimum": MIN_AMBIGUOUS_CORRIDOR,
                            },
                            supported_fixes=(
                                "reorder the affected nodes within their ranks",
                                "split one relationship through an intermediate node",
                            ),
                        )
                    )
    return findings


def _drawn_texts(routed_edges: list[RoutedEdge]) -> Iterator[tuple[Edge, str, Box]]:
    """List every label and count with the edge it belongs to."""
    for routed in routed_edges:
        for name, box in edge_texts(routed):
            yield routed.edge, name, box


def check_label_node_overlap(
    spec: Spec, node_boxes: dict[str, Box], routed_edges: list[RoutedEdge]
) -> list[Diagnostic]:
    """Detect an edge label painted under a node, where it cannot be read."""
    findings: list[Diagnostic] = []
    for edge, text_name, label_box in _drawn_texts(routed_edges):
        for node in spec.nodes:
            covering = [
                box
                for box in node_ink_boxes(node, node_boxes[node.id])
                if label_box.overlaps(box)
            ]
            if not covering:
                continue
            findings.append(
                Diagnostic(
                    code="layout/label-node-overlap",
                    severity=SEVERITY_ERROR,
                    message=(
                        f"{text_name} on edge {edge.src!r}->{edge.dst!r} "
                        f"is covered by node {node.id!r}"
                    ),
                    subject={"from": edge.src, "to": edge.dst, "node": node.id},
                    evidence={
                        "label_box": box_evidence(label_box),
                        "node_box": box_evidence(covering[0]),
                    },
                    supported_fixes=(
                        "shorten the edge label",
                        "split the relationship through an intermediate node",
                    ),
                )
            )
    return findings


def check_label_collisions(
    spec: Spec, zone_boxes: dict[str, Box], routed_edges: list[RoutedEdge]
) -> list[Diagnostic]:
    """Detect an edge label on top of another label or a zone's border or title."""
    obstacles: list[tuple[dict[str, object], str, Box]] = []
    for zone in spec.zones:
        zone_box = zone_boxes[zone.id]
        for box in (*zone_border_boxes(zone_box), zone_title_box(zone, zone_box)):
            obstacles.append(({"zone": zone.id}, f"zone {zone.id!r}", box))
    for routed in routed_edges:
        ends = {"from": routed.edge.src, "to": routed.edge.dst}
        name = f"the line ending of {ends['from']!r}->{ends['to']!r}"
        for box in ending_boxes(routed):
            obstacles.append(({"ending_edge": ends}, name, box))
    findings: list[Diagnostic] = []
    for edge, text_name, label_box in _drawn_texts(routed_edges):
        label_edge = {"from": edge.src, "to": edge.dst}
        reported: list[dict[str, object]] = []
        for subject, description, box in obstacles:
            if subject in reported or label_box.gap_to(box) > 0:
                continue
            reported.append(subject)
            findings.append(
                Diagnostic(
                    code="composition/label-collision",
                    severity=SEVERITY_WARNING,
                    message=(
                        f"{text_name} on edge {edge.src!r}->{edge.dst!r} "
                        f"is drawn over {description}"
                    ),
                    subject={"label_edge": label_edge, **subject},
                    evidence={
                        "label_box": box_evidence(label_box),
                        "obstacle_box": box_evidence(box),
                    },
                    supported_fixes=(
                        "shorten the edge label",
                        "merge parallel or opposite connections that say the same thing",
                    ),
                )
            )
        obstacles.append(({"other_label_edge": label_edge}, text_name, label_box))
    return findings


def check_label_route_clearance(routed_edges: list[RoutedEdge]) -> list[Diagnostic]:
    """Detect a label mask that a route, including its own, runs through."""
    findings: list[Diagnostic] = []
    for label_edge, _, label_box in _drawn_texts(routed_edges):
        for routed in routed_edges:
            for segment_index, (start, end) in enumerate(
                zip(routed.points, routed.points[1:])
            ):
                clearance = label_box.gap_to(segment_box(start, end))
                if clearance >= LABEL_ROUTE_CLEARANCE:
                    continue
                findings.append(
                    Diagnostic(
                        code="composition/label-route-clearance",
                        severity=SEVERITY_WARNING,
                        message=(
                            f"label on edge {label_edge.src!r}->{label_edge.dst!r} "
                            f"is {clearance:g}px from route "
                            f"{routed.edge.src!r}->{routed.edge.dst!r}"
                        ),
                        subject={
                            "label_edge": {
                                "from": label_edge.src,
                                "to": label_edge.dst,
                            },
                            "route_edge": {
                                "from": routed.edge.src,
                                "to": routed.edge.dst,
                            },
                        },
                        evidence={
                            "label_box": box_evidence(label_box),
                            "route_segment": segment_index,
                            "clearance": clearance,
                            "minimum": LABEL_ROUTE_CLEARANCE,
                        },
                        supported_fixes=(
                            "reorder the affected nodes within their ranks",
                            "shorten the edge label",
                        ),
                    )
                )
    return findings


def check_layout(
    spec: Spec, node_boxes: dict[str, Box], zone_boxes: dict[str, Box]
) -> list[Diagnostic]:
    """Report node and non-nested zone overlaps."""
    findings: list[Diagnostic] = []
    node_ids = list(node_boxes)
    for index, first_id in enumerate(node_ids):
        for second_id in node_ids[index + 1 :]:
            if node_boxes[first_id].overlaps(node_boxes[second_id]):
                findings.append(
                    Diagnostic(
                        code="layout/node-overlap",
                        severity=SEVERITY_ERROR,
                        message=f"node overlap: {first_id!r} and {second_id!r}",
                        subject={"nodes": [first_id, second_id]},
                        evidence={
                            first_id: box_evidence(node_boxes[first_id]),
                            second_id: box_evidence(node_boxes[second_id]),
                        },
                        supported_fixes=(LAYOUT_BUG_FIX,),
                    )
                )
    for node in spec.nodes:
        containing = (
            {node.zone, *zone_ancestors(spec, node.zone)} if node.zone else set()
        )
        for zone_id, zone_box in zone_boxes.items():
            if zone_id in containing or not zone_box.overlaps(node_boxes[node.id]):
                continue
            if any(
                zone_boxes[own_id].overlaps(zone_box)
                for own_id in containing - zone_ancestors(spec, zone_id)
            ):
                continue  # reported once as layout/zone-overlap
            findings.append(
                Diagnostic(
                    code="layout/foreign-node-in-zone",
                    severity=SEVERITY_ERROR,
                    message=(
                        f"node {node.id!r} is drawn inside zone {zone_id!r} "
                        "but does not belong to it"
                    ),
                    subject={"node": node.id, "zone": zone_id},
                    evidence={
                        "node_box": box_evidence(node_boxes[node.id]),
                        "zone_box": box_evidence(zone_box),
                    },
                    supported_fixes=(LAYOUT_BUG_FIX,),
                )
            )
    zone_ids = list(zone_boxes)
    for index, first_id in enumerate(zone_ids):
        for second_id in zone_ids[index + 1 :]:
            first_ancestors = zone_ancestors(spec, first_id)
            if second_id in first_ancestors or first_id in zone_ancestors(
                spec, second_id
            ):
                continue
            if zone_boxes[first_id].overlaps(zone_boxes[second_id]):
                findings.append(
                    Diagnostic(
                        code="layout/zone-overlap",
                        severity=SEVERITY_ERROR,
                        message=f"zone overlap: {first_id!r} and {second_id!r}",
                        subject={"zones": [first_id, second_id]},
                        evidence={
                            first_id: box_evidence(zone_boxes[first_id]),
                            second_id: box_evidence(zone_boxes[second_id]),
                        },
                        supported_fixes=(LAYOUT_BUG_FIX,),
                    )
                )
    return findings
