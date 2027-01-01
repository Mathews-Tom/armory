"""Route cleanup and edge-label placement on top of the computed layout."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from .connectors import (
    ENDING_HALF_WIDTH,
    drawn_counts,
    edge_glyphs,
    end_lengths,
)
from .layout import (
    EDGE_LABEL_FONT_SIZE,
    SOURCE_BADGE_FONT_SIZE,
    SOURCE_BADGE_LINE_H,
    Box,
    node_ink_boxes,
    source_badge_text,
    text_width,
    zone_title_box,
)
from .model import Edge, Spec

MIN_PORT_GAP = 10.0
MIN_INTERIOR_ROUTE_SEGMENT = 16.0
LABEL_ROUTE_CLEARANCE = 4.0
LABEL_ROUTE_GAP = 6.0
EDGE_LABEL_LINE_H = 13.0
COUNT_NODE_GAP = 4.0
COUNT_ROUTE_GAP = 9.0
# A count this far from other lines cannot be read as theirs.
COUNT_FOREIGN_GAP = 18.0

Point = tuple[float, float]


@dataclass
class RoutedEdge:
    edge: Edge
    points: tuple[tuple[float, float], ...]
    label_pos: tuple[float, float]
    # Text origins of the counts written at `from` and `to`.
    count_pos: tuple[Point, Point] = ((0.0, 0.0), (0.0, 0.0))
    # A label broken into lines; empty when it is drawn as one.
    label_lines: tuple[str, ...] = ()
    label_centred: bool = False

    @property
    def path_d(self) -> str:
        start, *rest = self.points
        return " ".join(
            [f"M{start[0]:g},{start[1]:g}"] + [f"L{x:g},{y:g}" for x, y in rest]
        )


def _route_lines(points: list[Point]) -> list[tuple[bool, float]]:
    """Reduce a route to alternating (is_horizontal, coordinate) lines."""
    lines: list[tuple[bool, float]] = []
    for (x0, y0), (x1, y1) in pairwise(points):
        if (x0, y0) == (x1, y1):
            continue
        horizontal = abs(x1 - x0) >= abs(y1 - y0)
        if not lines or lines[-1][0] != horizontal:
            lines.append((horizontal, y0 if horizontal else x0))
    if len(lines) > 1:
        # Rounding can leave the last leg a pixel off its endpoint.
        horizontal = lines[-1][0]
        lines[-1] = (horizontal, points[-1][1] if horizontal else points[-1][0])
    return lines


@dataclass(frozen=True)
class PortSide:
    """The stretch of one icon side a route may attach to."""

    low: float
    high: float
    taken: tuple[float, ...]
    gap: float = MIN_PORT_GAP

    def accepts(self, axis: float) -> bool:
        return self.low <= axis <= self.high and all(
            abs(axis - other) >= self.gap for other in self.taken
        )


def _build_route(
    points: list[Point], lines: list[tuple[bool, float]]
) -> tuple[Point, ...]:
    def on_line(point: Point, line: tuple[bool, float]) -> Point:
        horizontal, axis = line
        return (point[0], axis) if horizontal else (axis, point[1])

    route = [on_line(points[0], lines[0])]
    for (is_horizontal, first), (_, second) in pairwise(lines):
        route.append((second, first) if is_horizontal else (first, second))
    route.append(on_line(points[-1], lines[-1]))
    return tuple(route)


def _crowding(route: tuple[Point, ...], other: Sequence[Point]) -> float:
    """Measure how far and how tightly two routes run side by side.

    Stretches at least one arrowhead apart do not count.
    """
    total = 0.0
    for start, end in pairwise(route):
        for other_start, other_end in pairwise(other):
            axis = 0 if start[0] == end[0] else 1
            if axis != (0 if other_start[0] == other_end[0] else 1):
                continue
            low = max(
                min(start[1 - axis], end[1 - axis]),
                min(other_start[1 - axis], other_end[1 - axis]),
            )
            high = min(
                max(start[1 - axis], end[1 - axis]),
                max(other_start[1 - axis], other_end[1 - axis]),
            )
            tightness = MIN_PORT_GAP - abs(start[axis] - other_start[axis])
            total += max(high - low, 0) * max(tightness, 0)
    return total


def straighten_route(
    points: list[Point],
    start_side: PortSide,
    end_side: PortSide,
    others: Sequence[Sequence[Point]],
) -> tuple[Point, ...]:
    """Return an orthogonal route without steps too short to read as turns.

    A step stays when removing it would take a line end off its node, or crowd
    another route more than before.
    """
    lines = _route_lines(points)
    crowding = [_crowding(_build_route(points, lines), other) for other in others]
    index = 1
    while index < len(lines) - 1:
        before, after = lines[index - 1], lines[index + 1]
        from_start, to_end = index == 1, index == len(lines) - 2
        choices = []
        if abs(before[1] - after[1]) < MIN_INTERIOR_ROUTE_SEGMENT:
            if not from_start or start_side.accepts(after[1]):
                choices.append(after)
            if not to_end or end_side.accepts(before[1]):
                choices.append(before)
        for merged in choices:
            candidate = [*lines[: index - 1], merged, *lines[index + 2 :]]
            route = _build_route(points, candidate)
            candidate_crowding = [_crowding(route, other) for other in others]
            if all(new <= old for new, old in zip(candidate_crowding, crowding)):
                lines, crowding = candidate, candidate_crowding
                index = 1
                break
        else:
            index += 1
    return _build_route(points, lines)


def edge_label_box(routed: RoutedEdge) -> Box:
    """Return the text mask occupied by an emitted edge label."""
    x, baseline = routed.label_pos
    size = text_lines_size(routed.label_lines or (routed.edge.label,))
    return Box(x, baseline - EDGE_LABEL_FONT_SIZE, *size)


def text_lines_size(lines: Sequence[str]) -> tuple[float, float]:
    """Return the size of lines of text beside a connection."""
    width = max(text_width(line, EDGE_LABEL_FONT_SIZE) for line in lines)
    return width, EDGE_LABEL_FONT_SIZE + (len(lines) - 1) * EDGE_LABEL_LINE_H


def segment_box(start: tuple[float, float], end: tuple[float, float]) -> Box:
    """Return the zero-thickness box covered by one orthogonal segment."""
    return Box(
        min(start[0], end[0]),
        min(start[1], end[1]),
        abs(end[0] - start[0]),
        abs(end[1] - start[1]),
    )


def edge_text_size(edge: Edge, lines: Sequence[str] = ()) -> tuple[float, float] | None:
    """Return the size of an edge's label and the source badge below it."""
    if not edge.label and not edge.sources:
        return None
    label_w, label_h = text_lines_size(lines or (edge.label,))
    if not edge.sources:
        return label_w, label_h
    badge_w = text_width(source_badge_text(edge.sources), SOURCE_BADGE_FONT_SIZE)
    height = label_h + (SOURCE_BADGE_LINE_H if edge.label else 0)
    return max(label_w, badge_w), height


def edge_text_box(routed: RoutedEdge) -> Box | None:
    """Return the area an edge's label and source badge occupy."""
    size = edge_text_size(routed.edge, routed.label_lines)
    if size is None:
        return None
    x, baseline = routed.label_pos
    return Box(x, baseline - EDGE_LABEL_FONT_SIZE, *size)


def count_boxes(routed: RoutedEdge) -> list[tuple[str, Box]]:
    """Return the area of each count written beside a line end."""
    return [
        (count, _text_box(count, position))
        for count, position in zip(
            drawn_counts(routed.edge), routed.count_pos, strict=True
        )
        if count
    ]


def ending_boxes(routed: RoutedEdge) -> list[Box]:
    """Return the area of each diamond, triangle or crow's foot on one route."""
    boxes: list[Box] = []
    ends = (routed.points[:2], routed.points[-1:-3:-1])
    if edge_glyphs(routed.edge) is None:
        return boxes
    for length, ((x, y), (next_x, next_y)) in zip(
        end_lengths(routed.edge), ends, strict=True
    ):
        if not length:
            continue
        # The ending continues the line for `length`, up to the node.
        if x == next_x:
            top = y if y > next_y else y - length
            boxes.append(Box(x - ENDING_HALF_WIDTH, top, 2 * ENDING_HALF_WIDTH, length))
        else:
            left = x if x > next_x else x - length
            boxes.append(
                Box(left, y - ENDING_HALF_WIDTH, length, 2 * ENDING_HALF_WIDTH)
            )
    return boxes


def edge_texts(routed: RoutedEdge) -> list[tuple[str, Box]]:
    """Describe and locate every piece of text drawn beside one route."""
    texts = [(f"count {count!r}", box) for count, box in count_boxes(routed)]
    label_box = edge_text_box(routed)
    if label_box is not None:
        edge = routed.edge
        name = f"label {edge.label!r}" if edge.label else "source badge"
        texts.insert(0, (name, label_box))
    return texts


def _text_box(text: str, position: Point) -> Box:
    x, baseline = position
    return Box(
        x,
        baseline - EDGE_LABEL_FONT_SIZE,
        text_width(text, EDGE_LABEL_FONT_SIZE),
        EDGE_LABEL_FONT_SIZE,
    )


def _count_candidates(routed: RoutedEdge, at_target: int, count: str) -> list[Point]:
    """List text origins on both sides of a line end, closest to the node first."""
    points = routed.points[::-1] if at_target else routed.points
    (x, y), (next_x, next_y) = points[:2]
    width = text_width(count, EDGE_LABEL_FONT_SIZE)
    height = EDGE_LABEL_FONT_SIZE
    reach = end_lengths(routed.edge)[at_target]
    candidates = []
    for step in (0, 1, 2):
        if x == next_x:
            away = 1 if next_y > y else -1
            near = y - away * reach + away * (COUNT_NODE_GAP + step * height)
            baseline = near + height if away > 0 else near
            sides = (x + COUNT_ROUTE_GAP, x - COUNT_ROUTE_GAP - width)
            candidates += [(left, baseline) for left in sides]
        else:
            away = 1 if next_x > x else -1
            near = x - away * reach + away * (COUNT_NODE_GAP + step * height)
            left = near if away > 0 else near - width
            sides = (y - COUNT_ROUTE_GAP, y + COUNT_ROUTE_GAP + height)
            candidates += [(left, baseline) for baseline in sides]
    return candidates


def _label_candidates(
    points: tuple[tuple[float, float], ...], text: Box
) -> list[tuple[float, float]]:
    """List text origins beside the route, longest segment and midpoint first."""
    segments = sorted(
        pairwise(points),
        key=lambda segment: (
            -abs(segment[1][0] - segment[0][0]) - abs(segment[1][1] - segment[0][1])
        ),
    )
    candidates = []
    for (x0, y0), (x1, y1) in segments:
        for fraction in (0.5, 0.25, 0.75):
            x, y = x0 + (x1 - x0) * fraction, y0 + (y1 - y0) * fraction
            if y0 == y1:
                left = x - text.w / 2
                corners = [
                    (left, y - LABEL_ROUTE_GAP - text.h),
                    (left, y + LABEL_ROUTE_GAP),
                ]
            else:
                top = y - text.h / 2
                corners = [
                    (x + LABEL_ROUTE_GAP, top),
                    (x - LABEL_ROUTE_GAP - text.w, top),
                ]
            candidates += [(left, top + EDGE_LABEL_FONT_SIZE) for left, top in corners]
    return candidates


def zone_border_boxes(box: Box) -> list[Box]:
    """Return the four border lines of a zone."""
    corners = [(box.x, box.y), (box.x2, box.y), (box.x2, box.y2), (box.x, box.y2)]
    return [
        segment_box(start, end)
        for start, end in zip(corners, [*corners[1:], corners[0]], strict=True)
    ]


def place_labels(
    spec: Spec,
    node_boxes: dict[str, Box],
    zone_boxes: dict[str, Box],
    routed_edges: list[RoutedEdge],
) -> None:
    """Keep each label's computed position, or move it to the first clear one.

    A label with no clear position keeps the first one; the label checks in
    `geometry_checks` then report what it collides with.
    """
    ink = [
        box for node in spec.nodes for box in node_ink_boxes(node, node_boxes[node.id])
    ]
    lines = [
        segment_box(start, end)
        for routed in routed_edges
        for start, end in pairwise(routed.points)
    ]
    for zone in spec.zones:
        zone_box = zone_boxes[zone.id]
        lines += zone_border_boxes(zone_box)
        ink.append(zone_title_box(zone, zone_box))

    for routed in routed_edges:
        ink += ending_boxes(routed)

    def first_clear(
        candidates: list[Point],
        size: tuple[float, float],
        foreign_lines: Sequence[Box] = (),
    ) -> Point:
        def is_clear(text: Box, foreign_gap: float) -> bool:
            return (
                text.x >= 0
                and not any(text.overlaps(box) for box in ink)
                and all(text.gap_to(line) >= LABEL_ROUTE_CLEARANCE for line in lines)
                and all(text.gap_to(line) >= foreign_gap for line in foreign_lines)
            )

        texts = [
            Box(left, baseline - EDGE_LABEL_FONT_SIZE, *size)
            for left, baseline in candidates
        ]
        chosen = next(
            (
                index
                for foreign_gap in (
                    (COUNT_FOREIGN_GAP, 0.0) if foreign_lines else (0.0,)
                )
                for index, text in enumerate(texts)
                if is_clear(text, foreign_gap)
            ),
            0,
        )
        ink.append(texts[chosen])
        return candidates[chosen]

    # Counts have few places to go, so they choose before the labels do.
    for routed in routed_edges:
        if not any(drawn_counts(routed.edge)):
            continue
        foreign_lines = [
            segment_box(start, end)
            for other in routed_edges
            if other is not routed
            for start, end in pairwise(other.points)
        ]
        positions = [
            first_clear(
                _count_candidates(routed, at_target, count),
                (text_width(count, EDGE_LABEL_FONT_SIZE), EDGE_LABEL_FONT_SIZE),
                foreign_lines,
            )
            if count
            else (0.0, 0.0)
            for at_target, count in enumerate(drawn_counts(routed.edge))
        ]
        routed.count_pos = (positions[0], positions[1])
    for routed in routed_edges:
        text = edge_text_box(routed)
        if text is not None:
            candidates = [routed.label_pos, *_label_candidates(routed.points, text)]
            routed.label_pos = first_clear(candidates, (text.w, text.h))
