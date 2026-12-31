"""Deterministic rank ordering, node placement, and zone geometry."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot

from .model import Edge, Node, Spec, Zone
from .spec import _spec_error

ICON = 64
NODE_W = 120
NODE_H = 118
COL_GAP = 90
ROW_GAP = 44
MARGIN = 32
TITLE_H = 44
ZONE_PAD = 22
ZONE_LABEL_H = 26

EDGE_LABEL_FONT_SIZE = 10.0
SOURCE_BADGE_FONT_SIZE = 8.0
SOURCE_BADGE_LINE_H = 14.0
ZONE_TITLE_FONT_SIZE = 11.0
NODE_LABEL_FONT_SIZE = 12.0
NODE_SUBLABEL_FONT_SIZE = 10.5
NODE_TEXT_PADDING = 8.0
MIN_NODE_TEXT_FONT_SIZE = 6.0

_NARROW = set("iIl.,:;'|!")
_WIDE = set("MWm@%")
_CAPITAL_WIDTH = 0.68


def text_width(text: str, font_size: float) -> float:
    """Estimate the rendered width of text in the system UI font stack."""
    total = 0.0
    for character in text:
        if character in _NARROW:
            total += 0.32
        elif character in _WIDE:
            total += 0.82
        elif character.isupper():
            total += _CAPITAL_WIDTH
        else:
            total += 0.56
    return total * font_size


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def x2(self) -> float:
        return self.x + self.w

    @property
    def y2(self) -> float:
        return self.y + self.h

    def gap_to(self, other: Box) -> float:
        """Return the shortest distance between two boxes, or 0 when they touch."""
        horizontal = max(self.x - other.x2, other.x - self.x2, 0.0)
        vertical = max(self.y - other.y2, other.y - self.y2, 0.0)
        return hypot(horizontal, vertical)

    def overlaps(self, other: Box) -> bool:
        return (
            self.x < other.x2
            and self.x2 > other.x
            and self.y < other.y2
            and self.y2 > other.y
        )


def box_evidence(box: Box) -> dict[str, float]:
    """Serialize one box for receipts and coded diagnostics."""
    return {"x": box.x, "y": box.y, "width": box.w, "height": box.h}


def icon_box(box: Box) -> Box:
    """Return the visible icon square within a label-reserving node box."""
    return Box(box.x + (NODE_W - ICON) / 2, box.y, ICON, ICON)


def node_ink_boxes(node: Node, box: Box) -> list[Box]:
    """Return the painted icon square and each block of text beneath it."""
    text_w = min(
        box.w,
        max(
            text_width(node.label, NODE_LABEL_FONT_SIZE),
            text_width(node.sublabel, NODE_SUBLABEL_FONT_SIZE),
        ),
    )
    text_h = 30.0 if node.sublabel else 15.0
    text = Box(box.x + (box.w - text_w) / 2, box.y + ICON + 7, text_w, text_h)
    if not node.sources:
        return [icon_box(box), text]
    badge_w = text_width(source_badge_text(node.sources), SOURCE_BADGE_FONT_SIZE)
    badge = Box(
        box.x + (box.w - badge_w) / 2,
        box.y2 - 8 - SOURCE_BADGE_FONT_SIZE,
        badge_w,
        SOURCE_BADGE_FONT_SIZE,
    )
    return [icon_box(box), text, badge]


def source_badge_text(source_ids: tuple[str, ...]) -> str:
    return f"VERIFIED SRC {len(source_ids)}"


def zone_title_box(zone: Zone, box: Box) -> Box:
    """Return the text mask of a zone's title inside its top-left corner."""
    return Box(
        box.x + 12,
        box.y + 18 - ZONE_TITLE_FONT_SIZE,
        text_width(zone.label, ZONE_TITLE_FONT_SIZE),
        ZONE_TITLE_FONT_SIZE,
    )


def _forward_edges(spec: Spec) -> list[Edge]:
    """Drop the edges that close a loop, following authored node order."""
    outgoing: dict[str, list[tuple[int, str]]] = {node.id: [] for node in spec.nodes}
    has_incoming = set()
    for index, edge in enumerate(spec.edges):
        outgoing[edge.src].append((index, edge.dst))
        if edge.src != edge.dst:
            has_incoming.add(edge.dst)

    closing: set[int] = set()
    finished: set[str] = set()
    roots = [node.id for node in spec.nodes if node.id not in has_incoming]
    for root in [*roots, *(node.id for node in spec.nodes)]:
        if root in finished:
            continue
        active = {root}
        stack = [(root, iter(outgoing[root]))]
        while stack:
            node_id, successors = stack[-1]
            for index, successor in successors:
                if successor in active:
                    closing.add(index)
                elif successor not in finished:
                    active.add(successor)
                    stack.append((successor, iter(outgoing[successor])))
                    break
            else:
                stack.pop()
                active.discard(node_id)
                finished.add(node_id)
    return [edge for index, edge in enumerate(spec.edges) if index not in closing]


def assign_ranks(spec: Spec) -> dict[str, int]:
    """Compute longest-path layers over the edges that do not close a loop."""
    edges = _forward_edges(spec)
    rank = {node.id: 0 for node in spec.nodes}
    for _ in spec.nodes:
        changed = False
        for edge in edges:
            if rank[edge.dst] < rank[edge.src] + 1:
                rank[edge.dst] = rank[edge.src] + 1
                changed = True
        if not changed:
            break
    return rank


def order_within_ranks(spec: Spec, rank: dict[str, int]) -> dict[str, int]:
    """Use two deterministic barycenter sweeps to reduce crossings."""
    by_rank: dict[int, list[str]] = {}
    for node in spec.nodes:
        by_rank.setdefault(rank[node.id], []).append(node.id)
    for ids in by_rank.values():
        ids.sort()

    order: dict[str, int] = {}
    for rank_id in sorted(by_rank):
        for index, node_id in enumerate(by_rank[rank_id]):
            order[node_id] = index

    predecessors: dict[str, list[str]] = {}
    successors: dict[str, list[str]] = {}
    for edge in spec.edges:
        predecessors.setdefault(edge.dst, []).append(edge.src)
        successors.setdefault(edge.src, []).append(edge.dst)

    def sweep(ranks_in_order: list[int], neighbor_map: dict[str, list[str]]) -> None:
        for rank_id in ranks_in_order:
            ids = by_rank[rank_id]

            def barycenter(node_id: str) -> float:
                neighbors = neighbor_map.get(node_id, [])
                if not neighbors:
                    return order[node_id]
                return sum(order[node_id] for node_id in neighbors) / len(neighbors)

            ids.sort(key=barycenter)
            for index, node_id in enumerate(ids):
                order[node_id] = index

    ranks_sorted = sorted(by_rank)
    sweep(ranks_sorted[1:], predecessors)
    sweep(list(reversed(ranks_sorted[:-1])), successors)
    return order


def compute_positions(
    spec: Spec, rank: dict[str, int], order: dict[str, int]
) -> dict[str, Box]:
    """Place node boxes from authored direction and computed rank/order."""
    deepest_zone = max(
        (len(zone_ancestors(spec, zone.id)) + 1 for zone in spec.zones),
        default=0,
    )
    zone_header = deepest_zone * (ZONE_PAD + ZONE_LABEL_H)
    top_offset = MARGIN + TITLE_H + zone_header
    # One zone can end and another begin between two rows.
    row_gap = max(ROW_GAP, zone_header + deepest_zone * ZONE_PAD)
    boxes: dict[str, Box] = {}
    for node in spec.nodes:
        rank_id, order_id = rank[node.id], order[node.id]
        if spec.direction == "TB":
            x = MARGIN + order_id * (NODE_W + COL_GAP)
            y = top_offset + rank_id * (NODE_H + row_gap)
        else:
            x = MARGIN + rank_id * (NODE_W + COL_GAP)
            y = top_offset + order_id * (NODE_H + row_gap)
        boxes[node.id] = Box(x, y, NODE_W, NODE_H)
    return boxes


def compute_zone_boxes(spec: Spec, node_boxes: dict[str, Box]) -> dict[str, Box]:
    """Contain direct members and nested zones with deterministic padding."""
    members: dict[str, list[str]] = {zone.id: [] for zone in spec.zones}
    for node in spec.nodes:
        if node.zone is not None:
            members[node.zone].append(node.id)
    children: dict[str, list[str]] = {zone.id: [] for zone in spec.zones}
    for zone in spec.zones:
        if zone.parent is not None:
            children[zone.parent].append(zone.id)

    boxes: dict[str, Box] = {}

    def resolve(zone_id: str, stack: frozenset[str] = frozenset()) -> Box:
        if zone_id in boxes:
            return boxes[zone_id]
        if zone_id in stack:
            raise _spec_error(
                "spec/zone-cycle",
                f"zone cycle detected at {zone_id!r}",
                subject={"zone": zone_id},
                evidence={"chain": sorted(stack)},
                supported_fixes=(
                    "break the cycle so every zone's `parent` chain ends at a top-level zone",
                ),
            )
        parts = [node_boxes[node_id] for node_id in members[zone_id]]
        parts += [
            resolve(child_id, stack | {zone_id}) for child_id in children[zone_id]
        ]
        if not parts:
            raise _spec_error(
                "spec/empty-zone",
                f"zone {zone_id!r} has no member nodes or child zones",
                subject={"zone": zone_id},
                supported_fixes=(
                    "assign at least one node to the zone via that node's `zone` field",
                    "nest a child zone under it",
                    "delete the zone",
                ),
            )
        x0 = min(part.x for part in parts) - ZONE_PAD
        y0 = min(part.y for part in parts) - ZONE_PAD - ZONE_LABEL_H
        x1 = max(part.x2 for part in parts) + ZONE_PAD
        y1 = max(part.y2 for part in parts) + ZONE_PAD
        box = Box(x0, y0, x1 - x0, y1 - y0)
        boxes[zone_id] = box
        return box

    for zone in spec.zones:
        resolve(zone.id)
    return boxes


def zone_ancestors(spec: Spec, zone_id: str) -> set[str]:
    """Return the ancestor IDs of an already-validated zone."""
    by_id = {zone.id: zone for zone in spec.zones}
    ancestors = set()
    current = by_id[zone_id].parent
    while current is not None:
        if current in ancestors:
            break
        ancestors.add(current)
        current = by_id[current].parent
    return ancestors
