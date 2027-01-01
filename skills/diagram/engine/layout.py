"""Shared drawing dimensions, text measurement, and box geometry."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot
from unicodedata import east_asian_width

from .model import ICON_SHAPE, Node, Spec, Zone
from .spec import _spec_error

ICON = 64
ICON_INSET = 9
ICON_RADIUS = 10
NODE_W = 120
MARGIN = 32
TITLE_H = 44
ZONE_PAD = 22
ZONE_LABEL_H = 26

EDGE_LABEL_FONT_SIZE = 10.0
SOURCE_BADGE_FONT_SIZE = 8.0
SOURCE_BADGE_LINE_H = 14.0
TITLE_FONT_SIZE = 17.0
ZONE_TITLE_FONT_SIZE = 11.0
NODE_LABEL_FONT_SIZE = 12.0
NODE_SUBLABEL_FONT_SIZE = 10.5
NODE_TEXT_PADDING = 8.0
TEXT_GAP = 7
LABEL_TEXT_H = 15
SUBLABELLED_TEXT_H = 30
SOURCE_BADGE_H = 16
MIN_NODE_TEXT_FONT_SIZE = 6.0

_NARROW = set("iIl.,:;'|!")
_WIDE = set("MWm@%")
_CAPITAL_WIDTH = 0.68


def is_full_width(character: str) -> bool:
    """Recognize CJK characters and emoji, which take a whole em each."""
    return not character.isascii() and east_asian_width(character) in ("W", "F")


def text_width(text: str, font_size: float) -> float:
    """Estimate the rendered width of text in the system UI font stack."""
    total = 0.0
    for character in text:
        if is_full_width(character):
            total += 1.0
        elif character in _NARROW:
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


def node_height(node: Node) -> int:
    """Return the height of a node's icon, its text, and any source badge."""
    text_h = SUBLABELLED_TEXT_H if node.sublabel else LABEL_TEXT_H
    badge_h = SOURCE_BADGE_H if node.sources else 0
    return ICON + TEXT_GAP + text_h + badge_h + TEXT_GAP


def node_ink_boxes(node: Node, box: Box) -> list[Box]:
    """Return the areas a node paints: its shape, or its icon and text blocks."""
    if node.shape != ICON_SHAPE:
        return [box]
    text_w = min(
        box.w,
        max(
            text_width(node.label, NODE_LABEL_FONT_SIZE),
            text_width(node.sublabel, NODE_SUBLABEL_FONT_SIZE),
        ),
    )
    text_h = SUBLABELLED_TEXT_H if node.sublabel else LABEL_TEXT_H
    text = Box(box.x + (box.w - text_w) / 2, box.y + ICON + TEXT_GAP, text_w, text_h)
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


def require_populated_zones(spec: Spec) -> None:
    """Reject zone hierarchies that cannot be drawn as nested boxes."""
    populated = {node.zone for node in spec.nodes} | {
        zone.parent for zone in spec.zones
    }
    for zone in spec.zones:
        ancestors = zone_ancestors(spec, zone.id)
        if zone.id in ancestors:
            raise _spec_error(
                "spec/zone-cycle",
                f"zone cycle detected at {zone.id!r}",
                subject={"zone": zone.id},
                evidence={"chain": sorted(ancestors)},
                supported_fixes=(
                    "break the cycle so every zone's `parent` chain ends at a top-level zone",
                ),
            )
        if zone.id not in populated:
            raise _spec_error(
                "spec/empty-zone",
                f"zone {zone.id!r} has no member nodes or child zones",
                subject={"zone": zone.id},
                supported_fixes=(
                    "assign at least one node to the zone via that node's `zone` field",
                    "nest a child zone under it",
                    "delete the zone",
                ),
            )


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
