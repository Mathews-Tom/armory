"""Layout of sequence diagrams: participants side by side, messages down the page."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import zip_longest
from math import ceil

from .connectors import end_lengths
from .elk import Layout
from .layout import (
    EDGE_LABEL_FONT_SIZE,
    MARGIN,
    TITLE_H,
    ZONE_PAD,
    ZONE_TITLE_FONT_SIZE,
    Box,
    require_populated_zones,
    text_width,
)
from .model import Block, Edge, Node, Spec, Step, Zone
from .routing import Point, RoutedEdge, edge_text_size, text_lines_size
from .shapes import node_size, wrap_text

BAR_W = 10.0
FRAME_TAB_W = 38.0
FRAME_TAB_H = 18.0

_BAR_STEP = 5.0
_TEXT_LIMIT = 180.0
# Keeps text clear of lifelines, and of the arrowhead drawn in the same gap.
_TEXT_CLEARANCE = 12.0
_HEAD_GAP = 24.0
_ZONE_TOP = 32.0
_ZONE_BOTTOM = 14.0
_ROW_GAP = 16.0
_TEXT_LINE_GAP = 6.0
_LOOP_W = 30.0
_LOOP_H = 24.0
_FRAME_INSET = 10.0
_FRAME_GAP = 10.0
_SECTION_GAP = 14.0
_CONDITION_GAP = 5.0
_LIFELINE_TAIL = 20.0


@dataclass(frozen=True)
class Activation:
    """The time a participant works on one call, from message `first` to `last`."""

    node: str
    first: int
    last: int
    level: int = 0


@dataclass(frozen=True)
class FrameSection:
    """One condition of a frame, and the line that separates it from the last."""

    lines: tuple[str, ...]
    text: Box
    divider: float | None


@dataclass(frozen=True)
class Frame:
    """The box drawn around a block of messages."""

    kind: str
    box: Box
    sections: tuple[FrameSection, ...]


@dataclass(frozen=True)
class SequenceParts:
    """What a sequence diagram draws besides nodes, zones and connections."""

    lifelines: dict[str, Box]
    bars: list[tuple[str, Box]]
    frames: list[Frame]


_OpenCalls = dict[tuple[str, str], tuple[frozenset[int], ...]]


def _either(outcomes: Iterable[_OpenCalls]) -> _OpenCalls:
    """Combine calls left open by paths of which only one is taken."""
    merged: _OpenCalls = {}
    for outcome in outcomes:
        for pair, calls in outcome.items():
            nothing: frozenset[int] = frozenset()
            levels = zip_longest(merged.get(pair, ()), calls, fillvalue=nothing)
            merged[pair] = tuple(one | other for one, other in levels)
    return merged


def _open_indices(waiting: _OpenCalls) -> set[int]:
    return {index for calls in waiting.values() for level in calls for index in level}


def match_replies(spec: Spec) -> tuple[list[Activation], list[int]]:
    """Pair each reply with the latest call it can answer.

    Returns the time another participant spent on each call, and the stray replies.
    Sections of an `alt` each continue from the calls open before the block, which
    stay open after it because no branch may apply. A call that a loop leaves open
    was made several times, so it takes several replies.
    """
    repeated: set[int] = set()
    last_reply: dict[int, int] = {}
    unanswerable: list[int] = []

    def follow(steps: tuple[Step, ...], waiting: _OpenCalls) -> _OpenCalls:
        for step in steps:
            if isinstance(step, Block):
                if step.kind == "par":
                    for section in step.sections:
                        waiting = follow(section.steps, waiting)
                else:
                    taken = [follow(part.steps, waiting) for part in step.sections]
                    if step.kind == "loop":
                        left_open = _open_indices(taken[0])
                        repeated.update(left_open - _open_indices(waiting))
                    waiting = _either([waiting, *taken])
                continue
            edge = spec.edges[step]
            if edge.type == "call":
                pair = (edge.src, edge.dst)
                calls = (*waiting.get(pair, ()), frozenset((step,)))
                waiting = {**waiting, pair: calls}
            elif edge.type == "reply":
                pair = (edge.dst, edge.src)
                calls = waiting.get(pair, ())
                if not calls:
                    unanswerable.append(step)
                    continue
                last_reply.update(dict.fromkeys(calls[-1], step))
                if not calls[-1] & repeated:
                    waiting = {**waiting, pair: calls[:-1]}
        return waiting

    follow(spec.steps, {})
    activations: list[Activation] = []
    for call, reply in sorted(last_reply.items()):
        node = spec.edges[call].dst
        if node == spec.edges[call].src:
            continue
        taken = {a.level for a in activations if a.node == node and a.last >= call}
        level = next(level for level in range(len(taken) + 1) if level not in taken)
        activations.append(Activation(node, call, reply, level))
    return activations, unanswerable


@dataclass(frozen=True)
class _Extent:
    """The participants something spans, and how far it reaches past the outer two."""

    low: int
    high: int
    left: float
    right: float


class _Sequence:
    """Places one diagram: first the gaps between lifelines, then the rows."""

    def __init__(self, spec: Spec) -> None:
        self.spec = spec
        zones = {zone.id: zone for zone in spec.zones}
        self.nodes = _zone_neighbours(spec.nodes, zones)
        self.column = {node.id: index for index, node in enumerate(self.nodes)}
        self.activations, _ = match_replies(spec)
        self.sizes = [node_size(node, {}, 0) for node in self.nodes]
        self.labels = [
            tuple(wrap_text(edge.label, EDGE_LABEL_FONT_SIZE, _TEXT_LIMIT))
            for edge in spec.edges
        ]
        # How far activation bars reach to the left and right of each lifeline.
        self.reach = [(0.0, 0.0)] * len(self.nodes)
        for activation in self.activations:
            index = self.column[activation.node]
            right = BAR_W / 2 + activation.level * _BAR_STEP
            self.reach[index] = (BAR_W / 2, max(self.reach[index][1], right))

        self.half_widths = [width / 2 for width, _ in self.sizes]
        self.paths = [_zone_path(zones, node) for node in self.nodes]
        self._fit_zone_titles_to_single_heads()
        self.gaps = [
            self.half_widths[index]
            + self.half_widths[index + 1]
            + _HEAD_GAP
            + ZONE_PAD * len(set(self.paths[index]) ^ set(self.paths[index + 1]))
            for index in range(len(self.nodes) - 1)
        ]
        for index in range(len(self.gaps)):
            self._require_gap(index, self._text_room(index, 0))
        self._fit_zone_titles_to_gaps()
        self.first_left = self.half_widths[0] + ZONE_PAD * len(self.paths[0])
        self.label_gaps: dict[int, int] = {}
        self.extents: dict[int, _Extent] = {}
        self._fit_text(spec.steps)
        self._fit_long_messages()

        # Whole pixels keep the vertical lines sharp.
        self.x = [MARGIN + ceil(self.first_left)]
        for gap in self.gaps:
            self.x.append(self.x[-1] + ceil(gap))
        depth = max(len(path) for path in self.paths)
        self.heads_top = MARGIN + TITLE_H + _ZONE_TOP * depth
        self.heads_bottom = self.heads_top + max(height for _, height in self.sizes)
        self.y = self.heads_bottom + _ZONE_BOTTOM * depth
        self.rows: list[float] = [0.0] * len(spec.edges)
        self.routes: list[RoutedEdge] = []
        self.frames: list[Frame] = []
        self._place_steps(spec.steps)

    # --- gaps between lifelines -------------------------------------------------

    def _zone_spans(self) -> Iterator[tuple[float, int, int]]:
        """Yield the room each title needs, and the zone's outer participants."""
        for zone in self.spec.zones:
            inside = [i for i, path in enumerate(self.paths) if zone.id in path]
            title_w = text_width(zone.label, ZONE_TITLE_FONT_SIZE)
            yield title_w + _HEAD_GAP - 2 * ZONE_PAD, inside[0], inside[-1]

    def _fit_zone_titles_to_single_heads(self) -> None:
        for room, first, last in self._zone_spans():
            if first == last:
                self.half_widths[first] = max(self.half_widths[first], room / 2)

    def _fit_zone_titles_to_gaps(self) -> None:
        for room, first, last in self._zone_spans():
            if first == last:
                continue
            width = self.half_widths[first] + self.half_widths[last]
            missing = room - width - sum(self.gaps[first:last])
            for index in range(first, last):
                self.gaps[index] += max(missing, 0) / (last - first)

    def _require_gap(self, index: int, room: float) -> None:
        """Keep the lifelines around gap `index` at least `room` apart."""
        if 0 <= index < len(self.gaps):
            self.gaps[index] = max(self.gaps[index], room)
        elif index < 0:
            self.first_left = max(self.first_left, room)

    def _bars_beside(self, index: int) -> float:
        """Return how far the bars on both sides reach into gap `index`."""
        left = self.reach[index][1]
        return left + (self.reach[index + 1][0] if index < len(self.gaps) else 0)

    def _text_room(self, index: int, width: float) -> float:
        return self._bars_beside(index) + width + 2 * _TEXT_CLEARANCE

    def _fit_text(self, steps: tuple[Step, ...]) -> list[_Extent]:
        """Widen gaps to hold labels, conditions and frames; return the extents."""
        extents = []
        for step in steps:
            if isinstance(step, Block):
                extents.append(self._fit_block(step))
                continue
            edge = self.spec.edges[step]
            low, high = sorted((self.column[edge.src], self.column[edge.dst]))
            left, right = self.reach[low][0], self.reach[high][1]
            text_w, _ = edge_text_size(edge, self.labels[step]) or (0.0, 0.0)
            if low == high:
                right += _LOOP_W + (text_w + _TEXT_LINE_GAP if text_w else 0)
                self._require_gap(low, right + _TEXT_CLEARANCE + self._left_bar(low))
            elif high == low + 1:
                self._require_gap(low, self._text_room(low, text_w))
                self.label_gaps[step] = low
            extents.append(_Extent(low, high, left, right))
        return extents

    def _left_bar(self, index: int) -> float:
        """Return how far the next lifeline's bars reach back into gap `index`."""
        return self.reach[index + 1][0] if index < len(self.gaps) else 0.0

    def _fit_block(self, block: Block) -> _Extent:
        inside = [
            extent
            for section in block.sections
            for extent in self._fit_text(section.steps)
        ]
        low = min(extent.low for extent in inside)
        high = max(extent.high for extent in inside)
        left = FRAME_TAB_W + _TEXT_LINE_GAP + self.reach[low][0]
        left = max(left, *(e.left + _FRAME_INSET for e in inside if e.low == low))
        right = max(e.right for e in inside if e.high == high) + _FRAME_INSET
        text_w = max(
            text_lines_size(_condition(section.label))[0] for section in block.sections
        )
        if low == high:
            room = self.reach[low][1] + text_w + 2 * _TEXT_CLEARANCE
            right = max(right, room)
        else:
            self._require_gap(low, self._text_room(low, text_w))
        before = self.reach[low - 1][1] + _FRAME_GAP if low else 0.0
        self._require_gap(low - 1, left + before)
        self._require_gap(high, right + _FRAME_GAP + self._left_bar(high))
        # Parsing makes a new object for every block, so identity names this one.
        extent = self.extents[id(block)] = _Extent(low, high, left, ceil(right))
        return extent

    def _fit_long_messages(self) -> None:
        """Put the label of a message that passes others where it fits first."""
        for index, edge in enumerate(self.spec.edges):
            source, target = self.column[edge.src], self.column[edge.dst]
            if abs(source - target) < 2:
                continue
            gaps = list(range(min(source, target), max(source, target)))
            if source > target:
                gaps.reverse()
            text_w, _ = edge_text_size(edge, self.labels[index]) or (0.0, 0.0)
            fitting = (g for g in gaps if self.gaps[g] >= self._text_room(g, text_w))
            chosen = next(fitting, gaps[0])
            self._require_gap(chosen, self._text_room(chosen, text_w))
            self.label_gaps[index] = chosen

    # --- rows -------------------------------------------------------------------

    def _bar_edge(self, node_id: str, message: int, rightwards: bool) -> float:
        """Return where a message meets a lifeline or the bars active on it."""
        levels = [
            a.level
            for a in self.activations
            if a.node == node_id and a.first <= message <= a.last
        ]
        x = self.x[self.column[node_id]]
        if not levels:
            return x
        if rightwards:
            return x + BAR_W / 2 + max(levels) * _BAR_STEP
        return x - BAR_W / 2 + min(levels) * _BAR_STEP

    def _place_steps(self, steps: tuple[Step, ...]) -> None:
        for step in steps:
            if isinstance(step, Block):
                self._place_block(step)
                continue
            edge = self.spec.edges[step]
            if edge.src == edge.dst:
                self._place_self_message(step, edge)
            else:
                self._place_message(step, edge)

    def _place_message(self, index: int, edge: Edge) -> None:
        lines = self.labels[index]
        size = edge_text_size(edge, lines)
        self.y += _ROW_GAP
        label_pos = (0.0, self.y)
        if size is not None:
            gap = self.label_gaps[index]
            left = self.x[gap] + self.reach[gap][1]
            right = self.x[gap + 1] - self.reach[gap + 1][0]
            label_pos = ((left + right - size[0]) / 2, self.y + EDGE_LABEL_FONT_SIZE)
            self.y += size[1] + _TEXT_LINE_GAP
        self.rows[index] = self.y
        rightwards = self.column[edge.src] < self.column[edge.dst]
        start = self._bar_edge(edge.src, index, rightwards)
        end = self._bar_edge(edge.dst, index, not rightwards)
        arrow = end_lengths(edge)[1]
        end += -arrow if rightwards else arrow
        points = ((start, self.y), (end, self.y))
        self.routes.append(
            RoutedEdge(edge, points, label_pos, label_lines=lines, label_centred=True)
        )

    def _place_self_message(self, index: int, edge: Edge) -> None:
        lines = self.labels[index]
        size = edge_text_size(edge, lines) or (0.0, 0.0)
        self.y += _ROW_GAP
        top = self.rows[index] = self.y
        height = max(_LOOP_H, size[1] + 4)
        self.y += height
        x = self._bar_edge(edge.src, index, True)
        far = x + _LOOP_W
        points: tuple[Point, ...] = (
            (x, top),
            (far, top),
            (far, self.y),
            (x + end_lengths(edge)[1], self.y),
        )
        baseline = top + (height - size[1]) / 2 + EDGE_LABEL_FONT_SIZE
        label_pos = (far + _TEXT_LINE_GAP, baseline)
        self.routes.append(RoutedEdge(edge, points, label_pos, label_lines=lines))

    def _place_block(self, block: Block) -> None:
        extent = self.extents[id(block)]
        text_x = self.x[extent.low] + self.reach[extent.low][1] + _TEXT_CLEARANCE
        self.y += _ROW_GAP
        top = self.y
        outer_first = len(self.frames)
        sections: list[FrameSection] = []
        for section in block.sections:
            divider = None
            if sections:
                self.y += _SECTION_GAP
                divider = self.y
            lines = _condition(section.label)
            text = Box(text_x, self.y + _CONDITION_GAP, *text_lines_size(lines))
            sections.append(FrameSection(lines, text, divider))
            self.y = max(text.y2, top + FRAME_TAB_H)
            self._place_steps(section.steps)
        self.y += _SECTION_GAP
        left, right = (
            self.x[extent.low] - extent.left,
            self.x[extent.high] + extent.right,
        )
        box = Box(left, top, right - left, self.y - top)
        self.frames.insert(outer_first, Frame(block.kind, box, tuple(sections)))

    # --- result -----------------------------------------------------------------

    def node_boxes(self) -> dict[str, Box]:
        """Stand every participant on one line, where the lifelines begin."""
        return {
            node.id: Box(x - half, self.heads_bottom - height, 2 * half, float(height))
            for node, x, half, (_, height) in zip(
                self.nodes, self.x, self.half_widths, self.sizes, strict=True
            )
        }

    def zone_boxes(self) -> dict[str, Box]:
        """Draw each zone around its participants and the zones inside it."""
        boxes: dict[str, Box] = {}
        depth = {zone_id: i for path in self.paths for i, zone_id in enumerate(path)}
        for zone_id in sorted(depth, key=lambda value: -depth[value]):
            inside = [
                box for child, box in boxes.items() if self._parent(child) == zone_id
            ]
            inside += [
                Box(
                    x - half,
                    self.heads_top,
                    2 * half,
                    self.heads_bottom - self.heads_top,
                )
                for x, half, path in zip(
                    self.x, self.half_widths, self.paths, strict=True
                )
                if path and path[-1] == zone_id
            ]
            left = min(box.x for box in inside) - ZONE_PAD
            top = min(box.y for box in inside) - _ZONE_TOP
            right = max(box.x2 for box in inside) + ZONE_PAD
            bottom = max(box.y2 for box in inside) + _ZONE_BOTTOM
            boxes[zone_id] = Box(left, top, right - left, bottom - top)
        return boxes

    def _parent(self, zone_id: str) -> str | None:
        return next(zone.parent for zone in self.spec.zones if zone.id == zone_id)

    def parts(self) -> SequenceParts:
        """Return the lifelines, activation bars and frames."""
        height = self.y + _LIFELINE_TAIL - self.heads_bottom
        lifelines = {
            node.id: Box(x, self.heads_bottom, 0.0, height)
            for node, x in zip(self.nodes, self.x, strict=True)
        }
        bars = [
            (
                a.node,
                Box(
                    self.x[self.column[a.node]] - BAR_W / 2 + a.level * _BAR_STEP,
                    self.rows[a.first],
                    BAR_W,
                    self.rows[a.last] - self.rows[a.first],
                ),
            )
            for a in self.activations
        ]
        return SequenceParts(lifelines, bars, self.frames)


def _condition(label: str) -> tuple[str, ...]:
    """Break a section's condition into lines; a parallel section can have none."""
    text = f"[{label}]" if label else ""
    return tuple(wrap_text(text, EDGE_LABEL_FONT_SIZE, _TEXT_LIMIT)) or ("",)


def _zone_path(zones: dict[str, Zone], node: Node) -> tuple[str, ...]:
    """Return the zones around a participant, outermost first."""
    path: list[str] = []
    zone_id = node.zone
    while zone_id is not None:
        path.insert(0, zone_id)
        zone_id = zones[zone_id].parent
    return tuple(path)


def _zone_neighbours(nodes: list[Node], zones: dict[str, Zone]) -> list[Node]:
    """Keep the listed order, but pull the participants of each zone together."""
    first: dict[tuple[str, ...], int] = {}
    for index, node in enumerate(nodes):
        path = _zone_path(zones, node)
        for end in range(1, len(path) + 1):
            first.setdefault(path[:end], index)

    def place(item: tuple[int, Node]) -> list[int]:
        index, node = item
        path = _zone_path(zones, node)
        return [first[path[:end]] for end in range(1, len(path) + 1)] + [index]

    return [node for _, node in sorted(enumerate(nodes), key=place)]


def compute_sequence_layout(spec: Spec) -> tuple[Layout, SequenceParts]:
    """Place the participants, messages and frames of one sequence diagram."""
    require_populated_zones(spec)
    placed = _Sequence(spec)
    layout = Layout(placed.node_boxes(), placed.zone_boxes(), placed.routes)
    return layout, placed.parts()
